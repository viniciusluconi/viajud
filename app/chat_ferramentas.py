"""Ferramentas do chat do Viajud para o Claude Code (servidor MCP por stdio, sem dependências).

O Claude Code sobe este processo para cada resposta do chat (chat.py, --mcp-config). A conversa e o processo dela vêm
do ambiente, definido pelo servidor do Viajud. No chat de um processo, as ferramentas do processo valem para ele; no
chat geral (VIAJUD_CHAT_PROCESSO=0), a IA indica o processo (ID do Viajud ou número) e pode buscar no escritório.

As ferramentas só leem. `gerar_peca` só confirma o pedido: quem dispara a geração é o servidor do Viajud, ao ler a
chamada (chat.py). `consultar_tribunal` e `baixar_autos` pedem ao próprio servidor (o navegador do tribunal vive lá),
pela rota interna /api/chat/interno, com o token desta resposta.

Uso (pelo Claude Code): python -m app.chat_ferramentas
"""
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

_SAIDA = sys.stdout
sys.stdout = sys.stderr            # nada além do protocolo pode sair no stdout

from app import analise, aprendizado, busca, calculo, db  # noqa: E402

VERSAO_PROTOCOLO = "2025-06-18"
PROCESSO = int(os.environ.get("VIAJUD_CHAT_PROCESSO") or 0)
CONVERSA = int(os.environ.get("VIAJUD_CHAT_CONVERSA") or 0)
URL = (os.environ.get("VIAJUD_CHAT_URL") or "").rstrip("/")
TOKEN = os.environ.get("VIAJUD_CHAT_TOKEN") or ""
GERAL = not PROCESSO
LIMITE_LEITURA = 100_000
_CALCULO = {k: v for k, v in analise.SCHEMA["properties"]["calculo"]["properties"].items()
            if k not in ("necessario", "fontes")}

_PROC = {"processo": {"type": "string", "description": "ID do processo no Viajud ou número (com ou sem máscara)."
                      + ("" if GERAL else " Omita para o processo desta conversa.")}}
_REQ = ["processo"] if GERAL else []


def _esquema(props=None, req=None):
    return {"type": "object", "properties": {**_PROC, **(props or {})}, "required": [*_REQ, *(req or [])]}


_VER_PROCESSO = ("Dados do processo no Viajud: número, sistema, partes, situação na fila, versão da peça, responsável, "
                 "a pasta dos autos e as intimações pendentes da lista do tribunal (com prazos).")
FERRAMENTAS = [
    *([{"name": "resumo_do_dia",
        "description": "Resumo do dia no escritório: intimações novas, prazos dos próximos dias (e vencidos) e peças "
                       "prontas para protocolar, com os processos de cada grupo.",
        "inputSchema": {"type": "object", "properties": {}}},
       {"name": "abrir_processo", "description": _VER_PROCESSO, "inputSchema": _esquema()}] if GERAL else
      [{"name": "ver_processo", "description": _VER_PROCESSO, "inputSchema": _esquema()}]),
    {"name": "listar_intimacoes",
     "description": "Intimações da lista do tribunal (a mesma da tela Intimações do Viajud), em ordem de prazo. "
                    "Filtros: todas; novas (sem análise ou com intimação nova); prazo (vence em até `dias` dias ou já "
                    "venceu); sem_peca; aguardando_cliente; prontas (peça pronta para protocolar); em_andamento.",
     "inputSchema": {"type": "object", "properties": {
         "filtro": {"type": "string", "enum": list(busca.FILTROS)},
         "sistema": {"type": "string", "description": "projudi, eproc, eproc_tjsc… (omita para todos)"},
         "dias": {"type": "integer", "description": "Para o filtro prazo (padrão 7)."},
         "limite": {"type": "integer"}}}},
    {"name": "buscar",
     "description": "Busca no escritório: número do processo (com ou sem máscara), nomes das partes, juízo, texto das "
                    "intimações, da análise e dos documentos coletados (sem acento e sem maiúsculas). Devolve os "
                    "processos com os trechos onde o texto aparece.",
     "inputSchema": {"type": "object", "required": ["texto"], "properties": {
         "texto": {"type": "string"}, "sistema": {"type": "string"}, "limite": {"type": "integer"}}}},
    {"name": "ver_analise",
     "description": "Íntegra da última análise do Viajud do processo (ato pendente, providência, prazo, cálculo, "
                    "riscos, observações, regra sugerida), sem o texto da peça.",
     "inputSchema": _esquema()},
    {"name": "ver_peca",
     "description": "Texto integral da peça atual gerada pelo Viajud para o processo (marcação do escritório) e a versão.",
     "inputSchema": _esquema()},
    {"name": "listar_documentos",
     "description": "Lista os documentos dos autos baixados do processo (referência mov./evento, rótulo, data, se foi "
                    "na íntegra para a análise) com o caminho do texto de cada um. Inclui os documentos enviados pelo "
                    "escritório para a peça.",
     "inputSchema": _esquema()},
    {"name": "ler_documento",
     "description": "Texto de um documento dos autos baixados: informe a referência (ex.: \"mov. 12.1\", \"evento 5\") "
                    "ou o caminho do texto devolvido por listar_documentos. Textos longos vêm em partes (use inicio).",
     "inputSchema": _esquema({"documento": {"type": "string"},
                              "inicio": {"type": "integer", "description": "Caractere inicial (padrão 0)."}},
                             ["documento"])},
    {"name": "calcular",
     "description": "Calcula o débito com o cálculo próprio do Viajud (mesmo da geração das peças): correção e "
                    "juros pelos critérios do escritório. Datas em DD/MM/AAAA ou AAAA-MM-DD.",
     "inputSchema": {"type": "object", "properties": {**_CALCULO, **({} if not GERAL else {"processo": _PROC["processo"]})},
                     "required": ["parcelas"]}},
    {"name": "consultar_tribunal",
     "description": "Consulta agora, no Projudi ou no eproc, pela conta do escritório, os andamentos atuais do processo "
                    "(eventos/movimentos e a capa), somente leitura e sem baixar documentos, e aponta os eventos novos "
                    "desde a última coleta do Viajud. Entra na fila do navegador do tribunal e tem limite por hora: use "
                    "só quando o usuário pedir informação atual do tribunal. Processo fora do Viajud: só no eproc, com "
                    "o número completo e o sistema.",
     "inputSchema": _esquema({"sistema": {"type": "string", "description": "Só para processo fora do Viajud: "
                                          "eproc, eproc_tjsc…"}})},
    {"name": "baixar_autos",
     "description": "Põe um processo do Viajud na fila para baixar os autos completos (como o botão \"Só baixar os "
                    "autos\"), sem gerar peça. Use quando os autos não foram baixados ou estão desatualizados e o "
                    "usuário concordar.",
     "inputSchema": _esquema()},
    {"name": "gerar_peca",
     "description": "Gera a peça agora (ou uma nova versão da peça atual) pela geração oficial do Viajud, com as "
                    "instruções, os modelos e as regras do escritório. O Viajud entrega o PDF e o DOCX na conversa "
                    "quando ficar pronta. Use uma única vez, quando o usuário pedir a peça ou concordar em gerá-la."
                    + (" No chat geral, só para um processo citado com @." if GERAL else ""),
     "inputSchema": _esquema({
         "orientacao": {"type": "string", "description": "Orientação completa e autossuficiente para a geração: "
                        "providência, pedidos, fundamentos combinados, fatos e valores informados na conversa. "
                        "Até 4.000 caracteres."},
         "resumo": {"type": "string", "description": "Uma frase sobre a peça, para o cartão na conversa."},
         "anexos": {"type": "array", "items": {"type": "string"},
                    "description": "Nomes dos arquivos enviados na conversa que devem ir para a peça."}},
         ["orientacao"])},
    {"name": "propor_regra",
     "description": "Propõe uma regra para o Aprendizado do Viajud (as regras valem para todas as próximas peças e "
                    "respostas do escritório). Use só quando o usuário pedir para lembrar uma preferência ou passar a "
                    "fazer algo sempre (\"a partir de agora\", \"sempre que\", \"nunca mais\", \"lembre que\"). O "
                    "usuário salva ou descarta no cartão da conversa: nada vale antes do clique.",
     "inputSchema": {"type": "object", "properties": {
         "regra": {"type": "string", "description": "Texto completo da regra: geral, objetivo, em uma ou duas frases, "
                   "sem dados do caso concreto."},
         "escopo": {"type": "string", "description": "Onde a regra vale: " + ", ".join(aprendizado.ESCOPOS)
                    + " ou outro escopo já usado no Aprendizado."}},
         "required": ["regra"]}},
]


def _processo(entrada=None):
    ref = str((entrada or {}).get("processo") or "").strip()
    if ref:
        r = busca.achar_processo(ref)
        if not r:
            raise ValueError(f"Processo {ref} não encontrado no Viajud. Use buscar para achar o processo.")
        return r
    if PROCESSO:
        r = db.um("SELECT * FROM processos WHERE id=?", (PROCESSO,))
        if r:
            return r
    raise ValueError("Informe o processo (ID do Viajud ou número).")


def ver_processo(entrada):
    r = _processo(entrada)
    dados = db.json_carregar(r.get("dados"), {}) or {}
    responsavel = (db.um("SELECT nome FROM usuarios WHERE id=?", (r["bloqueado_por"],)) or {}).get("nome") \
        if r.get("bloqueado_por") else None
    info = busca.resumo_processo(r)
    return {**info, "mensagem": r.get("mensagem"), "responsavel": responsavel or "livre para a equipe",
            "orientacao_salva": r.get("orientacao") or "", "intimacoes": dados.get("intimacoes") or [],
            "pasta_dos_autos": r.get("pasta"),
            "autos_baixados": bool(r.get("pasta") and (Path(r["pasta"]) / "pacote.md").is_file())}


def _resultado(r):
    return db.json_carregar(r.get("resultado"), {}) or {}


def ver_analise(entrada):
    r = _processo(entrada)
    res = _resultado(r)
    if not res:
        return f"Ainda não há análise do processo {r['numero']}."
    return {"processo": r["numero"], **{k: v for k, v in res.items() if k != "peca" and not k.startswith("_")}}


def ver_peca(entrada):
    r = _processo(entrada)
    res = _resultado(r)
    peca = (res.get("peca") or "").strip()
    if not peca:
        return f"Ainda não há peça gerada no processo {r['numero']}."
    return {"processo": r["numero"], "versao": r.get("versao") or 0, "modelo_utilizado": res.get("modelo_utilizado"),
            "peca": peca}


def _pacote(r):
    pasta = Path(r["pasta"]) if r.get("pasta") else None
    if not (pasta and (pasta / "pacote.json").is_file()):
        return pasta, None
    return pasta, db.json_carregar((pasta / "pacote.json").read_text(encoding="utf-8"), {}) or {}


def listar_documentos(entrada):
    r = _processo(entrada)
    pasta, pac = _pacote(r)
    if pac is None:
        return f"Os autos do processo {r['numero']} ainda não foram baixados (veja baixar_autos)."
    docs = [{"ref": d.get("ref"), "rotulo": d.get("rotulo"), "data": d.get("data"),
             "na_integra_da_analise": d.get("integra", True), "texto": str(pasta / "documentos" / d["txt"]),
             **({"pdf": str(pasta / "documentos" / d["arquivo"])} if d.get("arquivo") else {}),
             **({"ocr": True} if d.get("ocr") else {}), **({"sem_texto": True} if d.get("sem_texto") else {})}
            for d in pac.get("documentos") or [] if d.get("txt")]
    escritorio = pasta / analise.PASTA_ESCRITORIO
    enviados = [str(t) for t in sorted(escritorio.glob("*.txt"))] if escritorio.is_dir() else []
    return {"processo": r["numero"], "pacote": str(pasta / "pacote.md"), "documentos": docs,
            "enviados_pelo_escritorio": enviados}


def _normal(t):
    return " ".join(busca.analise_texto(t).replace(",", " ").split())


def ler_documento(entrada):
    r = _processo(entrada)
    pasta, pac = _pacote(r)
    if pac is None:
        return f"Os autos do processo {r['numero']} ainda não foram baixados (veja baixar_autos)."
    alvo = str(entrada.get("documento") or "").strip()
    if not alvo:
        raise ValueError("Informe o documento.")
    caminho = None
    permitidas = [(pasta / "documentos").resolve(), (pasta / analise.PASTA_ESCRITORIO).resolve()]
    if "/" in alvo or alvo.endswith(".txt"):
        candidato = Path(alvo) if Path(alvo).is_absolute() else pasta / "documentos" / alvo
        try:
            candidato = candidato.resolve()
        except OSError:
            candidato = None
        if candidato and any(base in candidato.parents for base in permitidas) and candidato.is_file():
            caminho = candidato
    if caminho is None:
        chave = _normal(alvo)
        docs = [d for d in pac.get("documentos") or [] if d.get("txt")]
        achado = next((d for d in docs if _normal(d.get("ref")) == chave), None) or next(
            (d for d in docs if chave and chave in _normal(f"{d.get('ref')} {d.get('rotulo')}")), None)
        if achado:
            caminho = pasta / "documentos" / achado["txt"]
    if caminho is None or not caminho.is_file():
        raise ValueError(f"Documento \"{alvo}\" não encontrado nos autos baixados. Veja listar_documentos.")
    texto = caminho.read_text(encoding="utf-8", errors="replace")
    inicio = max(0, int(entrada.get("inicio") or 0))
    trecho = texto[inicio:inicio + LIMITE_LEITURA]
    fim = inicio + len(trecho)
    return {"processo": r["numero"], "documento": caminho.name, "caracteres": len(texto), "inicio": inicio,
            "fim": fim, **({"continua": f"Há mais texto: chame de novo com inicio={fim}."} if fim < len(texto) else {}),
            "texto": trecho}


def resumo_do_dia(_):
    return busca.resumo_do_dia()


def listar_intimacoes(entrada):
    return busca.listar_intimacoes(entrada.get("filtro") or "todas", entrada.get("sistema") or None,
                                   entrada.get("dias") if entrada.get("dias") is not None else 7,
                                   entrada.get("limite") or 50)


def buscar(entrada):
    texto = str(entrada.get("texto") or "").strip()
    if not texto:
        raise ValueError("Informe o texto da busca.")
    achados = busca.buscar(texto, entrada.get("sistema") or None, entrada.get("limite") or 15)
    return {"texto": texto, "total": len(achados), "processos": achados} if achados else \
        f"Nada encontrado para \"{texto}\" no escritório."


def calcular(entrada):
    spec = {k: v for k, v in (entrada or {}).items() if v not in (None, "") and k != "processo"}
    spec.setdefault("criterio", "legal")
    spec.setdefault("indice", db.cfg_ler("indice_padrao", "ipca15") or "ipca15")
    spec["metodo_correcao"] = db.cfg_ler("metodo_correcao", "pro_rata") or "pro_rata"
    spec.setdefault("data_calculo", analise.hoje().isoformat())
    try:
        spec["autos"] = _processo(entrada)["numero"]
    except ValueError:
        spec["autos"] = ""
    spec.setdefault("abatimentos", [])
    spec.setdefault("acrescimos", [])
    r = calculo.para_json(calculo.calcular(spec))
    return {"total": r.get("total"), "bruto": r.get("bruto"), "abatido": r.get("abatido"),
            "acrescimos": r.get("acrescimos"), "data_calculo": spec["data_calculo"],
            "criterios": r.get("criterios_texto"), "parcelas": r.get("parcelas"),
            "totais_parcelas": r.get("totais_parcelas"), "avisos": r.get("avisos")}


def _interno(acao, entrada):
    """Pede ao servidor do Viajud (rota interna, com o token desta resposta)."""
    if not (URL and TOKEN):
        raise ValueError("Esta ferramenta não está disponível nesta conversa.")
    corpo = json.dumps(entrada or {}, ensure_ascii=False).encode("utf-8")
    pedido = urllib.request.Request(f"{URL}/api/chat/interno/{acao}", data=corpo, method="POST", headers={
        "Content-Type": "application/json", "X-Viajud": "1", "X-Viajud-Chat": TOKEN})
    try:
        with urllib.request.urlopen(pedido, timeout=600) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            detalhe = json.loads(e.read().decode("utf-8")).get("detail")
        except Exception:  # noqa: BLE001
            detalhe = None
        raise ValueError(detalhe or f"O servidor recusou o pedido ({e.code}).") from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise ValueError(f"O servidor do Viajud não respondeu: {e}") from None


def consultar_tribunal(entrada):
    return _interno("consultar_tribunal", entrada)


def baixar_autos(entrada):
    return _interno("baixar_autos", entrada)


def gerar_peca(entrada):
    """A geração é disparada pelo servidor do Viajud ao ler esta chamada (chat.py); aqui só a confirmação para a IA."""
    if not str((entrada or {}).get("orientacao") or "").strip():
        raise ValueError("Informe a orientação da peça.")
    if GERAL and not str((entrada or {}).get("processo") or "").strip():
        raise ValueError("Informe o processo da peça (o processo citado com @).")
    return ("Pedido de geração enviado ao Viajud. O cartão da peça aparece no fim da sua resposta, mostra o andamento e "
            "entrega o PDF e o DOCX quando ficar pronta (ou o motivo, se a geração não puder começar). Não redija a peça "
            "na conversa. Se ainda não escreveu o relatório curto da peça, escreva agora (até 5 tópicos curtos); se já "
            "escreveu, encerre a resposta sem repetir nada.")


def propor_regra(entrada):
    """A proposta é mostrada pelo servidor do Viajud ao ler esta chamada (chat.py); aqui só a confirmação para a IA."""
    if len(" ".join(str((entrada or {}).get("regra") or "").split())) < 5:
        raise ValueError("Escreva o texto completo da regra.")
    return ("Regra proposta no cartão da conversa: o usuário salva no Aprendizado ou descarta. Não repita a regra no "
            "texto; diga em uma frase que ela passa a valer para as próximas peças depois de salva.")


FUNCOES = {"ver_processo": ver_processo, "abrir_processo": ver_processo, "ver_analise": ver_analise,
           "ver_peca": ver_peca, "listar_documentos": listar_documentos, "ler_documento": ler_documento,
           "calcular": calcular, "gerar_peca": gerar_peca, "resumo_do_dia": resumo_do_dia,
           "listar_intimacoes": listar_intimacoes, "buscar": buscar, "consultar_tribunal": consultar_tribunal,
           "baixar_autos": baixar_autos, "propor_regra": propor_regra}
_OFERECIDAS = {f["name"] for f in FERRAMENTAS}


def _responder(id_, resultado=None, erro=None):
    msg = {"jsonrpc": "2.0", "id": id_}
    if erro:
        msg["error"] = erro
    else:
        msg["result"] = resultado
    _SAIDA.write(json.dumps(msg, ensure_ascii=False, default=str) + "\n")
    _SAIDA.flush()


def tratar(msg):
    metodo, id_ = msg.get("method"), msg.get("id")
    if id_ is None:                                        # notificação (initialized, cancelled): sem resposta
        return
    if metodo == "initialize":
        pedida = (msg.get("params") or {}).get("protocolVersion") or VERSAO_PROTOCOLO
        _responder(id_, {"protocolVersion": pedida, "capabilities": {"tools": {}},
                         "serverInfo": {"name": "viajud", "version": "1"}})
    elif metodo == "ping":
        _responder(id_, {})
    elif metodo == "tools/list":
        _responder(id_, {"tools": FERRAMENTAS})
    elif metodo == "tools/call":
        params = msg.get("params") or {}
        funcao = FUNCOES.get(params.get("name")) if params.get("name") in _OFERECIDAS else None
        if not funcao:
            _responder(id_, erro={"code": -32602, "message": f"Ferramenta desconhecida: {params.get('name')}"})
            return
        try:
            saida = funcao(params.get("arguments") or {})
            texto = saida if isinstance(saida, str) else json.dumps(saida, ensure_ascii=False, indent=1, default=str)
            _responder(id_, {"content": [{"type": "text", "text": texto}]})
        except Exception as e:  # noqa: BLE001 - o erro volta para a IA, que pode corrigir a chamada
            _responder(id_, {"content": [{"type": "text", "text": f"Erro: {e}"}], "isError": True})
    else:
        _responder(id_, erro={"code": -32601, "message": f"Método não suportado: {metodo}"})


def main():
    for linha in sys.stdin:
        linha = linha.strip()
        if not linha:
            continue
        try:
            msg = json.loads(linha)
        except ValueError:
            continue
        if isinstance(msg, dict):
            tratar(msg)


if __name__ == "__main__":
    main()
