"""Peticionamento intermediário pela interface do eproc de primeiro grau (TJPR, TJSC, TJRS, JFPR, JFSC, JFRS).

O tribunal é o do navegador que chama (``nav.sistema``). Cada navegador roda na sua própria thread, então
o endereço oficial fica num contexto por thread: ``_formulario`` e ``abrir_prazo`` o definem, e ``_oficial``
só aceita o host daquele tribunal — uma sessão do TJSC nunca segue para outro endereço.
"""
import re
import threading
import unicodedata
from contextlib import contextmanager
from urllib.parse import parse_qs, urljoin, urlsplit

from playwright.sync_api import Error as ErroNavegador, TimeoutError as TempoEsgotado

from .sistemas import HOSTS

_contexto = threading.local()
CNJ = re.compile(r"(?<!\d)(?:\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}|\d{20})(?!\d)")
PRAZOS = 'input[type=checkbox][name="selPrazo[]"]'
DOCS = '#tbDocumentosCadastradas input[name="hdnDoc"]'
CONSULTAS = {"processo_selecionar", "processo_movimento_consultar", "consultar_saldo_precatorios",
             "tj_pr@md_tjpr_acoes/consultarAlertaMovimentacao", "montar_conteudo_lembretes",
             "tipo_peticao_judicial_auto_completar_movimentacao", "tipo_cod_upload_documento",
             "documento_recomendacao_subfrm", "buscar_tipos_docs_possiveis", "evento_judicial_retorna_dados",
             "exibe_combo_remeter_vara_origem", "lista_eventos_complementares", "tipo_peticao_localizador_buscar_atributos",
             "preparar_movimentacao", "verificar_sin_altera_cabecalho", "buscar_detalhes_tipo_peticao_judicial"}
# Consultas dos módulos próprios de cada tribunal, como "tj_pr@md_tjpr_acoes/consultarAlertaMovimentacao":
# só as de consulta, pelo nome.
CONSULTA_MODULO = re.compile(r"^[a-z0-9_]+@md_[a-z0-9_]+/consultar\w*$", re.I)


class ErroPortal(RuntimeError):
    pass


def _usar(nav):
    """Define o tribunal das próximas conferências de endereço nesta thread (a do navegador)."""
    _contexto.host = HOSTS[nav.sistema]


def _oficial(url):
    host = getattr(_contexto, "host", None)
    u = urlsplit(url)
    return host is not None and u.scheme == "https" and u.netloc == host


def _destino(url, acao):
    if not _oficial(url) or parse_qs(urlsplit(url).query).get("acao") != [acao]:
        raise ErroPortal("O endereço do processo ou da movimentação diverge do eproc.")
    return url


def _autos(pag, numero, formulario=False):
    if not _oficial(pag.url):
        raise ErroPortal("A sessão do eproc expirou. Confira o acesso ao tribunal.")
    if formulario:
        dados = pag.locator("#tbInfoProcesso").inner_text()
        oculto = pag.locator("#hdnTxtNumProcesso").input_value()
    else:
        dados = pag.locator("#txtNumProcesso").inner_text()
        oculto = ""
    esperado = re.sub(r"\D", "", numero)
    encontrados = {re.sub(r"\D", "", s) for s in CNJ.findall(dados)}
    if encontrados != {esperado} or (oculto and re.sub(r"\D", "", oculto) != esperado):
        raise ErroPortal("O número exibido pelo tribunal diverge do processo selecionado.")


def _aguardar_formulario(pag):
    pag.wait_for_function("() => !window.jQuery || jQuery.active === 0")
    pag.locator("#divExibeLoading").first.wait_for(state="hidden")
    pag.locator("#divInfraAvisoFundo").first.wait_for(state="hidden")


def _escolher(pag, campo, listar, nome, *, aberto=False):
    if not aberto:
        pag.locator("#" + listar).click()
    item = pag.locator("#divInfraAjax" + campo).get_by_text(nome, exact=True)
    try:
        item.first.wait_for(state="visible", timeout=6500)
    except TempoEsgotado:
        raise ErroPortal(f'O eproc não ofereceu “{nome}” para este processo. Revise a seleção.') from None
    if item.count() != 1:
        raise ErroPortal(f'O eproc apresenta mais de uma opção “{nome}”. Confira a classificação.')
    if campo == "txtEvento":
        def monta_prazos(resposta):
            q = parse_qs(urlsplit(resposta.url).query)
            return _oficial(resposta.url) and q.get("acao_ajax") == ["preparar_movimentacao"]
        with pag.expect_response(monta_prazos) as retorno:
            item.first.click()
        if not retorno.value.ok or retorno.value.finished():
            raise ErroPortal("O eproc não carregou os campos e os prazos do evento.")
    else:
        item.first.click()
    if pag.locator("#" + campo).input_value().strip().casefold() != nome.casefold():
        raise ErroPortal(f'O eproc não confirmou a seleção de “{nome}”.')
    _aguardar_formulario(pag)


def _caixas_prazos(pag, prazos):
    for caixa in pag.locator(PRAZOS).all():
        texto = caixa.evaluate(r"""e => {
            const label = Array.from(e.labels || []).map(l=>l.textContent).join(' ');
            return /Ref\.?\s*(?:ao\s+)?Evento/i.test(label) ? label : e.parentElement.textContent;
        }""")
        refs = re.findall(r"\bRef\.?\s*(?:ao\s+)?Evento\s*(\d+)\b", texto, re.I)
        alvo = next((p for p in prazos if refs == [str(p["seq"])] and p["data"] in texto), None)
        yield caixa, alvo


def _marcar_prazos(pag, prazos, marcar):
    # `opcional`: prazo de intimação que o eproc não deixou abrir (DJEN); marcado só se o formulário o mostrar.
    encontrados = []
    for caixa, alvo in _caixas_prazos(pag, prazos):
        if alvo:
            encontrados.append(alvo["seq"])
        if caixa.is_checked() != bool(alvo):
            if not marcar:
                raise ErroPortal("O eproc alterou a seleção de prazos durante a juntada.")
            caixa.set_checked(bool(alvo))
    exigidos = sorted(p["seq"] for p in prazos if not p.get("opcional"))
    if sorted(s for s in encontrados if s in exigidos) != exigidos or len(set(encontrados)) != len(encontrados):
        raise ErroPortal("O prazo exibido pelo eproc diverge do evento e da data conferidos.")
    if not prazos and pag.locator("#hdnEventoPrazoObrigatorio").input_value() == "S":
        raise ErroPortal("O evento escolhido pelo tribunal exige selecionar um prazo.")


def _eventos(pag):
    return pag.locator('#tblEventos tr[id^="trEvento"]').evaluate_all("""rs => rs.map(r => {
        const links = Array.from(r.querySelectorAll('a[href]')).map(a => new URL(a.href))
          .filter(u => u.origin === location.origin && u.searchParams.get('acao') === 'acessar_documento');
        const docs = new Map(links.map(u => [u.searchParams.get('doc') || u.searchParams.get('id_documento'), u.href]));
        return {seq:Number(r.id.slice(8)), descricao:r.cells[2]?.innerText.trim() || '',
          ids:[...docs.keys()], links:[...docs.values()]};
    })""")


def _classificar(pag, i, d, pasta=None):
    grupo = pag.locator(f"#fldInfDocumento{i}")
    if pasta is not None:
        grupo.locator('input[type=file]').set_input_files(pasta / d["nome"])
        pag.wait_for_function("""i => !!document.getElementById('fleArquivo_' + i)?.value""", arg=i)
    _escolher(pag, f"txtTipo_{i}", f"lblListarTipo_{i}", d["tipo"])
    obs = grupo.locator(f"#txtObservacao_{i}")
    if d.get("observacao"):
        obs.fill(d["observacao"])
    elif obs.count() and obs.input_value():
        # O mesmo espaço serve a um PDF reaproveitado e depois ao próximo envio: não leva a descrição anterior.
        obs.evaluate("e => { e.value = ''; e.dispatchEvent(new Event('change', { bubbles: true })); }")
    sigilo = grupo.locator(f"#selIdSigilo_{i}")
    if d["sigilo"] != "Padrão do eproc":
        if d["sigilo"] not in [t.strip() for t in sigilo.locator("option").all_text_contents()]:
            raise ErroPortal("O nível de sigilo escolhido não está disponível para este documento.")
        sigilo.select_option(label=d["sigilo"])
    tipo_id = grupo.locator(f"#selTipoArquivo_{i}").input_value()
    if not tipo_id or tipo_id == "null" or not sigilo.input_value():
        raise ErroPortal("O eproc não confirmou o tipo ou o sigilo de um PDF.")
    return {**d, "tipo_id": tipo_id, "sigilo_id": sigilo.input_value()}


def nome_no_eproc(nome):
    # O eproc troca separadores e acentos ao exibir o nome do PDF.
    texto = unicodedata.normalize("NFKD", nome.casefold())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"[\W_]+", " ", texto).strip()


def _linhas_documentos(pag, numero):
    linhas = pag.locator(DOCS).evaluate_all(r"""es => es.map(e => {
        const tr=e.closest('tr'), celula=tr?.cells[2];
        const link=celula?.querySelector('a[href*="acao=acessar_documento"]');
        const texto=celula?.innerText.trim() || '';
        const associacao=texto.match(/associado ao processo\s*:?\s*(\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}|\d{20})(?!\d)/i);
        return {id:e.value, nome:link?.textContent.trim() || texto.split(/\s*associado ao processo/i)[0].trim(),
                url:link?.href, processo:associacao?.[1], tamanho:tr?.cells[3]?.innerText.trim() || '',
                tipo:tr?.querySelector('[id^="hdnTipoArquivo_"]')?.value,
                sigilo:tr?.querySelector('[id^="hdnSigiloArquivo_"]')?.value,
                obs:tr?.querySelector('[id^="hdnObsArquivo_"]')?.value || ''};
    })""")
    for linha in linhas:
        associado = linha.get("processo")
        if associado and re.sub(r"\D", "", associado) != re.sub(r"\D", "", numero):
            raise ErroPortal("A seleção do eproc contém um documento associado a outro processo.")
        tamanho = re.fullmatch(r"([\d.\s]+)\s*bytes?", linha["tamanho"], re.I)
        if not tamanho or not linha["nome"] or not re.fullmatch(r"[0-9]+", linha["id"]):
            raise ErroPortal("O eproc não identificou um dos PDFs pendentes na seleção.")
        linha["bytes"] = int(re.sub(r"\D", "", tamanho[1]))
    if len({l["id"] for l in linhas}) != len(linhas):
        raise ErroPortal("A seleção de documentos do eproc contém identificadores repetidos.")
    return linhas


def _conferir_pdf(pag, linha, doc):
    if (nome_no_eproc(linha["nome"]) != nome_no_eproc(doc["nome"]) or linha["bytes"] != doc["bytes"]
            or linha["tipo"] != doc["tipo_id"] or linha["sigilo"] != doc["sigilo_id"] or linha["obs"] != doc.get("observacao", "")):
        raise ErroPortal("Nome, ordem, tamanho, tipo ou sigilo de um PDF na seleção do eproc diverge da conferência.")
    # Sempre confira o conteúdo já preparado. Para uma nova inclusão, confira-o
    # também quando o tribunal tiver alterado o nome fornecido pelo aplicativo.
    sha = linha.get("sha256")
    if sha is None and linha["nome"] != doc["nome"]:
        sha = _hash_publicado(pag, linha.get("url")) or ""
    if sha is not None and sha != doc["sha256"]:
        raise ErroPortal("O conteúdo do PDF na seleção do eproc diverge da versão confirmada.")


def _selecionados(pag, numero, documentos, ignorar=()):
    linhas = [l for l in _linhas_documentos(pag, numero) if l["id"] not in ignorar]
    if len(linhas) != len(documentos):
        raise ErroPortal("A quantidade de documentos na seleção do eproc diverge da conferência.")
    for linha, doc in zip(linhas, documentos):
        _conferir_pdf(pag, linha, doc)
    return {l["id"] for l in linhas}


def _hash_publicado(pag, url):
    if not url or not _oficial(url):
        return None
    # A consulta usa a sessão e as mesmas restrições de origem da aba dos autos.
    return pag.evaluate(r"""async href => {
        let url = new URL(href);
        const permitido = u => u.origin === location.origin && /^acessar_documento\w*$/.test(u.searchParams.get('acao'));
        for (let i = 0; i < 3 && permitido(url); i++) {
            const r = await fetch(url, {mode:'same-origin', redirect:'error', signal:AbortSignal.timeout(15000)});
            if (!r.ok) return null;
            const dados = new Uint8Array(await r.arrayBuffer());
            if (String.fromCharCode(...dados.slice(0,5)) === '%PDF-') {
                const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', dados));
                return Array.from(hash, b=>b.toString(16).padStart(2,'0')).join('');
            }
            if (!r.headers.get('content-type')?.includes('html')) return null;
            const doc = new DOMParser().parseFromString(new TextDecoder().decode(dados), 'text/html');
            const fontes = [...doc.querySelectorAll('iframe[src],frame[src],embed[src],object[data]')]
              .map(e => new URL(e.getAttribute('src') || e.getAttribute('data'), url)).filter(permitido);
            if (fontes.length !== 1) return null;
            url = fontes[0];
        }
        return null;
    }""", url)


def _pendentes(pag, numero):
    linhas = _linhas_documentos(pag, numero)
    total = pag.locator("#hdnNumDocumentos").input_value().strip() or "0"
    if not total.isdigit() or int(total) != len(linhas):
        raise ErroPortal("A tabela de documentos pendentes do eproc está incompleta. Consulte novamente.")
    for linha in linhas:
        if not linha.get("processo") or not linha.get("url"):
            raise ErroPortal("Há um PDF pendente sem vínculo verificável com estes autos. Confira a seleção no eproc.")
        linha["sha256"] = _hash_publicado(pag, linha["url"])
        if not linha["sha256"]:
            raise ErroPortal("O eproc não disponibilizou o PDF pendente para conferência.")
    return linhas


def _conferir_evento(pag, numero, url, ultimo, evento, ids, documentos):
    # A capa identifica a petição pelos próprios documentos juntados. O número
    # sequencial é o comprovante do ato dentro destes autos.
    if not pag.locator("#txtNumProcesso").is_visible() or not pag.locator("#tblEventos").is_visible():
        pag.goto(url, wait_until="domcontentloaded")
    _autos(pag, numero)
    pag.locator('#tblEventos tr[id^="trEvento"]').first.wait_for()
    novos = [e for e in _eventos(pag) if e["seq"] > ultimo and len(e["links"]) == len(documentos)]
    vinculados = [e for e in novos if set(e["ids"]) == ids]
    if len(vinculados) == 1:
        return vinculados[0]["seq"]
    # O tribunal pode dar outros identificadores aos documentos ao efetivar o evento.
    hashes = sorted(d["sha256"] for d in documentos)
    confirmados = []
    for e in novos:
        if not e["descricao"].casefold().startswith(evento.casefold()):
            continue
        publicados = [_hash_publicado(pag, link) for link in e["links"]]
        if all(publicados) and sorted(publicados) == hashes:
            confirmados.append(e["seq"])
    if len(confirmados) == 1:
        return confirmados[0]
    raise ErroPortal("Não foi possível identificar nos autos o evento dos documentos enviados.")


@contextmanager
def _formulario(nav, alvo, consulta=False):
    _usar(nav)
    url = _destino(alvo["url"], "processo_selecionar")
    pag = nav.ctx.new_page()
    def rota(r):
        req = r.request
        if _oficial(req.url):
            if not consulta:
                return r.fallback()
            q = parse_qs(urlsplit(req.url).query)
            acao = (q.get("acao_ajax") or q.get("acao") or [""])[0]
            if acao in ("processo_selecionar", "processo_movimento_consultar") and req.method != "GET":
                return r.abort()
            if req.method == "GET" and re.fullmatch(r"acessar_documento\w*", acao):
                return r.fallback()
            if acao in CONSULTAS or CONSULTA_MODULO.match(acao) or (not acao and req.method == "GET" and
                    req.resource_type in ("stylesheet", "script", "image", "font", "media")):
                return r.fallback()
        r.abort()
    pag.route("**/*", rota)
    pag.set_default_timeout(20000)
    try:
        pag.goto(url, wait_until="domcontentloaded")
        _autos(pag, alvo["numero"])
        linhas = _eventos(pag)
        if not linhas:
            raise ErroPortal("A tabela de eventos do processo não foi encontrada.")
        link = pag.get_by_role("link", name="Movimentar/Peticionar", exact=True).first
        form = _destino(urljoin(pag.url, link.get_attribute("href") or ""), "processo_movimento_consultar")
        pag.goto(form, wait_until="domcontentloaded")
        _autos(pag, alvo["numero"], formulario=True)
        yield pag, max(e["seq"] for e in linhas)
    finally:
        pag.close()


def _opcoes(pag, campo, listar):
    pag.locator("#" + listar).click()
    menu = pag.locator("#divInfraAjax" + campo)
    menu.wait_for()
    pag.wait_for_function("id => !!document.getElementById(id)?.innerText.trim()", arg="divInfraAjax" + campo)
    textos = menu.locator("button, a, [role=option]").all_inner_texts() or menu.inner_text().splitlines()
    return list(dict.fromkeys(t.strip() for t in textos if t.strip()))


def opcoes(nav, alvo, evento, prazos):
    with _formulario(nav, alvo, consulta=True) as (pag, _):
        eventos = _opcoes(pag, "txtEvento", "lblListarEvento")
        resultado = {"eventos": eventos, "prazos": [], "tipos": [], "sigilos": [], "pendentes": [], "obrigatorio": False}
        if evento not in eventos:
            return resultado
        _escolher(pag, "txtEvento", "lblListarEvento", evento, aberto=True)
        resultado["pendentes"] = [{k: l[k] for k in ("id", "nome", "sha256")} for l in _pendentes(pag, alvo["numero"])]
        resultado["prazos"] = [a["seq"] for _, a in _caixas_prazos(pag, prazos) if a]
        resultado["obrigatorio"] = pag.locator("#hdnEventoPrazoObrigatorio").input_value() == "S"
        resultado["tipos"] = _opcoes(pag, "txtTipo_1", "lblListarTipo_1")
        resultado["sigilos"] = pag.locator("#selIdSigilo_1 option").evaluate_all(
            "os=>os.filter(o=>o.value && !o.disabled).map(o=>o.textContent.trim())")
        return resultado


# "Abrir Prazo" da lista "Processos pendentes de citação/intimação" (Painel do Advogado): lança "Confirmada a intimação
# eletrônica" e passa o processo para "Processos com prazo em aberto". Nas intimações pelo DJEN o eproc pode não
# oferecer o botão (o prazo abre sozinho depois da publicação).
RE_ABRIR_PRAZO = re.compile(r"^\s*abrir\s+(?:o\s+)?prazos?(?:\s+selecionados?)?\s*$", re.I)
# Resposta do eproc (TJPR, 23/11/2026) quando o prazo não pode ser aberto pelo advogado, como nas intimações pelo
# DJEN, cujo prazo abre sozinho depois da publicação.
RE_NAO_APTO = re.compile(r"nenhum prazo apto para abertura", re.I)
NAO_APTO = "nao_apto"
RE_CONFIRMA_ABERTURA = re.compile(r"abr\w*.{0,80}prazo|prazo.{0,80}abert|abertura|ci[eê]ncia|intima", re.I | re.S)
JS_LINHAS_PENDENTES = r"""() => {
  const cnj = /(\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}|\d{20})(?!\d)/;
  const vistas = new Set(), linhas = [];
  document.querySelectorAll('[data-fl-linha]').forEach(e => e.removeAttribute('data-fl-linha'));
  for (const a of document.querySelectorAll('a[href*="acao=processo_selecionar"]')) {
    const tr = a.closest('tr'), m = cnj.exec(a.textContent || '');
    if (!tr || !m || vistas.has(tr)) continue;
    vistas.add(tr);
    tr.setAttribute('data-fl-linha', String(linhas.length));
    const caixas = tr.querySelectorAll('input[type=checkbox]');
    linhas.push({numero: m[1].replace(/\D/g, ''), texto: (tr.innerText || tr.textContent || '').replace(/\s+/g, ' ').trim(),
                 caixas: caixas.length, marcada: caixas.length === 1 && caixas[0].checked});
  }
  return linhas;
}"""
JS_BOTOES_ABRIR = r"""(fonte) => {
  const re = new RegExp(fonte, 'i');
  const vis = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  document.querySelectorAll('[data-fl-abrir]').forEach(e => e.removeAttribute('data-fl-abrir'));
  const achados = [...document.querySelectorAll('button, input[type=button], input[type=submit], a')].filter(e => vis(e) &&
    [e.innerText, e.value, e.title, e.getAttribute('aria-label')].some(t => t && re.test(t.replace(/\s+/g, ' '))));
  achados.forEach((e, i) => e.setAttribute('data-fl-abrir', String(i)));
  // O eproc repete a barra de botões no alto e no fim da lista (mesmo id e mesma ação).
  return achados.map(e => [e.id || '', e.getAttribute('onclick') || '', e.getAttribute('href') || ''].join('|'));
}"""
# Valores das caixas marcadas, como o eproc os junta em #hdnInfraItensSelecionados (separados por vírgula).
JS_SELECIONADOS = r"""() => {
  const h = document.getElementById('hdnInfraItensSelecionados');
  const marcadas = [...document.querySelectorAll('tr[data-fl-linha] input[type=checkbox]')].filter(c => c.checked)
    .map(c => c.value);
  return {campo: h ? h.value.split(',').filter(Boolean) : null, marcadas};
}"""


def _guardar_pendentes(pag, diagnostico, sufixo="pendentes"):
    try:
        diagnostico(pag.content(), sufixo)
    except Exception:  # noqa: BLE001 - o diagnóstico nunca derruba a operação
        pass


def abrir_prazo(nav, url_lista, alvo, etapa, diagnostico=lambda html, sufixo: None, ao_clicar=lambda: None):
    """Abre no eproc ("Abrir Prazo") as intimações pendentes de `alvo`, marcando só as linhas deste processo.

    `ao_clicar` é chamado logo antes do clique (a partir daí o prazo pode ter aberto). Devolve NAO_APTO quando o eproc
    responde que não há prazo apto para abertura; senão, quem chama confere, relendo as listas, que o prazo abriu."""
    _usar(nav)
    pendentes = [a for a in alvo.get("intimacoes") or [] if isinstance(a, dict) and a.get("situacao") == "ciencia"]
    if not pendentes:
        return False
    if not url_lista or not _oficial(url_lista):
        raise ErroPortal("O eproc não indicou a lista de pendentes de citação/intimação. Atualize a lista e tente de novo.")
    numero = re.sub(r"\D", "", alvo["numero"])
    pag = nav.ctx.new_page()
    avisos = []
    aceitar = False
    def dialogo(d):
        if aceitar and d.type == "confirm" and RE_CONFIRMA_ABERTURA.search(d.message or ""):
            d.accept()
            return
        avisos.append(d.message)
        d.dismiss()
    pag.on("dialog", dialogo)
    pag.route("**/*", lambda r: r.fallback() if _oficial(r.request.url) else r.abort())
    pag.set_default_timeout(20000)
    abertas = set(nav.ctx.pages)
    clicado = False
    try:
        pag.goto(url_lista, wait_until="domcontentloaded")
        try:
            pag.locator('a[href*="acao=processo_selecionar"]').first.wait_for(timeout=20000)
        except TempoEsgotado:
            _guardar_pendentes(pag, diagnostico)
            raise ErroPortal("A lista de pendentes de citação/intimação do eproc não carregou. Tente novamente.") from None
        linhas = pag.evaluate(JS_LINHAS_PENDENTES)
        nossas = [i for i, l in enumerate(linhas) if l["numero"] == numero]
        # Cada intimação pendente do aplicativo numa única linha, e nenhuma outra linha deste processo.
        datas = [a.get("data_envio") or "" for a in pendentes]
        casadas = {i for i in nossas for d in datas if d and d in linhas[i]["texto"]}
        if (not nossas or any(not d or sum(d in linhas[i]["texto"] for i in nossas) != 1 for d in datas)
                or casadas != set(nossas) or len(nossas) != len(pendentes)):
            _guardar_pendentes(pag, diagnostico)
            raise ErroPortal("A intimação pendente deste processo mudou no eproc. Atualize a lista e confira a peça.")
        if any(linhas[i]["caixas"] != 1 for i in nossas):
            _guardar_pendentes(pag, diagnostico)
            raise ErroPortal("O eproc não mostrou a caixa de seleção da intimação pendente. Abra o prazo no eproc.")
        etapa("Abrindo a intimação no eproc (Abrir Prazo).")
        marcadas = pag.locator('table:has(a[href*="acao=processo_selecionar"]) input[type=checkbox]:checked')
        for _ in range(500):          # desmarcar "Selecionar tudo" pode desmarcar as demais
            if not marcadas.count():
                break
            marcadas.first.set_checked(False)
        for i in nossas:
            pag.locator(f'tr[data-fl-linha="{i}"] input[type=checkbox]').set_checked(True)
        linhas = pag.evaluate(JS_LINHAS_PENDENTES)
        sel = pag.evaluate(JS_SELECIONADOS)
        if ({i for i, l in enumerate(linhas) if l["marcada"]} != set(nossas) or avisos or len(sel["marcadas"]) != len(nossas)
                or (sel["campo"] is not None and sorted(sel["campo"]) != sorted(sel["marcadas"]))):
            _guardar_pendentes(pag, diagnostico)
            raise ErroPortal("O eproc não manteve a seleção só deste processo. Abra o prazo no eproc.")
        if len(set(pag.evaluate(JS_BOTOES_ABRIR, RE_ABRIR_PRAZO.pattern))) != 1:
            _guardar_pendentes(pag, diagnostico)
            raise ErroPortal("O eproc não ofereceu “Abrir Prazo” para esta intimação (nas intimações pelo DJEN, o prazo "
                             "abre sozinho depois da publicação). Nada foi protocolado.")
        botao = pag.locator('[data-fl-abrir="0"]')
        botao.click(trial=True)
        aceitar = True
        ao_clicar()
        clicado = True
        botao.click()
        try:
            pag.wait_for_load_state("domcontentloaded", timeout=30000)
            pag.wait_for_function(r"""() => /movimenta[çc][ãa]o processual em bloco|sucesso|erro|n[ãa]o foi poss[ií]vel/i
                                    .test(document.body?.innerText || '')""", timeout=30000)
        except ErroNavegador:
            pass      # a conferência é feita pela leitura das listas
        _guardar_pendentes(pag, diagnostico, "abertura")
        try:
            texto = pag.evaluate("() => document.body ? document.body.innerText : ''")
        except ErroNavegador:
            texto = ""
        return NAO_APTO if RE_NAO_APTO.search(texto or "") else True
    except ErroNavegador:
        if clicado:
            return True
        _guardar_pendentes(pag, diagnostico)
        raise ErroPortal("O eproc não concluiu a preparação da abertura do prazo. Nada foi protocolado.") from None
    finally:
        for extra in [p for p in nav.ctx.pages if p not in abertas]:
            try:
                extra.close()
            except Exception:  # noqa: BLE001
                pass
        try:
            pag.close()
        except Exception:  # noqa: BLE001
            pass


def peticionar(nav, alvo, evento, prazos, documentos, pasta, etapa, substituir=()):
    with _formulario(nav, alvo) as (pag, ultimo):
        return _enviar(pag, alvo, ultimo, evento, prazos, documentos, pasta, etapa, substituir)


# Renúncia ao prazo: evento próprio do formulário Movimentar/Peticionar, sem documentos (manuais do eproc para
# advogados do TJSP e do TJMG: "Renúncia ao Prazo", com os prazos marcados e nenhum documento). O nome exato varia
# entre tribunais e versões; o evento é escolhido pela lista que o próprio eproc oferece no processo.
RE_EVENTO_RENUNCIA = re.compile(r"ren[uú]ncia\s+(?:ao|de|do)\s+prazos?", re.I)
# Intimação que o eproc não deixa abrir (DJEN, ainda sem prazo aberto): "Ciência, com Renúncia ao Prazo" dá a ciência e
# renuncia num ato só (InfoEproc nº 98 do TJSP). Só é usado se o formulário mostrar o prazo dessa intimação.
RE_EVENTO_CIENCIA_RENUNCIA = re.compile(r"ci[eê]ncia\s*,?\s*com\s+ren[uú]ncia\s+(?:ao|de|do)\s+prazos?", re.I)
RE_CONFIRMA_RENUNCIA = r"(?:o peticionamento|a movimentação|a renúncia(?: ao prazo)?)"


def _simples(texto):
    texto = unicodedata.normalize("NFKD", str(texto or "").casefold())
    return " ".join("".join(c for c in texto if not unicodedata.combining(c)).split())


def renunciar(nav, alvo, prazos, etapa, ciencia=False, diagnostico=lambda html, sufixo: None):
    """Lança a renúncia aos prazos indicados e devolve (sequência do evento nos autos, nome do evento usado).
    `ciencia`: a intimação ainda não tem prazo aberto (DJEN); usa "Ciência, com Renúncia ao Prazo"."""
    with _formulario(nav, alvo) as (pag, ultimo):
        return _enviar_renuncia(pag, alvo, ultimo, prazos, etapa, ciencia, diagnostico)


def _enviar_renuncia(pag, alvo, ultimo, prazos, etapa, ciencia=False, diagnostico=lambda html, sufixo: None):
    numero = alvo["numero"]
    avisos = []
    envio_final = False
    def dialogo(d):
        if envio_final and d.type == "confirm" and re.fullmatch(
                r"\s*(?:Confirma|Deseja (?:confirmar|realizar)) " + RE_CONFIRMA_RENUNCIA +
                r"(?: (?:no|do) processo " + re.escape(numero) + r")?\s*\?\s*", d.message, re.I):
            d.accept()
            return
        avisos.append(d.message)
        d.dismiss()
    pag.on("dialog", dialogo)
    try:
        if not prazos:
            raise ErroPortal("Nenhum prazo foi indicado para a renúncia.")
        etapa("Escolhendo o evento de ciência com renúncia ao prazo no eproc." if ciencia
              else "Escolhendo o evento de renúncia ao prazo no eproc.")
        if ciencia:
            nomes = [e for e in _opcoes(pag, "txtEvento", "lblListarEvento") if RE_EVENTO_CIENCIA_RENUNCIA.fullmatch(e.strip())]
            nome_evento = "“Ciência, com Renúncia ao Prazo”"
        else:
            nomes = [e for e in _opcoes(pag, "txtEvento", "lblListarEvento") if RE_EVENTO_RENUNCIA.fullmatch(e.strip())
                     and not re.search(r"ci[eê]ncia", e, re.I)]
            nome_evento = "de renúncia ao prazo"
        if len(nomes) != 1:
            _guardar_pendentes(pag, diagnostico, "renuncia")
            raise ErroPortal(f"O eproc não ofereceu um único evento {nome_evento} neste processo. Nada foi enviado.")
        evento = nomes[0]
        _escolher(pag, "txtEvento", "lblListarEvento", evento, aberto=True)
        if not pag.locator("#hdnEvento").input_value():
            raise ErroPortal("O eproc não confirmou o evento de renúncia ao prazo.")
        try:
            _marcar_prazos(pag, prazos, marcar=True)
        except ErroPortal:
            _guardar_pendentes(pag, diagnostico, "renuncia")
            if ciencia:
                raise ErroPortal("O eproc não permite abrir este prazo (intimação pelo DJEN) e o formulário não mostra "
                                 "o prazo para a ciência com renúncia. Nada foi enviado. Tente de novo depois que o "
                                 "prazo abrir.") from None
            raise ErroPortal("O formulário do eproc não mostra todos os prazos deste processo para a renúncia. "
                             "Nada foi enviado.") from None
        # Os PDFs que estiverem na seleção seguiriam junto com a renúncia.
        if pag.locator(DOCS).count():
            raise ErroPortal("Há PDFs pendentes na seleção de documentos do eproc. Retire-os no eproc antes de "
                             "renunciar: eles seriam juntados com a renúncia. Nada foi enviado.")
        _autos(pag, numero, formulario=True)
        _marcar_prazos(pag, prazos, marcar=False)
        if avisos or pag.locator("#txtEvento").input_value().strip() != evento:
            raise ErroPortal("O tribunal exibiu um aviso ou alterou o evento. Confira a movimentação no eproc.")
        if not _oficial(pag.locator("#frmProcessoLista").evaluate("f=>f.action")):
            raise ErroPortal("O formulário não aponta para o eproc.")
        botao = pag.get_by_role("button", name="Peticionar", exact=True).last
        botao.click(trial=True)
        etapa("Renunciando ao prazo pela sessão do advogado no eproc.", enviando=True)
        envio_final = True
        with pag.expect_navigation(wait_until="domcontentloaded", timeout=60000):
            botao.click()
        return _conferir_renuncia(pag, numero, alvo["url"], ultimo), evento
    except ErroNavegador:
        if avisos:
            raise ErroPortal("O eproc solicitou uma conferência. " + re.sub(r"https?://\S+", "", avisos[-1])[:220]) from None
        raise ErroPortal("O eproc não confirmou a etapa atual. Confira a sessão e a movimentação do processo.") from None


def _conferir_renuncia(pag, numero, url, ultimo):
    """O evento novo nos autos, sem documentos, cuja descrição fala em renúncia ao prazo."""
    if not pag.locator("#txtNumProcesso").is_visible() or not pag.locator("#tblEventos").is_visible():
        pag.goto(url, wait_until="domcontentloaded")
    _autos(pag, numero)
    pag.locator('#tblEventos tr[id^="trEvento"]').first.wait_for()
    novos = [e for e in _eventos(pag) if e["seq"] > ultimo and not e["links"]
             and re.search(r"renuncia\w*\s+(?:ao|de|do)\s+prazo", _simples(e["descricao"]))]
    if len(novos) == 1:
        return novos[0]["seq"]
    raise ErroPortal("Não foi possível identificar nos autos o evento da renúncia.")


def _retirar_pendente(pag, numero, anterior):
    id_doc = anterior["id"]
    atual = next((l for l in _linhas_documentos(pag, numero) if l["id"] == id_doc), None)
    if (not atual or not atual.get("processo") or atual["nome"] != anterior["nome"]
            or _hash_publicado(pag, atual.get("url")) != anterior["sha256"]):
        raise ErroPortal("O PDF pendente mudou desde a conferência. Abra novamente a seleção.")
    registro = pag.locator(f'{DOCS}[value="{id_doc}"]')
    registro.locator("xpath=ancestor::tr[1]").locator("a.btnExcluirDocumento").click()
    registro.wait_for(state="detached", timeout=15000)
    _aguardar_formulario(pag)


def _enviar(pag, alvo, ultimo, evento, prazos, documentos, pasta, etapa, substituir):
    numero = alvo["numero"]
    avisos = []
    envio_final = False
    confirmacao_exclusao = None
    def dialogo(d):
        if d.type == "confirm" and confirmacao_exclusao and d.message.strip() == confirmacao_exclusao:
            d.accept()
            return
        if envio_final and d.type == "confirm" and re.fullmatch(
                r"\s*(?:Confirma|Deseja (?:confirmar|realizar)) (?:o peticionamento|a movimentação)"
                r"(?: (?:no|do) processo " + re.escape(numero) + r")?\s*\?\s*", d.message, re.I):
            d.accept()
            return
        avisos.append(d.message)
        d.dismiss()
    pag.on("dialog", dialogo)
    def retirar(anteriores):
        nonlocal confirmacao_exclusao
        for anterior in anteriores:
            etapa(f"Substituindo o PDF pendente da versão {anterior['versao']} na seleção do eproc.")
            confirmacao_exclusao = f'Confirma exclusão do Documento "{anterior["nome"]}"?'
            try:
                _retirar_pendente(pag, numero, anterior)
            finally:
                confirmacao_exclusao = None
    try:
        _escolher(pag, "txtEvento", "lblListarEvento", evento)
        if not pag.locator("#hdnEvento").input_value() or pag.locator("#hdnDocumentoProibido").input_value() == "S":
            raise ErroPortal("Este evento não permite a juntada de petição.")
        _marcar_prazos(pag, prazos, marcar=True)
        pendentes = _pendentes(pag, numero)
        por_id = {s["id"]: s for s in substituir}
        visiveis = {l["id"]: l for l in pendentes}
        if any(s["id"] not in visiveis or any(s[k] != visiveis[s["id"]][k] for k in ("nome","sha256")) for s in substituir):
            raise ErroPortal("Os documentos pendentes mudaram desde a conferência. Abra novamente a seleção.")
        classificados = []
        sigilo_inicial = pag.locator("#selIdSigilo_1").input_value()
        for linha in pendentes:
            if linha["id"] in por_id:
                continue
            ordem = len(classificados)
            if ordem >= len(documentos) or linha["sha256"] != documentos[ordem]["sha256"]:
                raise ErroPortal("Há um PDF pendente diferente da seleção confirmada. Revise os documentos no aplicativo.")
            doc = _classificar(pag, 1, documentos[ordem])
            _conferir_pdf(pag, linha, doc)
            classificados.append(doc)
            pag.locator("#selIdSigilo_1").select_option(value=sigilo_inicial)
        faltantes = documentos[len(classificados):]
        nomes = {nome_no_eproc(d["nome"]) for d in faltantes}
        # O tribunal impede adicionar dois PDFs com o mesmo nome. Nos demais casos,
        # conservamos a cópia anterior até conferir a inclusão da nova.
        colisoes = [s for s in substituir if nome_no_eproc(s["nome"]) in nomes]
        restantes = [s for s in substituir if s not in colisoes]
        retirar(colisoes)
        if faltantes:
            etapa("Enviando os PDFs conferidos para a seleção de documentos do eproc.")
            for i, d in enumerate(faltantes, 1):
                if i > 1:
                    pag.locator("#lblAdicionarDocumento").click()
                classificados.append(_classificar(pag, i, d, pasta))
            pag.locator("#btnEnviarArquivos").click()
            pag.wait_for_function("n => document.querySelectorAll('#tbDocumentosCadastradas input[name=hdnDoc]').length >= n",
                                  arg=len(documentos) + len(restantes), timeout=90000)
            _aguardar_formulario(pag)
        if restantes:
            _selecionados(pag, numero, classificados, {s["id"] for s in restantes})
            _marcar_prazos(pag, prazos, marcar=False)
            if avisos:
                raise ErroPortal("O tribunal exibiu um aviso ao preparar os PDFs. Confira a seleção.")
            retirar(restantes)
        ids = _selecionados(pag, numero, classificados)
        _autos(pag, numero, formulario=True)
        _marcar_prazos(pag, prazos, marcar=False)
        if avisos or pag.locator("#txtEvento").input_value().strip() != evento:
            raise ErroPortal("O tribunal exibiu um aviso ou alterou o evento. Confira a movimentação no eproc.")
        destino_final = pag.locator("#frmProcessoLista").evaluate("f=>f.action")
        if not _oficial(destino_final):
            raise ErroPortal("O formulário não aponta para o eproc.")
        botao = pag.get_by_role("button", name="Peticionar", exact=True).last
        botao.click(trial=True)
        etapa("Peticionando pela sessão do advogado no eproc.", enviando=True)
        envio_final = True
        with pag.expect_navigation(wait_until="domcontentloaded", timeout=60000):
            botao.click()
        return _conferir_evento(pag, numero, alvo["url"], ultimo, evento, ids, documentos)
    except ErroNavegador:
        if avisos:
            raise ErroPortal("O eproc solicitou uma conferência. " + re.sub(r"https?://\S+", "", avisos[-1])[:220]) from None
        raise ErroPortal("O eproc não confirmou a etapa atual. Confira a sessão e a movimentação do processo.") from None
