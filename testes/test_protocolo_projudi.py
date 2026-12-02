"""Fluxo completo com o JAR oficial, certificado efêmero e todas as páginas do tribunal simuladas.

PLAYWRIGHT_BROWSERS_PATH=/opt/viajud/ms-playwright ../venv/bin/python testes/test_protocolo_projudi.py
"""
import base64
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from fastapi.testclient import TestClient
from pypdf import PdfWriter

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
DADOS = TemporaryDirectory()
os.environ["VIAJUD_DADOS"] = DADOS.name
from app import db, gerador, main, pipeline, protocolo, sistemas  # noqa: E402
from app.config import SAIDA  # noqa: E402

AUTOS = "0001234-56.2024.8.16.0021"
RECIBO = "086400512720261120085729"
H = {"X-VIAJUD": "1"}


def certificado_teste():
    senha = " senha de teste! "
    chave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nome = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Advocacia Teste")])
    agora = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(nome).issuer_name(nome).public_key(chave.public_key())
            .serial_number(1).not_valid_before(agora - timedelta(days=1)).not_valid_after(agora + timedelta(days=1))
            .sign(chave, hashes.SHA256()))
    pfx = pkcs12.serialize_key_and_certificates(b"teste", chave, cert, [], serialization.BestAvailableEncryption(senha.encode()))
    return {"nome": "teste.PFX", "arquivo": base64.b64encode(pfx).decode(), "senha": senha}, cert


# Leitura mínima de CMS (BER/DER) para conferir o .p7s sem depender do openssl instalado na máquina.
def _ber(b, i):
    """(tag, início do valor, fim do valor, fim do elemento) do elemento que começa em i."""
    tag, n = b[i], b[i + 1]
    i += 2
    if n == 0x80:                                   # comprimento indefinido: filhos até 00 00
        j = i
        while b[j:j + 2] != b"\0\0":
            j = _ber(b, j)[3]
        return tag, i, j, j + 2
    if n & 0x80:
        k = n & 0x7F
        n, i = int.from_bytes(b[i:i + k], "big"), i + k
    return tag, i, i + n, i + n


def _filhos(b, ini, fim):
    out = []
    while ini < fim:
        e = _ber(b, ini)
        out.append((*e, ini))
        ini = e[3]
    return out


def _oid(b, ini, fim):
    v = b[ini:fim]
    partes, n = [], 0
    for x in v:
        n = (n << 7) | (x & 0x7F)
        if not x & 0x80:
            partes.append(n)
            n = 0
    return ".".join(map(str, [min(partes[0] // 40, 2), partes[0] - 40 * min(partes[0] // 40, 2)] + partes[1:]))


def _octetos(b, e):
    tag, ini, fim = e[:3]
    return b[ini:fim] if tag == 0x04 else b"".join(_octetos(b, f) for f in _filhos(b, ini, fim))


HASHES_CMS = {"1.3.14.3.2.26": hashes.SHA1, "2.16.840.1.101.3.4.2.1": hashes.SHA256,
              "2.16.840.1.101.3.4.2.2": hashes.SHA384, "2.16.840.1.101.3.4.2.3": hashes.SHA512}


def conteudo_assinado(p7s, cert):
    """Conteúdo encapsulado do .p7s, depois de conferir a assinatura com o certificado esperado."""
    from cryptography.hazmat.primitives.asymmetric import padding
    ci = _filhos(p7s, *_ber(p7s, 0)[1:3])
    assert _oid(p7s, *ci[0][1:3]) == "1.2.840.113549.1.7.2", "não é SignedData"
    sd = _filhos(p7s, *_ber(p7s, ci[1][1])[1:3])
    encap = _filhos(p7s, *sd[2][1:3])
    conteudo = _octetos(p7s, _filhos(p7s, *encap[1][1:3])[0])
    certs = [x509.load_der_x509_certificate(p7s[f[4]:f[3]]) for f in _filhos(p7s, *sd[3][1:3])] if sd[3][0] == 0xA0 else []
    assert cert in certs, "o .p7s não traz o certificado configurado"
    si = _filhos(p7s, *_filhos(p7s, *sd[-1][1:3])[0][1:3])
    algoritmo = HASHES_CMS[_oid(p7s, *_filhos(p7s, *si[2][1:3])[0][1:3])]
    assinado, assinatura = conteudo, _octetos(p7s, si[-1] if si[-1][0] == 0x04 else si[-2])
    if si[3][0] == 0xA0:                           # atributos assinados: o resumo do conteúdo vai neles
        resumos = [_octetos(p7s, _filhos(p7s, *a[1][1:3])[0]) for a in
                   (_filhos(p7s, *x[1:3]) for x in _filhos(p7s, *si[3][1:3]))
                   if _oid(p7s, *a[0][1:3]) == "1.2.840.113549.1.9.4"]
        h = hashes.Hash(algoritmo())
        h.update(conteudo)
        assert resumos == [h.finalize()], "o resumo assinado não confere com o conteúdo"
        assinado = b"\x31" + p7s[si[3][4] + 1:si[3][3]]
    cert.public_key().verify(assinatura, assinado, padding.PKCS1v15(), algoritmo())
    return conteudo


class Tribunal:
    def __init__(self, numero=AUTOS):
        self.eventos = ["Despacho 1", "Despacho 2"]
        self.lida = False
        self.lidas_parciais = set()
        self.conclusoes = 0
        self.aberturas = 0
        self.sem_recibo = False
        self.multiplos = True
        self.falhar_inclusao = False
        self.confirmacao_html = False
        self.recibo = RECIBO
        self.arquivos = {}
        self.tipos = []
        self.numero = self.numero_exibido = numero
        self.pendencias = [("ato", "")]
        self.prazos_abertos = []
        self.quadro_anexos = True
        self.exibir_atribuicao = True
        self.omitir_segunda = False
        self.selecoes = []
        self.campo_urgencia = True
        self.urgencias = []
        self.classificacoes = []        # [nome, tipo do arquivo, descrição] de cada arquivo confirmado no upload.do
        self.sem_outros = False

    def parte(self, n):
        return f"Parte {n}"

    def na_mesa(self, n):
        return True

    def iniciar(self, nav, *outros):
        nav._abrir()
        casos = {c.numero: c for c in (self, *outros)}
        atual = self
        def responder(route):
            nonlocal atual
            url = urlsplit(route.request.url)
            if url.path == "/projudi/processo.do":
                atual = casos[parse_qs(url.query)["id"][0]]
            atual.responder(route, casos.values())
        nav.ctx.route("**/*", responder)  # inclusive URLs imprevistas: nunca sair para a rede

    def controles_prazo(self):
        linhas = "".join(f'<tr><td><a href="/projudi/processo/cumprirIntimacao.do?_tj={destino}">'
                         f'Cumprir Prazo</a></td><td>{texto}</td></tr>' for destino, texto in self.pendencias)
        return ('<input type="button" id="cumprirButton" value="Cumprir Prazo" '
                'onclick="location.href=\'/projudi/processo/intimacaoAdvogado.do\'">'
                f'<fieldset id="quadroPendencias"><legend>Pendências</legend><table>{linhas}</table></fieldset>')

    def formulario_conjunto(self):
        linhas = []
        for codigo, parte, numero in [("extra", "Parte alheia", self.numero), ("1", "Parte 1", self.numero),
                                      ("outro", "Parte 1", "9999999-99.2024.8.16.9999"), ("2", "Parte 2", self.numero)]:
            if codigo == "2" and self.omitir_segunda:
                continue
            marcado = "checked" if codigo == "extra" else ""
            linhas.append(f'<tr><td><input type="checkbox" name="codIntimacao" value="{codigo}" {marcado}></td>'
                          f'<td>{numero}</td><td>{parte} ( Exequente )</td><td>01/11/2026</td></tr>')
        return ("""<form name="intimacaoAdvogadoForm"><table><tr><th><input type="checkbox" name="checker"></th>
                <th>Número do Processo/Recurso</th><th>Parte Intimada</th><th>Dt. Postagem</th></tr>"""
                + "".join(linhas) + """</table><button type="button" onclick="cumprir()">Cumprir prazo</button></form>
                <script>function cumprir(){const ids=[...document.querySelectorAll('[name=codIntimacao]:checked')].map(e=>e.value);
                location.href='cumprirIntimacao.do?_tj=conjunto&ids='+ids.join(',')}</script>""")

    def responder(self, route, casos):
        req = route.request
        u = urlsplit(req.url)
        qs = parse_qs(u.query)
        corpo = ""
        if u.path == "/projudi/":
            corpo = """<frameset rows="40,*"><frame src="/projudi/cabecalho.jsp"><frame src="/projudi/usuario/mesaAdvogado.do"></frameset>"""
        elif u.path.endswith("/cabecalho.jsp"):
            corpo = '<div>Atribuição: Advogado (PR00000) Data: hoje</div>' if self.exibir_atribuicao else ""
            corpo += '<a href="/projudi/processo/cumprirIntimacao.do?_tj=cabecalho">Cumprir prazo</a>'
        elif u.path.endswith("/mesaAdvogado.do"):
            linhas = []
            if req.method == "POST":
                dados = parse_qs(req.post_data or "")
                for caso in casos:
                    if dados["destinoIntimacao"] == ["1"]:
                        linhas.extend(f'<tr><td><a href="/projudi/processo.do?id={caso.numero}">{caso.numero}</a><br>{caso.parte(n)}</td>'
                                      f"<td>{e}</td><td>01/11/2026 11/11/2026</td><td></td></tr>"
                                      for n, e in enumerate(caso.eventos, 1)
                                      if caso.na_mesa(n) and dados["lidas"] == [str(caso.lida or n in caso.lidas_parciais).lower()])
            corpo = ('<form name="mesaAdvogadoForm" action="/projudi/usuario/mesaAdvogado.do"><input name="lidas">'
                     f'</form><p>{len(linhas)} registro(s) encontrado(s)</p><table>{"".join(linhas)}</table>')
        elif u.path == "/projudi/processo.do":
            corpo = f"<h2>Processo {self.numero_exibido}</h2>"
            if self.lida:
                corpo += self.controles_prazo()
            elif self.lidas_parciais:
                linhas = []
                for n in range(1, len(self.eventos) + 1):
                    cumprir = '<a href="cumprirIntimacao.do">Cumprir prazo</a>' if n in self.lidas_parciais else ''
                    linhas.append(f'<tr><td><a href="ciencia.do?n={n}">Ver Intimação</a>{cumprir}</td></tr>')
                corpo += '<fieldset id="quadroPendencias"><table>' + ''.join(linhas) + '</table></fieldset>'
            elif self.confirmacao_html:
                corpo += '<a href="confirmacao.do">Ver Intimação</a>' * len(self.eventos)
            else:
                condicao = "confirm('Há duas intimações. Deseja abrir os dois prazos?')" if len(self.eventos) == 2 else "true"
                corpo += f"""<button onclick="if ({condicao}) location.href='ciencia.do'">Ver Intimação</button>"""
        elif u.path.endswith("/confirmacao.do"):
            corpo = ('<h2>Atenção!</h2><p>Existem mais intimações não lidas para este processo. Ao visualizar esta '
                     'intimação todas terão seu prazo iniciado. Confirma?</p><a href="ciencia.do">Continuar</a>')
        elif u.path.endswith("/ciencia.do"):
            if self.lidas_parciais:
                assert int(qs["n"][0]) not in self.lidas_parciais
            self.lida = True
            self.aberturas += 1
            corpo = f'<h2>Processo {self.numero}</h2><button>Voltar</button>' + self.controles_prazo()
        elif u.path == "/projudi/processo/intimacaoAdvogado.do":
            assert self.lida and len(self.eventos) > 1
            corpo = self.formulario_conjunto()
        elif u.path.endswith(("/cumprirIntimacao.do", "/geral.do")):
            self.prazos_abertos.append(qs.get("_tj", ["geral"])[0])
            if "ids" in qs:
                self.selecoes.append(qs["ids"][0].split(","))
            opcoes = "".join(f"<option>{t}</option>" for t in protocolo.TIPOS.values())
            campo = f'<select id="tipo">{opcoes}</select>'
            if self.confirmacao_html:
                campo = """<input id="tipo" role="combobox" onkeyup="op.hidden=false;op.textContent=this.value">
                <button id="op" type="button" role="option" hidden onclick="tipo.value=this.textContent;this.hidden=true"></button>"""
            modal = "/projudi/upload.do" if self.quadro_anexos and not self.falhar_inclusao else "arquivos.do"
            # Como no Projudi: a caixa não tem nome que a identifique, só o texto da mesma linha.
            urgencia = ('<table><tr><td>Pedido de urgência?</td><td><input type="checkbox" name="flag">'
                        ' <i>(envolve pedido de tutela, liminar, arrestos, etc.)</i></td></tr></table>'
                        if self.campo_urgencia else "")
            corpo = f"""<label for="tipo">Tipo de documento</label>{campo}{urgencia}
            <button onclick="document.querySelector('iframe').src='{modal}';document.querySelector('iframe').hidden=false">Adicionar</button>
            <iframe hidden></iframe>
            <table id="incluidos"><tr><th></th><th>Nome</th><th>Descrição</th><th>Tamanho (Kb)</th></tr></table>
            <button onclick="location.href='final.do?urgente='+(document.querySelector('[name=flag]')?.checked?1:0)">Concluir movimento</button>
            <script>function linha(tabela,nome) {{
              const r=tabela.insertRow();
              r.insertCell().innerHTML='<input type=radio name=ordem>';
              const a=document.createElement('a');a.href='/projudi/upload.do?arquivo=1';a.textContent=nome;
              r.insertCell().append(a);r.insertCell().textContent='Petição';r.insertCell().textContent='110';
              return r;
            }}
            function incluiu(nomes) {{
              for(const n of nomes) linha(incluidos,n);
              document.querySelector('iframe').removeAttribute('src');document.querySelector('iframe').hidden=true;
            }}</script>"""
        elif u.path == "/projudi/upload.do" and req.method == "GET":
            multiplo = "multiple" if self.multiplos else ""
            corpo = rf"""<input type="file" {multiplo} onchange="carregar(this.files)">
            <table id="arquivos"><tr><th></th><th>Nome</th><th>Tipo do Arquivo</th><th>Tamanho (KB)</th><th>Assinado</th></tr></table>
            <button onclick="classificar().then(()=>parent.incluiu(validados))">Confirmar inclusão</button><script>
            Array.from = itens => [...itens];  // comportamento da biblioteca legada do portal
            const validados=[];
            const OPCOES={json.dumps(["Petição"] if self.sem_outros else ["Petição", "Documento", "Outros"])};
            async function classificar() {{
              const linhas=[...arquivos.rows].slice(1).map(r=>[r.cells[1].innerText.trim(),r.querySelector('select').value,
                r.querySelector('input[type=text]').value]);
              await fetch('classificar.do',{{method:'POST',body:JSON.stringify(linhas)}});
            }}
            async function carregar(files) {{
              for (const f of files) {{
                await fetch('upload.do?nome='+encodeURIComponent(f.name)+'&tipo='+encodeURIComponent(parent.tipo.value),{{method:'POST',body:f}});
                const nome=f.name.normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/\.p7s$/i,'');
                const r=parent.linha(arquivos,nome);
                // Como no Projudi: o tipo de cada arquivo (Petição por padrão) e a descrição na mesma linha.
                r.cells[2].innerHTML='<select>'+OPCOES.map(o=>'<option>'+o+'</option>').join('')+'</select> <input type="text" maxlength="100">';
                const assinatura=r.insertCell();
                assinatura.textContent='Não';
                setTimeout(()=>{{assinatura.textContent='Sim';validados.push(nome)}},600);
              }}
            }}</script>"""
        elif u.path.endswith("/arquivos.do"):
            if self.falhar_inclusao:
                return route.fulfill(content_type="text/html; charset=utf-8", body="""<input type="file">
                  <button onclick="alert('Inclusão recusada')">Confirmar inclusão</button>""")
            multiplo = "multiple" if self.multiplos else ""
            corpo = f"""<input type="file" {multiplo}><button onclick="incluir()">Confirmar inclusão</button>
            <script>async function incluir() {{
              const nomes = [];
              for (const f of document.querySelector('input').files) {{
                await fetch('upload.do?nome='+encodeURIComponent(f.name)+'&tipo='+encodeURIComponent(parent.tipo.value),
                  {{method:'POST',body:f}});nomes.push(f.name)
              }} parent.incluiu(nomes);
            }}</script>"""
        elif u.path.endswith("/classificar.do"):
            self.classificacoes.extend(json.loads(req.post_data))
        elif u.path.endswith("/upload.do"):
            self.arquivos[qs["nome"][0]] = req.post_data_buffer
            self.tipos.append(qs["tipo"][0])
        elif u.path.endswith("/final.do"):
            self.conclusoes += 1
            self.urgencias.append(qs["urgente"][0])
            corpo = "<script>alert('Conexão interrompida')</script>" if self.sem_recibo else (
                f"<h3>Operação realizada com sucesso. Protocolo: {self.recibo}</h3>")
        if u.hostname != "projudi.tjpr.jus.br":
            return route.abort()
        route.fulfill(content_type="text/html; charset=utf-8", body=corpo)


def gerar(pid, com_calculo=True):
    arquivos = []
    numero = pipeline.carregar(pid)["numero"]
    for tipo in (["peca", "calculo"] if com_calculo else ["peca"]):
        rotulo = "Petição" if tipo == "peca" else "Cálculo"
        base = SAIDA / f"{rotulo} {numero}"
        w = PdfWriter()
        w.add_blank_page(width=200, height=200 if tipo == "peca" else 400)
        w.write(str(base) + ".pdf")
        arquivos += gerador.arquivos_gerados(base, tipo)
    db.executar("UPDATE processos SET versao=versao+1, status='concluido', assinatura_gerada=assinatura, arquivos=?, resultado=? WHERE id=?",
                (db.json_texto(arquivos), db.json_texto({"peca": "Requer a expedição de alvará de levantamento."}), pid))


def aguardar(c, url):
    limite = time.monotonic() + 90
    while time.monotonic() < limite:
        d = c.get(url).json()
        if d["status"] != "protocolando":
            return d
        time.sleep(.15)
    raise AssertionError("O protocolo não terminou: " + d["mensagem"])


def main_teste():
    db.iniciar()
    admin, equipe = TestClient(main.app), TestClient(main.app)
    admin.post("/api/setup", json={"nome": "Adm", "login": "adm", "senha": "testes"}, headers=H).raise_for_status()
    admin.post("/api/usuarios", json={"nome": "Equipe", "login": "eq", "senha": "testes"}, headers=H).raise_for_status()
    equipe.post("/api/login", json={"login": "eq", "senha": "testes"}, headers=H).raise_for_status()
    cfg = "/api/config/certificado"
    dados, cert = certificado_teste()
    assert equipe.put(cfg, json=dados, headers=H).status_code == 403
    assert admin.put(cfg, json=dados).status_code == 403
    admin.put(cfg, json=dados, headers=H).raise_for_status()
    for alteracao in ({"senha": "errada"}, {"arquivo": "!!!"}, {"nome": "falso.pem"}):
        assert admin.put(cfg, headers=H, json={**dados, **alteracao}).status_code == 400
    digital = cert.fingerprint(hashes.SHA256()).hex()
    configuracao = equipe.get("/api/config").json()
    assert configuracao["certificado"]["digital"] == digital
    for conteudo in (str(configuracao), db.um("SELECT segredo FROM certificado_projudi")["segredo"]):
        assert dados["arquivo"] not in conteudo and dados["senha"] not in conteudo

    tribunal, nav = Tribunal(), sistemas.navegador("projudi")
    nav._simular = lambda: tribunal.iniciar(nav)
    nav.executar("simular")
    def lista():
        resp = nav.executar("listar", {})
        pipeline.gravar_lista("projudi", resp["processos"], resp["avisos"], "ok")

    try:
        lista()
        pid = db.um("SELECT id FROM processos")["id"]
        url = f"/api/processos/{pid}"
        enviar = url + "/protocolar"
        gerar(pid)
        def pedido():
            d = equipe.get(url).json()
            return {"versao": d["versao"], "assinatura": d["assinatura"], "tipo": d["tipo_sugerido"], "digital": digital}
        payload = pedido()
        assert payload["tipo"] == "alvara"
        assert protocolo.sugerir_tipo({"peca": "Requer o cancelamento da audiência."}) == "cancelamento_audiencia"
        assert protocolo.sugerir_tipo({"peca": "O alvará de levantamento foi expedido. Requer a intimação."}) == "manifestacao"
        assert equipe.post(enviar, json={**payload, "versao": 7}, headers=H).status_code == 409
        assert equipe.post(enviar, json={**payload, "tipo": "outro"}, headers=H).status_code == 409
        assert equipe.post(enviar, json={**payload, "urgente": "sim"}, headers=H).status_code == 409
        # Envio em lote com a intimação ainda sem ciência: sem abrir o Projudi, usa os tipos fixos e registra a ciência no envio.
        lote = "/api/fila/projudi/protocolos"
        assert equipe.post(lote + "/previa", json={"ids": [pid]}, headers=H).json()["itens"][0].get("motivo") is None
        cat = equipe.post(lote + "/catalogo", json={"id": pid}, headers=H)
        cat.raise_for_status()
        cat = cat.json()
        assert cat["sem_ciencia"] and cat["tipos"] == protocolo.TIPOS and cat["sugestao"] == "alvara" and not cat["token"], cat
        assert tribunal.aberturas == 0
        item = {"id": pid, "versao": payload["versao"], "assinatura": payload["assinatura"], "catalogo_token": ""}
        r = equipe.post(lote, json={"itens": [{**item, "tipo": "outro"}], "digital": digital}, headers=H).json()
        assert not r["enfileirados"] and r["recusados"], r
        r = equipe.post(lote, json={"itens": [{**item, "tipo": "alvara"}], "digital": digital}, headers=H).json()
        assert r["enfileirados"] == [pid], r
        assert equipe.post(enviar, json=payload, headers=H).status_code == 409
        d = aguardar(equipe, url)
        assert d["protocolo"] == RECIBO, d["protocolos"]
        assert tribunal.conclusoes == tribunal.aberturas == 1
        assert tribunal.prazos_abertos == ["conjunto"] and tribunal.selecoes == [["1", "2"]]
        assert tribunal.tipos == [protocolo.TIPOS["alvara"]] * 2
        assert tribunal.urgencias == ["0"] and d["protocolos"][0]["urgente"] == 0
        for a in d["arquivos"]:
            assinado = tribunal.arquivos[a["nome"] + ".p7s"]
            assert conteudo_assinado(assinado, cert) == (SAIDA / a["caminho"]).read_bytes()
        fila = lambda: [i["id"] for i in equipe.get("/api/fila?sistema=projudi").json()["itens"]]
        assert pid not in fila()                        # intimação cumprida: sai da lista na hora
        assert equipe.post(enviar, json=payload, headers=H).status_code == 409

        # Uma nova intimação dos mesmos autos tem recibo próprio e conserva o anterior.
        tribunal.lida, tribunal.eventos = False, ["Nova audiência"]
        lista()
        d = equipe.get(url).json()
        assert d["nova_intimacao"] and d["protocolo"] is None and d["protocolos"][0]["recibo"] == RECIBO
        assert pid in fila()                            # a nova intimação, ainda sem protocolo, volta à lista
        assert equipe.post(enviar, json=payload, headers=H).status_code == 409
        gerar(pid, com_calculo=False)
        tribunal.numero_exibido = "9999999-99.2024.8.16.9999"
        equipe.post(enviar, json=pedido(), headers=H).raise_for_status()
        d = aguardar(equipe, url)
        assert d["estado_protocolo"] == "falhou" and tribunal.aberturas == 1, d["protocolos"]
        tribunal.numero_exibido = AUTOS
        tribunal.sem_recibo = True
        tribunal.quadro_anexos = False
        tribunal.pendencias = [("outro", "Audiência anterior"), ("novo", "Nova audiência")]
        equipe.post(enviar, json=pedido(), headers=H).raise_for_status()
        d = aguardar(equipe, url)
        assert d["estado_protocolo"] == "incerto" and not d["protocolo"] and tribunal.conclusoes == 2, d["protocolos"]
        assert tribunal.prazos_abertos == ["conjunto", "novo"]
        assert equipe.post(enviar, json=pedido(), headers=H).status_code == 409
        db.executar("UPDATE protocolos_projudi SET estado='enviando' WHERE id=?", (d["protocolos"][0]["id"],))
        db.executar("UPDATE processos SET status='protocolando' WHERE id=?", (pid,))
        pipeline.recuperar()
        assert equipe.get(url).json()["estado_protocolo"] == "incerto"
        reconciliar = url + f"/protocolos/{d['protocolos'][0]['id']}/conferir"
        assert equipe.post(reconciliar, json={"confirmacao": "sem confirmação"}, headers=H).status_code == 400
        mensagem = "Operação realizada com sucesso. Protocolo: " + RECIBO[:-1] + "1"
        equipe.post(reconciliar, json={"confirmacao": mensagem}, headers=H).raise_for_status()
        assert equipe.get(url).json()["protocolo"] == RECIBO[:-1] + "1" and tribunal.conclusoes == 2

        # Falhou após a ciência e antes do envio. Retoma os mesmos atos em Lidas e envia
        # os dois PDFs mesmo quando o portal permite apenas um arquivo por inclusão.
        tribunal.lida, tribunal.eventos = False, ["Ato A", "Ato B"]
        tribunal.sem_recibo, tribunal.falhar_inclusao = False, True
        tribunal.confirmacao_html, tribunal.multiplos = True, False
        tribunal.quadro_anexos = True
        tribunal.pendencias = [("conjunto", "Ato A"), ("conjunto", "Ato B")]
        tribunal.recibo = RECIBO[:-1] + "2"
        lista()
        gerar(pid)
        equipe.post(enviar, json=pedido(), headers=H).raise_for_status()
        d = aguardar(equipe, url)
        assert d["estado_protocolo"] == "falhou" and tribunal.aberturas == 3 and tribunal.conclusoes == 2, d["protocolos"]
        lista()
        assert not equipe.get(url).json()["presente"]
        tribunal.falhar_inclusao = False
        tribunal.omitir_segunda = True
        equipe.post(enviar, json=pedido(), headers=H).raise_for_status()
        d = aguardar(equipe, url)
        assert d["estado_protocolo"] == "falhou" and "destinatários" in d["mensagem"]
        assert tribunal.aberturas == 3 and tribunal.conclusoes == 2 and len(tribunal.selecoes) == 2
        tribunal.omitir_segunda = False
        equipe.post(enviar, json={**pedido(), "tipo": "manifestacao", "urgente": True}, headers=H).raise_for_status()
        d = aguardar(equipe, url)
        assert d["protocolo"] == tribunal.recibo and tribunal.aberturas == tribunal.conclusoes == 3, d["protocolos"]
        assert tribunal.urgencias[-1] == "1" and d["protocolos"][0]["urgente"] == 1
        assert tribunal.prazos_abertos == ["conjunto", "novo", "conjunto", "conjunto"] and tribunal.selecoes == [["1", "2"]] * 3
        assert tribunal.tipos[-2:] == [protocolo.TIPOS["manifestacao"]] * 2

        # Dois links específicos com destinos diferentes. Só abre o que corresponde ao ato da peça.
        tribunal.lida, tribunal.eventos, tribunal.confirmacao_html = False, ["Despacho atual"], False
        tribunal.recibo = RECIBO[:-1] + "3"
        tribunal.pendencias = [("antigo", "Recebido"), ("atual", "Recebido")]
        lista()
        gerar(pid, com_calculo=False)
        uploads = len(tribunal.tipos)
        equipe.post(enviar, json=pedido(), headers=H).raise_for_status()
        d = aguardar(equipe, url)
        assert d["estado_protocolo"] == "falhou" and "prazos distintos" in d["mensagem"], d["protocolos"]
        assert len(tribunal.prazos_abertos) == 4 and len(tribunal.tipos) == uploads and tribunal.conclusoes == 3
        tribunal.pendencias[1] = ("atual", "Despacho atual")
        tribunal.campo_urgencia = False
        equipe.post(enviar, json={**pedido(), "urgente": True}, headers=H).raise_for_status()
        d = aguardar(equipe, url)
        assert d["estado_protocolo"] == "falhou" and "urgência" in d["mensagem"] and tribunal.conclusoes == 3, d["protocolos"]
        uploads = len(tribunal.tipos)
        equipe.post(enviar, json=pedido(), headers=H).raise_for_status()
        d = aguardar(equipe, url)
        assert d["protocolo"] == tribunal.recibo and tribunal.aberturas == tribunal.conclusoes == 4, d["protocolos"]
        assert tribunal.urgencias[-1] == "0"
        assert tribunal.prazos_abertos[-1] == "atual" and len(tribunal.tipos) == uploads + 1
        assert all(c[1] == "Petição" for c in tribunal.classificacoes)

        # Outros documentos do computador: assinados junto com a peça, incluídos à parte com o tipo «Outros» e a
        # descrição digitada (que também dá o nome ao arquivo no Projudi).
        tribunal.lida, tribunal.eventos = False, ["Despacho com anexos"]
        tribunal.recibo = RECIBO[:-1] + "4"
        tribunal.pendencias = [("ato", "")]
        tribunal.multiplos = True
        lista()
        gerar(pid, com_calculo=False)
        comprovante = PdfWriter()
        comprovante.add_blank_page(width=200, height=200)
        caminho = Path(DADOS.name) / "Comprovante.pdf"
        with caminho.open("wb") as f:
            comprovante.write(f)
        anexar = url + "/protocolo/anexos"
        assert equipe.post(anexar, files={"arquivo": ("nota.txt", b"texto", "text/plain")}, headers=H).status_code == 400
        assert equipe.post(anexar, files={"arquivo": ("falso.pdf", b"nao e pdf", "application/pdf")}, headers=H).status_code == 400
        token = equipe.post(anexar, files={"arquivo": ("Comprovante.pdf", caminho.read_bytes(), "application/pdf")}, headers=H).json()["token"]
        assert equipe.post(enviar, json={**pedido(), "anexos": [{"token": token, "descricao": "x"}]}, headers=H).status_code == 409
        assert admin.post(enviar, json={**pedido(), "anexos": [{"token": token, "descricao": "Comprovante de pagamento"}]},
                          headers=H).status_code == 409          # o anexo é de quem o enviou
        tribunal.sem_outros = True
        equipe.post(enviar, json={**pedido(), "anexos": [{"token": token, "descricao": "Comprovante de pagamento"}]},
                    headers=H).raise_for_status()
        d = aguardar(equipe, url)
        assert d["estado_protocolo"] == "falhou" and "Outros" in d["mensagem"] and tribunal.conclusoes == 4, d["protocolos"]
        from app.config import DIAGNOSTICO
        assert list(DIAGNOSTICO.glob("projudi_*_anexos.html"))
        tribunal.sem_outros = False
        tribunal.classificacoes.clear()
        equipe.post(enviar, json={**pedido(), "anexos": [{"token": token, "descricao": "Comprovante de pagamento"}]},
                    headers=H).raise_for_status()
        d = aguardar(equipe, url)
        assert d["protocolo"] == tribunal.recibo and tribunal.conclusoes == 5, d["protocolos"]
        assert tribunal.classificacoes[-1] == ["Comprovante de pagamento.pdf", "Outros", "Comprovante de pagamento"], tribunal.classificacoes
        assert [c[1] for c in tribunal.classificacoes[:-1]] == ["Petição"] * (len(tribunal.classificacoes) - 1)
        assert conteudo_assinado(tribunal.arquivos["Comprovante de pagamento.pdf.p7s"], cert) == caminho.read_bytes()
        assert not list((Path(DADOS.name) / "anexos-protocolo").glob(token + ".*"))     # apagado depois do protocolo
        assert equipe.delete(cfg, headers=H).status_code == 403
        admin.delete(cfg, headers=H).raise_for_status()
        assert equipe.get("/api/config").json()["certificado"] is None
        eid = db.executar("INSERT INTO processos(sistema,numero) VALUES('eproc',?)", (AUTOS,))[0]
        assert equipe.post(f"/api/processos/{eid}/protocolar", json=payload, headers=H).status_code == 409
    finally:
        nav.executar("sair")
    print("Protocolo Projudi: certificado compartilhado, assinaturas, dois prazos, recibos e falhas verificados.")


if __name__ == "__main__":
    main_teste()
