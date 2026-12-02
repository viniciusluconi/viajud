"""Fluxo de escrita do Projudi na aba do processo escolhido, isolado do coletor."""
import re
import time
import unicodedata
from collections import Counter
from contextlib import contextmanager
from urllib.parse import urlsplit

from playwright.sync_api import Error as ErroNavegador

ORIGEM = "https://projudi.tjpr.jus.br"
AUTOS_1G = "/projudi/processo.do"
AUTOS_2G = "/projudi/processo/recursal/recurso.do"
CUMPRIR = "/projudi/processo/cumprirIntimacao.do"
CATALOGO = "/projudi/processo/tipoDocumento.do"

def caminho_autos(alvo):
    url = alvo.get("url") or ""
    if not _oficial(url):
        raise ErroPortal("O endereço dos autos da Mesa do Advogado é inválido.")
    u = urlsplit(url)
    if (u.path == AUTOS_2G and not u.fragment and re.fullmatch(r"_tj=[a-fA-F0-9]+", u.query)
            and alvo.get("intimacoes") and all(a.get("origem_ato") == "recurso" for a in alvo["intimacoes"])):
        return AUTOS_2G
    if u.path == AUTOS_1G and not any(a.get("origem_ato") == "recurso" for a in alvo.get("intimacoes", [])):
        return AUTOS_1G
    raise ErroPortal("O link dos autos não corresponde ao grau e aos atos selecionados.")
CNJ = re.compile(r"\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}")
RECIBO = re.compile(r"Operação\s+realizada\s+com\s+sucesso\s*\.?\s*Protocolo\s*:\s*([0-9]{1,64})(?![\w/-]|[.,]\d)", re.I)
# Conferência manual: aceita também a mensagem com outra redação ("Protocolo nº …") ou só o número do protocolo.
CONFERENCIA = re.compile(r"(?:.{0,200}?protocolo\D{0,6})?([0-9]{6,64})[\s.!]*", re.I | re.S)


def numero_conferido(texto):
    texto = str(texto or "").strip()
    m = RECIBO.fullmatch(texto) or CONFERENCIA.fullmatch(texto)
    return m[1] if m else None
MODAL = '[role=dialog], [role=alertdialog], .ui-dialog, .modal, .swal2-popup, .jconfirm-box'
ROTULO_TIPO = re.compile(r"tipo\s+(?:de\s+)?documento", re.I)


class ErroPortal(RuntimeError):
    pass


def _oficial(url):
    return url.startswith(ORIGEM + "/")


def _confirma_leitura_conjunta(texto):
    return (re.search(r"\b(?:duas|dois|2|amb[oa]s|tod[oa]s|outras|demais|mais de uma?)\b", texto, re.I)
            and re.search("intima[çc]|prazo", texto, re.I)
            and re.search(r"abrir|abert|ci[eê]ncia|leitura|\bler\b|lid[oa]s|visualiz", texto, re.I))


def _exato(texto):
    return re.compile(r"^\s*" + r"\s+".join(map(re.escape, texto.split())) + r"\s*$", re.I)


def _rotulados(raiz, nome):
    padrao = _exato(nome)
    por_titulo = raiz.get_by_title(padrao).locator(
        "xpath=ancestor-or-self::*[self::button or self::input or self::a or @onclick][1]")
    return (raiz.get_by_role("button", name=padrao).or_(raiz.get_by_role("link", name=padrao))
            .or_(por_titulo).or_(raiz.locator("[onclick]").filter(has_text=padrao)))


def _destino_do_ato(ato, linhas):
    evento = " ".join(ato.get("evento", "").casefold().split())
    padrao = re.compile(r"(?<!\w)" + re.escape(evento) + r"(?!\w)") if evento else None
    por_evento = {k for k, textos in linhas.items() if padrao and any(padrao.search(t) for t in textos)}
    candidatas = por_evento or set(linhas)
    if len(por_evento) == 1:
        return next(iter(por_evento))
    # A Mesa e o quadro de pendências exibem as datas mesmo quando o texto do ato é abreviado.
    datas = {ato[k] for k in ("data_envio", "inicio_prazo", "final_prazo") if ato.get(k)}
    if len(datas) >= 2:
        por_datas = {k for k in candidatas if any(all(d in t for d in datas) for t in linhas[k])}
        if len(por_datas) == 1:
            return next(iter(por_datas))


def _guardar_diagnostico(tela, sufixo):
    """Guarda o HTML dos quadros abertos do Projudi (para ajustar a automação); nunca derruba a operação."""
    try:
        from .config import DIAGNOSTICO
        import datetime
        partes = []
        for fr in tela.frames(todas=True):
            try:
                partes.append(f"<!-- {urlsplit(fr.url).path} -->\n" + fr.content())
            except Exception:  # noqa: BLE001
                pass
        marca = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        DIAGNOSTICO.mkdir(parents=True, exist_ok=True)
        (DIAGNOSTICO / f"projudi_{marca}_{sufixo}.html").write_text("\n".join(partes), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def _nome_de_anexo(nome):
    # O Projudi extrai o PDF do .p7s e simplifica acentos e separadores no nome.
    base = re.sub(r"\.p7[sz]$", "", nome.casefold().strip())
    return "".join(c for c in unicodedata.normalize("NFKD", base) if c.isalnum())


def _anexos_do_quadro(fr):
    return fr.evaluate(r"""() => {
        for (const tabela of document.querySelectorAll('table')) {
            if (!tabela.getClientRects().length) continue;
            for (const tr of tabela.rows) {
                const titulos = [...tr.cells].map(c => c.innerText.replace(/\s+/g, ' ').trim().toLowerCase());
                if (!titulos.some(t => /^tamanho\s*\(kb\)$/.test(t)) ||
                    !titulos.some(t => t === 'descrição' || t === 'tipo do arquivo')) continue;
                const assinado = titulos.indexOf('assinado');
                return [...tabela.rows].filter(r => r.querySelector('input[name="ordem"]')).map(r => {
                    const link = [...r.querySelectorAll('a[href]')].find(a =>
                        a.origin === location.origin && a.pathname === '/projudi/upload.do');
                    return {nome: link?.innerText.trim() || '',
                            assinado: assinado >= 0 && r.cells[assinado]?.innerText.trim().toLowerCase() === 'sim'};
                });
            }
        }
        return null;
    }""")


def _mesmos_anexos(linhas, documentos):
    esperados = sorted(_nome_de_anexo(p.name) for p in documentos)
    return len(set(esperados)) == len(esperados) and sorted(_nome_de_anexo(l["nome"]) for l in linhas) == esperados


class Tela:
    def __init__(self, principal, quantidade):
        self.paginas = []
        self.primeira_aba = 0
        self.quadro_processo = None
        self.quantidade = quantidade
        self.abrindo = self.enviando = False
        self.erro_dialogo = self.recibo_alerta = ""
        self.adicionar_pagina(principal)

    def adicionar_pagina(self, pagina):
        self.paginas.append(pagina)
        pagina.on("popup", self.adicionar_pagina)
        pagina.on("dialog", self.dialogo)

    def dialogo(self, dialogo):
        texto = dialogo.message.strip()
        if self.abrindo and self.quantidade > 1 and dialogo.type == "confirm" and _confirma_leitura_conjunta(texto):
            dialogo.accept()
        elif self.enviando and dialogo.type == "alert" and (m := RECIBO.search(texto)):
            self.recibo_alerta = m[1]
            dialogo.accept()
        else:
            self.erro_dialogo = "O Projudi exibiu uma mensagem inesperada. Confira o processo no tribunal."
            dialogo.dismiss()

    def frames(self, todas=False):
        for pagina in reversed(self.paginas if todas else self.paginas[self.primeira_aba:]):
            if pagina.is_closed():
                continue
            for fr in pagina.frames:
                if not _oficial(fr.url) and not (fr.url == "about:blank" and fr.parent_frame and _oficial(fr.parent_frame.url)):
                    continue
                if fr.parent_frame and not fr.frame_element().is_visible():
                    continue
                yield fr

    def aguardar(self, procurar, descricao, limite=25):
        fim = time.monotonic() + limite
        while time.monotonic() < fim:
            if self.erro_dialogo:
                raise ErroPortal(self.erro_dialogo)
            try:
                encontrado = procurar()
                if encontrado:
                    return encontrado
            except ErroNavegador:
                pass  # o quadro ou a janela pode ter sido substituído durante a navegação
            time.sleep(0.2)
        raise ErroPortal(f"O Projudi não confirmou a etapa «{descricao}».")

    def controle(self, nome, raiz=None, incluir_desabilitados=False):
        achados = []
        for fr in ([raiz] if raiz else self.frames()):
            achados.extend(el for el in _rotulados(fr, nome).all()
                           if el.is_visible() and (incluir_desabilitados or el.is_enabled()))
        if len(achados) > 1:
            if nome == "Ver Intimação" and len(achados) == self.quantidade:
                return achados[0]
            raise ErroPortal(f"O Projudi exibiu mais de um controle «{nome}». Confira o processo.")
        return next(iter(achados), None)

    def clicar(self, nome):
        self.aguardar(lambda: self.controle(nome), nome).click(timeout=10000)

    def processo_aberto(self, numero):
        for fr in self.frames():
            if not _oficial(fr.url) or urlsplit(fr.url).path != getattr(self, "caminho_autos", AUTOS_1G):
                continue
            texto = fr.evaluate("() => document.body?.innerText || ''")
            if getattr(self, "caminho_autos", AUTOS_1G) == AUTOS_2G:
                titulo = fr.locator('h3').filter(has_text=re.compile(r"^\s*Recurso\s+"))
                texto = titulo.inner_text(timeout=3000) if titulo.count() == 1 else ""
            encontrado = CNJ.search(texto)
            if encontrado:
                if encontrado[0] != numero:
                    raise ErroPortal("O número exibido pelo Projudi diverge do processo selecionado.")
                self.primeira_aba = self.paginas.index(fr.page)
                self.quadro_processo = fr
                return True
        return False

    def abrir_pelo_numero(self, alvo):
        self.caminho_autos = caminho_autos(alvo)
        mesa = next((fr for fr in self.frames() if urlsplit(fr.url).path == "/projudi/usuario/mesaAdvogado.do"), None)
        pagina = alvo["paginaMesa"]
        if not mesa or not _oficial(pagina["acao"]) or urlsplit(pagina["acao"]).path != "/projudi/usuario/mesaAdvogado.do":
            raise ErroPortal("Não foi possível localizar a página da intimação na Mesa do Advogado.")
        # Exibe a mesma página, inclusive o destino Sociedade, no frame normal do Projudi.
        with mesa.expect_navigation(wait_until="domcontentloaded", timeout=20000):
            mesa.evaluate("""({acao, campos}) => {
                const f = document.createElement('form');
                f.method = 'POST'; f.action = acao;
                for (const [nome, valor] of campos) {
                    const input = document.createElement('input');
                    input.type = 'hidden'; input.name = nome; input.value = valor; f.append(input);
                }
                document.body.append(f); HTMLFormElement.prototype.submit.call(f);
            }""", pagina)
        links = mesa.get_by_role("link", name=_exato(alvo["numero"]))
        for link in links.all():
            href = link.evaluate("a => a.href")
            if link.is_visible() and _oficial(href) and urlsplit(href).path == self.caminho_autos:
                link.click(timeout=10000)
                self.aguardar(lambda: self.processo_aberto(alvo["numero"]), "número do processo")
                return
        raise ErroPortal("O link do número do processo não está mais na página de intimações.")

    def quadros_do_processo(self):
        pagina = next((p for p in reversed(self.paginas[self.primeira_aba:]) if not p.is_closed()), None)
        if not pagina:
            return
        raiz = self.quadro_processo
        if pagina != raiz.page or raiz.is_detached():
            raiz = pagina.main_frame  # janela aberta por Ver Intimação ou navegação da aba inteira
        for fr in self.frames():
            if fr.page != pagina:
                continue
            pai = fr
            while pai and pai != raiz:
                pai = pai.parent_frame
            if pai:
                yield fr

    def controle_prazo(self, alvo):
        controles, pendencias = {}, {}
        for fr in self.quadros_do_processo():
            candidatos = _rotulados(fr, "Cumprir prazo")
            if getattr(self, "caminho_autos", AUTOS_1G) == AUTOS_2G:
                candidatos = candidatos.or_(_rotulados(fr, "Cumprir"))
            for el in candidatos.element_handles():
                if not el.is_visible() or not el.is_enabled():
                    continue
                href, janela, linha = el.evaluate("""e => {
                    const a = e.closest('a[href]');
                    if (!a || a.closest('[onclick]') || !a.getAttribute('href').trim()
                           || a.getAttribute('href').trim().startsWith('#')) return ['', '', ''];
                    return [a.href, a.target, a.closest('tr')?.innerText || ''];
                }""")
                chave = (fr, href, janela) if _oficial(href) else el
                controles.setdefault(chave, el)
                # No processo, o botão da barra é geral. O link na pendência leva à intimação específica.
                if _oficial(href) and urlsplit(href).path == "/projudi/processo/cumprirIntimacao.do":
                    pendencias.setdefault(chave, []).append(" ".join(linha.casefold().split()))
        if len(pendencias) == 1:
            return controles[next(iter(pendencias))]
        if pendencias:
            destinos = {_destino_do_ato(ato, pendencias) for ato in alvo["intimacoes"]}
            if len(destinos) == 1 and None not in destinos:
                return controles[destinos.pop()]
        elif len(controles) <= 1:
            return next(iter(controles.values()), None)
        raise ErroPortal("Há ações de cumprimento para prazos distintos no processo. "
                         "Não foi possível identificar um destino único para a intimação da peça.")

    def etapa_leitura_conjunta(self, numero):
        for fr in self.quadros_do_processo():
            nos_autos = urlsplit(fr.url).path in (AUTOS_1G, AUTOS_2G)
            paineis = [m for m in fr.locator(MODAL).all() if m.is_visible()]
            for painel in paineis or fr.locator("body:visible").all():
                texto = painel.inner_text()
                if (paineis or not nos_autos) and _confirma_leitura_conjunta(texto):
                    for nome in ("Continuar", "Confirmar", "Sim", "OK"):
                        botao = self.controle(nome, painel)
                        if botao:
                            return "confirmar", botao
                if numero not in texto:
                    continue
                if nos_autos:
                    if fr.locator('#quadroPendencias').get_by_role("link", name=_exato("Cumprir prazo")).count() >= self.quantidade:
                        return "lida", None
                elif self.controle("Voltar", painel) or fr.locator("#cumprirButton:visible").count():
                    return "lida", None

    def ver_pendente(self, alvo):
        if 0 < alvo.get("quantidade_pendente", self.quantidade) < self.quantidade:
            painel = self.quadro_processo.locator("#quadroPendencias")
            links = painel.get_by_role("link", name=_exato("Ver Intimação"))
            pendentes = [l for l in links.all() if l.is_visible() and
                         not l.locator("xpath=ancestor::tr[1]").get_by_role("link", name=_exato("Cumprir prazo")).count()]
            if len(pendentes) == alvo["quantidade_pendente"]:
                return pendentes[0]
            raise ErroPortal("O quadro de pendências não identificou as intimações que ainda aguardam ciência.")
        return self.controle("Ver Intimação", self.quadro_processo)

    def abrir_intimacoes(self, alvo, etapa):
        url = self.quadro_processo.url
        ver = self.aguardar(lambda: self.ver_pendente(alvo), "Ver Intimação")
        etapa("Abrindo a intimação no processo selecionado.", ciencia=True)
        self.abrindo = True
        try:
            ver.click(timeout=10000)
            if self.quantidade > 1:
                def leitura():
                    return self.etapa_leitura_conjunta(alvo["numero"])
                acao, botao = self.aguardar(leitura, "ciência das intimações do processo")
                if acao == "confirmar":
                    botao.click(timeout=10000)
                    self.aguardar(lambda: (leitura() or (None,))[0] == "lida", "leitura conjunta confirmada")
                self.voltar_ao_processo(url, alvo["numero"])
        finally:
            self.abrindo = False

    def voltar_ao_processo(self, url, numero):
        for pg in reversed(self.paginas[self.primeira_aba + 1:]):
            if not pg.is_closed():
                pg.close()
        quadro = self.quadro_processo
        if quadro.is_detached():
            quadro = quadro.page.main_frame
        quadro.goto(url, wait_until="domcontentloaded", timeout=25000)
        self.aguardar(lambda: self.processo_aberto(numero), "retorno aos autos após a ciência")

    def formulario_prazos(self):
        for fr in self.quadros_do_processo():
            if urlsplit(fr.url).path == "/projudi/processo/intimacaoAdvogado.do":
                form = fr.locator('form[name="intimacaoAdvogadoForm"]')
                if (form.count() == 1 and form.locator('input[name="codIntimacao"]').count()
                        and fr.evaluate("document.readyState !== 'loading'")):
                    return form

    def marcar_prazos(self, form, alvo):
        # Identifica as linhas pelos mesmos dados da Mesa. O seletor geral "checker" também marca outros autos.
        def normalizar(s):
            return " ".join(unicodedata.normalize("NFC", s).casefold().split())

        esperados = Counter((a.get("data_envio"), normalizar((a.get("linhas") or [a.get("parte_juizo") or ""])[0]))
                            for a in alvo["intimacoes"])
        encontrados = Counter()
        controles = {}
        selecionados = set()
        seletor = 'input[type=checkbox][name="codIntimacao"]'
        for el in form.locator(seletor).element_handles():
            codigo, autos, parte, postagem = el.evaluate(r"""e => {
                const tr = e.closest('tr'), tabela = tr?.closest('table');
                const titulos = [...(tabela?.rows[0]?.cells || [])].map(c => c.innerText.trim().toLowerCase());
                const celula = re => tr?.cells[titulos.findIndex(t => re.test(t))]?.innerText.trim() || '';
                return [e.value, celula(/número do processo/), celula(/parte intimada/), celula(/postagem/)];
            }""")
            if not codigo or codigo in controles:
                raise ErroPortal("O Projudi repetiu ou omitiu o identificador de uma intimação.")
            controles[codigo] = el
            if CNJ.findall(autos) != [alvo["numero"]] or not el.is_visible() or not el.is_enabled():
                continue
            parte = normalizar(parte)
            partes = [k for k in esperados if k[0] in re.findall(r"\d{2}/\d{2}/\d{4}", postagem) and k[1]
                      and (parte == k[1] or parte.startswith(k[1] + " ("))]
            if len(partes) == 1:
                encontrados[partes[0]] += 1
                selecionados.add(codigo)
        if encontrados != esperados:
            raise ErroPortal("A relação de prazos do Projudi não corresponde a todas as intimações da peça. "
                             "Confira os destinatários e as datas de postagem.")
        for codigo, el in controles.items():
            marcar = codigo in selecionados
            if el.is_checked() != marcar:
                el.set_checked(marcar, timeout=8000)
        marcados = form.locator(seletor + ":checked").evaluate_all("els => els.map(e => e.value)")
        if sorted(marcados) != sorted(selecionados):
            raise ErroPortal("O Projudi não manteve a seleção conjunta das intimações.")

    def cumprir_em_conjunto(self, alvo):
        geral = self.quadro_processo.get_by_role("button", name=_exato("Cumprir prazo"))
        self.aguardar(lambda: geral if geral.count() == 1 and geral.is_visible() and geral.is_enabled() else None,
                      "botão Cumprir prazo na página do processo").click(timeout=10000)
        form = self.aguardar(self.formulario_prazos, "relação de intimações para cumprimento conjunto")
        self.marcar_prazos(form, alvo)
        proximo = self.aguardar(lambda: self.controle("Cumprir prazo", form), "cumprimento das intimações selecionadas")
        proximo.click(timeout=10000)

    def campo_tipo(self, tipo):
        for fr in self.frames():
            for campo in fr.locator("select:visible").all():
                if campo.locator("option").filter(has_text=_exato(tipo)).count() == 1:
                    return campo
            campo = (fr.get_by_label(ROTULO_TIPO).or_(fr.get_by_placeholder(ROTULO_TIPO))
                     .or_(fr.locator('input:is([id*="tipoDoc" i], [name*="tipoDoc" i], [id*="tipoDeDoc" i])'))
                     .or_(fr.locator('tr').filter(has=fr.locator('td, th, label').filter(
                         has_text=re.compile(r"^\s*\*?\s*tipo de documento\s*[:*]?\s*$", re.I))).locator(
                             'input[type=text], input:not([type]), [role=combobox]')))
            visiveis = [c for c in campo.all() if c.is_visible() and c.is_enabled()]
            if len(visiveis) == 1:
                return visiveis[0]

    def abrir_catalogo_movimentos(self):
        nome = "Seleção de Tipo de Documento"
        quadro = self.aguardar(lambda: next((fr for fr in self.quadros_do_processo()
            if _oficial(fr.url) and urlsplit(fr.url).path == CUMPRIR and fr.get_by_role("link", name=_exato(nome)).count() == 1), None), nome)
        quadro.get_by_role("link", name=_exato(nome)).click(timeout=8000)
        fr = self.aguardar(lambda: next((f for f in self.frames() if _oficial(f.url)
            and urlsplit(f.url).path == CATALOGO and f.locator("#searchButton:visible").count() == 1), None), "catálogo do Projudi")
        with fr.expect_navigation(wait_until="domcontentloaded", timeout=15000):
            fr.locator("#searchButton").click(timeout=8000)
        fr.locator("ul.tree li").first.wait_for(state="attached", timeout=12000)
        for _ in range(100):
            nos = fr.locator("ul.tree span.collapsedNode:visible")
            if not nos.count():
                break
            antes = fr.locator("ul.tree li").count()
            nos.first.click(timeout=6000)
            fr.wait_for_function("n => document.querySelectorAll('ul.tree li').length > n", arg=antes, timeout=12000)
        else:
            raise ErroPortal("Não foi possível expandir todo o catálogo de movimentos do Projudi.")
        itens = fr.locator("ul.tree input[name=idTipoDocumentoSelecionado]:visible").evaluate_all(r"""els => els.map(e => {
            const linha = e.closest('li'), nomes = [];
            for(let p = linha; p; p = p.parentElement?.closest('li')) {
                const titulo = p.querySelector(':scope > a')?.innerText.trim();
                if(titulo) nomes.unshift(titulo.replace(/\s+/g, ' '));
            }
            return [e.value, nomes.join(' - ')];
        })""")
        if not itens or any(not re.fullmatch(r"[0-9]{1,24}", c) or not n or len(n) > 500 for c,n in itens):
            raise ErroPortal("O catálogo de movimentos do Projudi está incompleto.")
        contagem, catalogo = Counter(), {}
        for codigo, nome in itens:
            contagem[codigo] += 1
            chave = codigo if contagem[codigo] == 1 else f"{codigo}:{contagem[codigo]}"
            catalogo[chave] = nome
        return fr, quadro, catalogo

    def selecionar_tipo(self, tipo):
        if isinstance(tipo, dict):
            fr, quadro, itens = self.abrir_catalogo_movimentos()
            codigo = tipo["codigo"]
            chave = tipo.get("chave", codigo)
            if itens.get(chave) != tipo["nome"] or chave.split(":")[0] != codigo:
                raise ErroPortal("O movimento escolhido não está mais disponível com o mesmo nome. Confira a lista no Viajud.")
            ordem = int(chave.partition(":")[2] or "1") - 1
            radio = fr.locator(f'input[name=idTipoDocumentoSelecionado][value="{codigo}"]:visible').nth(ordem)
            radio.check(timeout=8000)
            fr.locator("#selectButton").click(timeout=8000)
            self.aguardar(lambda: quadro.locator("#idTipoDocumento").input_value(timeout=3000) == codigo,
                          "código oficial do movimento selecionado")
            return
        campo = self.aguardar(lambda: self.campo_tipo(tipo), "Tipo de documento")
        if campo.evaluate("e => e.tagName") == "SELECT":
            opcao = campo.locator("option").filter(has_text=_exato(tipo))
            campo.select_option(element=opcao.element_handle())
            return
        def sugestao():
            for fr in self.frames():
                for el in fr.get_by_text(_exato(tipo)).all():
                    if el.is_visible():
                        return el
        if not campo.evaluate("e => e.matches('input:not([readonly]), textarea:not([readonly]), [contenteditable=true]')"):
            campo.click()
            def busca_ou_item():
                item = sugestao()
                if item:
                    return "item", item
                for fr in self.frames():
                    busca = fr.locator('.select2-search__field:visible, .select2-input:visible, .chosen-search input:visible, [role=searchbox]:visible')
                    if busca.count() == 1:
                        return "busca", busca
            acao, campo = self.aguardar(busca_ou_item, tipo)
            if acao == "item":
                campo.click()
                return
        # Há campos legados que consultam a lista no keyup da última letra.
        campo.fill(tipo[:-1])
        campo.press_sequentially(tipo[-1])
        # Campos de autocompletar exigem a escolha do item para preencher o código interno.
        if campo.evaluate("""e => e.matches('[role=combobox],[aria-autocomplete],[aria-controls],[onkeyup],'
                            + '[class*=autocomplete i], [class*=suggest i]')"""):
            self.aguardar(sugestao, tipo).click()
        else:
            try:
                el = self.aguardar(sugestao, tipo, limite=3)
            except ErroPortal:
                campo.press("Tab")
            else:
                el.click()

    def campo_urgencia(self):
        """Caixa «Pedido de urgência?» dos dados da movimentação (pelo nome ou pelo rótulo ao lado)."""
        achados = []
        for fr in self.frames():
            indices = fr.evaluate(r"""() => {
                const rotulo = /pedido\s+de\s+urg[eê]ncia/i;
                const caixas = [...document.querySelectorAll('input[type=checkbox]')];
                return caixas.map((e, i) => [e, i]).filter(([e]) => {
                    if (e.disabled || !e.getClientRects().length || getComputedStyle(e).visibility === 'hidden') return false;
                    if (/urg[eê]n/i.test(`${e.id} ${e.name}`)) return true;
                    if ([...(e.labels || [])].some(l => rotulo.test(l.textContent))) return true;
                    // Menor bloco que contém a caixa e o texto, sem outra caixa de marcação.
                    for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) {
                        if (p.querySelectorAll('input[type=checkbox]').length > 1) return false;
                        if (rotulo.test(p.textContent)) return true;
                    }
                    return false;
                }).map(([, i]) => i);
            }""")
            achados.extend(fr.locator("input[type=checkbox]").nth(i) for i in indices)
        if len(achados) > 1:
            raise ErroPortal("O Projudi exibiu mais de um campo «Pedido de urgência». Confira o processo.")
        return next(iter(achados), None)

    def marcar_urgencia(self, urgente):
        # Sem urgência, o padrão do Projudi (desmarcado) basta; com urgência, o campo é obrigatório.
        if urgente:
            campo = self.aguardar(self.campo_urgencia, "Pedido de urgência", limite=10)
        else:
            campo = self.campo_urgencia()
            if not campo:
                return
        if campo.is_checked() != urgente:
            campo.set_checked(urgente, timeout=10000)
        self.aguardar(lambda: (self.campo_urgencia() or campo).is_checked() == urgente,
                      "marcação do pedido de urgência", limite=5)

    def entrada_arquivo(self):
        campos = []
        for fr in self.frames():
            for el in fr.locator('input[type=file]:enabled').all():
                if el.evaluate("""e => {
                    for (let p = e.parentElement; p; p = p.parentElement) {
                        if (p.hidden || getComputedStyle(p).display === 'none') return false;
                    }
                    return true;
                }"""):
                    campos.append(el)
        if len(campos) == 1:
            return campos[0]
        assinados = [c for c in campos if re.search(r"p7s|pkcs7", c.get_attribute("accept") or "", re.I)]
        if len(assinados) == 1:
            return assinados[0]

    def documentos_incluidos(self, documentos):
        if self.controle("Confirmar inclusão", incluir_desabilitados=True):
            return False
        for fr in self.frames():
            if not self.controle("Concluir movimento", fr, incluir_desabilitados=True):
                continue
            anexos = _anexos_do_quadro(fr)
            if anexos is not None:
                return _mesmos_anexos(anexos, documentos)
            texto = fr.evaluate("""() => (document.body?.innerText || '') + '\\n' +
                Array.from(document.querySelectorAll('[title]')).filter(e => e.getClientRects().length)
                    .map(e => e.title).join('\\n')""")
            if all(any(nome in texto for nome in (p.name, p.with_suffix(".p7z").name, p.stem)) for p in documentos):
                return True
        return False

    def upload_assinado(self, lote, anteriores):
        for fr in self.frames():
            if urlsplit(fr.url).path == "/projudi/upload.do":
                anexos = _anexos_do_quadro(fr)
                if anexos and all(l["assinado"] for l in anexos):
                    if _mesmos_anexos(anexos, lote) or _mesmos_anexos(anexos, anteriores + lote):
                        return True

    def classificar_anexos(self, lote, descricoes):
        """No quadro de envio do Projudi (upload.do), antes de confirmar: o tipo «Outros» e a descrição digitada em cada
        anexo do computador. Sem a opção «Outros» na linha do arquivo, nada é confirmado (a página fica no diagnóstico)."""
        alvos = [[_nome_de_anexo(p.name), descricoes[p]] for p in lote]
        for fr in self.frames():
            if urlsplit(fr.url).path != "/projudi/upload.do" or not _anexos_do_quadro(fr):
                continue
            faltando = fr.evaluate(r"""alvos => {
                const simples = t => t.toLowerCase().replace(/\.p7[sz]$/, '').normalize('NFKD').replace(/[^\p{L}\p{N}]/gu, '')
                  .normalize('NFKD').replace(/[\u0300-\u036f]/g, '');
                const linhas = [...document.querySelectorAll('tr')].filter(r => [...r.querySelectorAll('a[href]')]
                  .some(a => a.origin === location.origin && a.pathname === '/projudi/upload.do'));
                const faltando = [];
                for (const [nome, descricao] of alvos) {
                  const linha = linhas.find(r => simples([...r.querySelectorAll('a[href]')]
                    .find(a => a.pathname === '/projudi/upload.do').innerText) === nome);
                  const tipo = linha && [...linha.querySelectorAll('select')].find(s => [...s.options].some(o => /^\s*outros?\s*$/i.test(o.text)));
                  if (!tipo) { faltando.push(nome); continue; }
                  tipo.value = [...tipo.options].find(o => /^\s*outros?\s*$/i.test(o.text)).value;
                  tipo.dispatchEvent(new Event('change', { bubbles: true }));
                  const campo = [...linha.querySelectorAll('input[type=text], input:not([type]), textarea')].find(e => !e.disabled && !e.readOnly);
                  if (campo) {
                    campo.value = descricao;
                    campo.dispatchEvent(new Event('input', { bubbles: true }));
                    campo.dispatchEvent(new Event('change', { bubbles: true }));
                  }
                }
                return faltando;
            }""", alvos)
            if faltando:
                break
            return
        _guardar_diagnostico(self, "anexos")
        raise ErroPortal("O Projudi não ofereceu o tipo «Outros» para os anexos. Nada foi protocolado.")

    def incluir(self, tipo, documentos, extras=()):
        descricoes = dict(extras)
        incluir_lotes = [(list(documentos), False)] + ([(list(descricoes), True)] if descricoes else [])
        incluidos = []
        if any(_anexos_do_quadro(fr) for fr in self.frames()
               if self.controle("Concluir movimento", fr, incluir_desabilitados=True)):
            raise ErroPortal("O formulário de cumprimento já contém anexos. Confira os arquivos no Projudi.")
        # Primeiro a peça e o demonstrativo; depois, num envio à parte, os anexos do computador (tipo «Outros»).
        for grupo, anexos in incluir_lotes:
            feitos = 0
            while feitos < len(grupo):
                self.selecionar_tipo(tipo)
                self.clicar("Adicionar")
                campo = self.aguardar(self.entrada_arquivo, "seleção dos documentos assinados")
                restantes = grupo[feitos:]
                lote = restantes if campo.get_attribute("multiple") is not None else restantes[:1]
                upload_projudi = campo.evaluate("e => e.ownerDocument.location.pathname") == "/projudi/upload.do"
                if anexos and not upload_projudi:
                    raise ErroPortal("O Projudi não ofereceu a classificação dos anexos. Nada foi protocolado.")
                campo.set_input_files([str(p) for p in lote])
                if upload_projudi:
                    self.aguardar(lambda: self.upload_assinado(lote, incluidos), "validação dos arquivos assinados no Projudi", limite=90)
                if anexos:
                    self.classificar_anexos(lote, descricoes)
                self.clicar("Confirmar inclusão")
                incluidos.extend(lote)
                feitos += len(lote)
                self.aguardar(lambda: self.documentos_incluidos(incluidos), "inclusão de " + ", ".join(p.name for p in lote))

    def recibo(self):
        if self.recibo_alerta:
            return self.recibo_alerta
        for fr in self.frames(todas=True):
            m = RECIBO.search(fr.evaluate("() => document.body?.innerText || ''"))
            if m:
                return m[1]


@contextmanager
def _aba_do_protocolo(nav, quantidade, classe=Tela):
    # Esta thread é a única dona do contexto. Login e leitura da Mesa já terminaram.
    def restringir(route):
        if _oficial(route.request.url):
            route.fallback()
        else:
            route.abort()
    nav.ctx.route("**/*", restringir)
    nav.page.remove_listener("dialog", nav.descartar_dialogo)
    tela = classe(nav.page, quantidade)
    try:
        yield tela
    finally:
        try:
            for pg in reversed(tela.paginas[1:]):
                if not pg.is_closed():
                    pg.close()
        except ErroNavegador:
            pass
        finally:
            nav.page.remove_listener("dialog", tela.dialogo)
            nav.page.remove_listener("popup", tela.adicionar_pagina)
            nav.page.on("dialog", nav.descartar_dialogo)
            nav.ctx.unroute("**/*", restringir)


def _abrir_formulario_leitura(tela, alvo):
    if tela.quantidade > 1:
        if caminho_autos(alvo) == AUTOS_2G:
            raise ErroPortal("Há mais de um prazo no recurso. Confira o cumprimento conjunto diretamente no Projudi.")
        tela.cumprir_em_conjunto(alvo)
    else:
        prazo = tela.aguardar(lambda: tela.controle_prazo(alvo), "Cumprir prazo")
        href = prazo.evaluate("e => e.href || ''")
        if not _oficial(href) or urlsplit(href).path != CUMPRIR:
            raise ErroPortal("O botão não corresponde ao cumprimento da intimação já lida.")
        prazo.click(timeout=10000)

def consultar_catalogo(nav, alvo):
    with _aba_do_protocolo(nav, len(alvo["intimacoes"])) as tela:
        tela.abrir_pelo_numero(alvo)
        _abrir_formulario_leitura(tela, alvo)
        _, _, itens = tela.abrir_catalogo_movimentos()
        return itens

def cumprir_prazo(nav, alvo, tipo, documentos, etapa, recebido, ja_lida=False, urgente=False, extras=()):
    caminho = caminho_autos(alvo)
    if not CNJ.fullmatch(alvo["numero"]):
        raise ErroPortal("O link do processo na Mesa do Advogado é inválido.")
    if (caminho == AUTOS_2G or isinstance(tipo, dict)) and not ja_lida:
        raise ErroPortal("O protocolo exige que a intimação já esteja em Aguardando Cumprimento.")
    with _aba_do_protocolo(nav, len(alvo["intimacoes"])) as tela:
        tela.abrir_pelo_numero(alvo)
        if not ja_lida:
            tela.abrir_intimacoes(alvo, etapa)
        etapa("Cumprindo o prazo e incluindo os arquivos assinados.")
        if isinstance(tipo, dict):
            _abrir_formulario_leitura(tela, alvo)
        elif tela.quantidade > 1:
            tela.cumprir_em_conjunto(alvo)
        else:
            prazo = tela.aguardar(lambda: tela.controle_prazo(alvo), "Cumprir prazo")
            prazo.click(timeout=10000)
        tela.incluir(tipo, documentos, extras)
        tela.marcar_urgencia(urgente)
        concluir = tela.aguardar(lambda: tela.controle("Concluir movimento"), "Concluir movimento")
        cabecalho = concluir.evaluate("e => e.ownerDocument.body.innerText")
        processo = re.search(r"(?:Processo|Autos|Recurso)\s*(?:n[.º°o]*\s*)?[:\s]*(" + CNJ.pattern + ")", cabecalho, re.I)
        if (processo and processo[1] != alvo["numero"]) or (isinstance(tipo, dict) and not processo):
            raise ErroPortal("O movimento exibido pelo Projudi pertence a outro número de processo.")
        tipo_correto = concluir.evaluate("""(e, esperado) => {
            const d = e.ownerDocument, codigo = d.getElementById('idTipoDocumento');
            if (typeof esperado === 'object') return !codigo || codigo.value.trim() === esperado.codigo;
            return !codigo || (Boolean(codigo.value.trim()) &&
                d.getElementById('descricaoTipoDocumento')?.value.trim() === esperado);
        }""", tipo)
        if not tipo_correto:
            raise ErroPortal("O tipo de documento selecionado não foi confirmado no formulário do Projudi.")
        if tela.recibo():
            raise ErroPortal("A tela já exibe um protocolo anterior. Confira o movimento no Projudi.")
        etapa("Aguardando o número de protocolo do Projudi.", enviando=True)
        tela.enviando = True
        concluir.click(timeout=15000)
        recebido(tela.aguardar(tela.recibo, "mensagem de sucesso com protocolo", limite=60))


def _comparar(texto):
    return " ".join(unicodedata.normalize("NFKC", texto or "").casefold().split())


# A Mesa junta ao evento a coluna "Prazo": em dias ("(10 dias úteis)") ou, na audiência, a data ("(8 de Abril de 2027)").
# Os autos e a intimação aberta mostram o evento sem esse acréscimo.
PRAZO_MESA = re.compile(r"\s*\((?:\d+\s+dias?\b[^)]*|\d{1,2}\s+de\s+[^\W\d_]+\s+de\s+\d{4}|\d{1,2}/\d{1,2}/\d{4})\)\s*$", re.I)


def rubrica_evento(evento):
    texto = PRAZO_MESA.sub("", evento)
    return _comparar(re.sub(r"\b(cancelada)\s+\1\b", r"\1", texto, flags=re.I))


def _linhas_do_ato(ato, linhas):
    """O quadro de pendências pode abreviar o texto do ato (ex.: audiência, alvará). Escolhe pelo título do ato e pelas
    datas da Mesa entre as intimações já lidas. Pode sobrar mais de uma linha igual (ex.: três alvarás expedidos no mesmo
    dia): a intimação aberta é conferida (processo, ato completo e postagem) antes da renúncia."""
    titulo = rubrica_evento(ato["evento"]).split("(")[0].strip()
    grupo = {k: v for k, v in linhas.items() if titulo and titulo in v[1]} or dict(linhas)
    for campo in ("data_envio", "final_prazo", "inicio_prazo", "ultimo_dia_ciencia"):
        com_data = {k: v for k, v in grupo.items() if ato.get(campo) and ato[campo] in v[1]}
        if com_data:
            grupo = com_data
    if len(grupo) > 1:
        grupo = _da_parte(ato, grupo) or grupo
    return grupo


def _da_parte(ato, linhas):
    parte = _comparar((ato.get("linhas") or [ato["parte_juizo"]])[0])
    nome = re.compile(r"(?<!\w)" + re.escape(parte) + r"(?!\w)") if parte else None
    return {k: v for k, v in linhas.items() if nome and nome.search(v[1])}


OUTRO_ATO = object()


class TelaRenuncia(Tela):
    def __init__(self, principal, quantidade):
        self.aba_confirmacao = None
        self.ao_confirmar = None
        self.confirmada = False
        super().__init__(principal, quantidade)

    def dialogo(self, dialogo):
        if (self.ao_confirmar and dialogo.page == self.aba_confirmacao and dialogo.type == "confirm"
                and _comparar(dialogo.message) == "confirma a renúncia de prazo?" and not self.confirmada):
            try:
                self.ao_confirmar("Confirmando a renúncia e aguardando o protocolo do Projudi.", enviando=True)
            except Exception as e:
                self.erro_dialogo = str(e) if isinstance(e, ValueError) else "Não foi possível registrar a confirmação da renúncia."
                dialogo.dismiss()
                return
            self.enviando = self.confirmada = True
            dialogo.accept()
        else:
            super().dialogo(dialogo)

    def ver_ato(self, ato, pendentes):
        links = self.quadro_processo.locator("#quadroPendencias").get_by_role("link", name=_exato("Ver Intimação"))
        candidatos = {}
        sem_ciencia = {}
        lidas = {}
        for link in links.all():
            if not link.is_visible() or not link.is_enabled():
                continue
            href, texto = link.evaluate("e => [e.href, e.closest('tr')?.innerText || '']")
            if not _oficial(href) or urlsplit(href).path != "/projudi/processo/intimacao.do":
                continue
            linha = _comparar(texto)
            if linha == "ver intimação":
                sem_ciencia[href] = link
                continue
            lidas[href] = (link, linha)
            if rubrica_evento(ato["evento"]) in linha and ato["data_envio"] in linha:
                candidatos[href] = (link, linha)
        if len(candidatos) > 1:
            candidatos = _da_parte(ato, candidatos) or candidatos
        # Antes da ciência o Projudi omite os dados na linha. A Mesa identificou todos os
        # atos pendentes. Com mais de um, voltamos aos autos após a leitura para escolher pelo ato.
        if pendentes and sem_ciencia:
            if len(sem_ciencia) != pendentes:
                raise ErroPortal("A quantidade de intimações sem ciência no processo diverge da Mesa.")
            return [next(iter(sem_ciencia.values()))], pendentes > 1
        grupo = candidatos or _linhas_do_ato(ato, lidas)
        if grupo:
            return [link for link, _ in grupo.values()], False
        self.guardar_quadro()
        raise ErroPortal("O quadro de pendências não identificou um único link Ver Intimação para o ato e a postagem.")

    def guardar_quadro(self):
        """Guarda o quadro de pendências no diagnóstico do servidor, para conferir o formato real do Projudi."""
        try:
            self._guardar("quadro", self.quadro_processo.evaluate(
                "() => (document.querySelector('#quadroPendencias') || document.body)?.outerHTML || ''"))
        except Exception:  # noqa: BLE001 — o diagnóstico nunca muda o resultado da renúncia
            pass

    def guardar_intimacao(self):
        """Guarda a intimação aberta que não correspondeu ao ato (o HTML real dela nunca foi visto)."""
        try:
            for fr in self.quadros_do_processo():
                if urlsplit(fr.url).path == "/projudi/processo/intimacao.do":
                    self._guardar("intimacao", fr.evaluate("() => document.body?.outerHTML || ''"))
                    return
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _guardar(sufixo, html):
        from . import horario
        from .config import DIAGNOSTICO
        DIAGNOSTICO.mkdir(parents=True, exist_ok=True)
        (DIAGNOSTICO / f"projudi_{horario.agora():%Y%m%d_%H%M%S}_{sufixo}.html").write_text(html[:500000], encoding="utf-8")
        for antigo in sorted(DIAGNOSTICO.glob(f"projudi_*_{sufixo}.html"))[:-10]:
            antigo.unlink(missing_ok=True)

    def botao_renuncia(self, numero, ato, estrito=True):
        """Botão Renunciar Prazo da intimação aberta, depois de conferir processo, ato e postagem. Com `estrito` falso
        (várias linhas iguais no quadro), uma intimação de outro ato do mesmo processo devolve OUTRO_ATO."""
        for fr in self.quadros_do_processo():
            if urlsplit(fr.url).path != "/projudi/processo/intimacao.do":
                continue
            botao = fr.locator('input#renunciarButton').and_(fr.get_by_role("button", name=_exato("Renunciar Prazo")))
            if botao.count() != 1 or not botao.is_visible() or not botao.is_enabled():
                continue
            campos = fr.evaluate("""() => Object.fromEntries([...document.querySelectorAll('tr')]
                .filter(r => r.cells.length > 1 && !r.cells[0].querySelector('table'))
                .map(r => [r.cells[0].innerText.trim(), r.cells[1].innerText.trim()]))""")
            evento = _comparar(campos.get("Documento Relativo:"))
            expedicao = campos.get("Movimento Expedição:", "")
            if CNJ.findall(campos.get("Processo:", "")) != [numero]:
                raise ErroPortal("O processo na intimação aberta diverge da seleção.")
            if (rubrica_evento(ato["evento"]) not in evento or
                    ato["data_envio"] not in " ".join((evento, expedicao, campos.get("Data da Postagem:", "")))):
                self.guardar_intimacao()
                if not estrito:
                    return OUTRO_ATO
                raise ErroPortal("O processo, o ato ou a data na intimação aberta diverge da seleção.")
            return botao

    def apos_abrir(self, numero, ato, estrito=True):
        botao = self.botao_renuncia(numero, ato, estrito)
        if botao is OUTRO_ATO:
            return "outro", None
        if botao is not None:
            return "renunciar", botao
        if self.abrindo and self.quantidade > 1:
            leitura = self.etapa_leitura_conjunta(numero)
            if leitura and leitura[0] == "confirmar":
                return leitura

    def recibo(self):
        if self.recibo_alerta:
            return self.recibo_alerta
        numeros = set()
        for fr in self.quadros_do_processo():
            numeros.update(RECIBO.findall(fr.evaluate("() => document.body?.innerText || ''")))
        if len(numeros) > 1:
            raise ErroPortal("A tela exibiu mais de um número de protocolo. Confira a renúncia no Projudi.")
        return next(iter(numeros), None)


def _abrir_o_ato(tela, numero, ato, links, url_processo):
    """Abre a intimação do ato. Com várias linhas iguais no quadro (já lidas, sem efeito ao abrir), abre uma de cada vez
    e fica com a que mostra o ato completo; as demais são fechadas sem nenhuma ação."""
    estrito = len(links) == 1
    for n in range(len(links)):
        if n:
            tela.voltar_ao_processo(url_processo, numero)
            atuais, _ = tela.ver_ato(ato, 0)
            if len(atuais) != len(links):
                raise ErroPortal("O quadro de pendências mudou durante a busca da intimação. Nada foi renunciado.")
            links = atuais
        links[n].click(timeout=10000)
        acao, botao = tela.aguardar(lambda: tela.apos_abrir(numero, ato, estrito), "intimação com a opção Renunciar Prazo")
        if acao != "outro":
            return acao, botao
    raise ErroPortal("Nenhuma das intimações do quadro de pendências corresponde ao ato selecionado. Nada foi renunciado.")


def renunciar_prazo(nav, alvo, ato, pendentes, etapa):
    caminho = caminho_autos(alvo)
    if not CNJ.fullmatch(alvo["numero"]):
        raise ErroPortal("O link do número do processo é inválido.")
    if caminho == AUTOS_2G and pendentes:
        raise ErroPortal("Renúncia de recurso exige ciência registrada previamente no Projudi.")
    with _aba_do_protocolo(nav, max(1, pendentes), TelaRenuncia) as tela:
        tela.abrir_pelo_numero(alvo)
        url_processo = tela.quadro_processo.url
        links, localizar_apos_ciencia = tela.ver_ato(ato, pendentes)
        if caminho == AUTOS_2G and (len(links) != 1 or localizar_apos_ciencia):
            raise ErroPortal("Não foi possível identificar um único prazo já lido no recurso. Nada foi aberto.")
        etapa("Abrindo a intimação selecionada para renúncia.", ciencia=bool(pendentes))
        tela.abrindo = bool(pendentes)
        if localizar_apos_ciencia:
            links[0].click(timeout=10000)
            def leitura():
                return tela.etapa_leitura_conjunta(alvo["numero"])
            passo, continuar = tela.aguardar(leitura, "ciência das intimações autorizadas")
            if passo == "confirmar":
                continuar.click(timeout=10000)
                tela.aguardar(lambda: (leitura() or (None,))[0] == "lida", "ciência conjunta registrada")
            tela.abrindo = False
            tela.voltar_ao_processo(url_processo, alvo["numero"])
            links, _ = tela.ver_ato(ato, 0)
        acao, botao = _abrir_o_ato(tela, alvo["numero"], ato, links, url_processo)
        if acao == "confirmar":
            botao.click(timeout=10000)
            botao = tela.aguardar(lambda: tela.botao_renuncia(alvo["numero"], ato), "intimação após a ciência conjunta")
        tela.abrindo = False
        if tela.recibo():
            raise ErroPortal("A tela já contém um protocolo anterior. Confira esta intimação no Projudi.")
        # Somente o formulário do Projudi confirmado pelo usuário pode sair desta tela.
        def envio(route):
            req = route.request
            if (req.is_navigation_request() or req.method != "GET" or req.resource_type in ("xhr", "fetch")) and not tela.confirmada:
                route.abort()
            else:
                route.fallback()
        nav.ctx.route("**/*", envio)
        try:
            tela.aba_confirmacao = botao.page
            tela.ao_confirmar = etapa
            botao.click(timeout=15000)
            if not tela.confirmada:
                raise ErroPortal(tela.erro_dialogo or "O Projudi não solicitou a confirmação da renúncia.")
            return tela.aguardar(tela.recibo, "mensagem de sucesso com o protocolo da renúncia", limite=60)
        finally:
            nav.ctx.unroute("**/*", envio)
