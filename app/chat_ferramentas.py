"""Ferramentas do chat do Viajud para o Claude Code (servidor MCP por stdio, sem dependências).

O Claude Code sobe este processo para cada resposta do chat (chat.py, --mcp-config). O processo e a conversa vêm do
ambiente, definido pelo servidor do Viajud: a IA só enxerga o processo da conversa. Todas as ferramentas só leem.
`gerar_peca` só confirma o pedido: quem dispara a geração é o servidor do Viajud, ao ler a chamada (chat.py).

Uso (pelo Claude Code): python -m app.chat_ferramentas
"""
import json
import os
import sys
from pathlib import Path

_SAIDA = sys.stdout
sys.stdout = sys.stderr            # nada além do protocolo pode sair no stdout

from app import analise, calculo, db  # noqa: E402

VERSAO_PROTOCOLO = "2025-06-18"
PROCESSO = int(os.environ.get("VIAJUD_CHAT_PROCESSO") or 0)
CONVERSA = int(os.environ.get("VIAJUD_CHAT_CONVERSA") or 0)
_CALCULO = {k: v for k, v in analise.SCHEMA["properties"]["calculo"]["properties"].items()
            if k not in ("necessario", "fontes")}

FERRAMENTAS = [
    {"name": "ver_processo",
     "description": "Dados do processo desta conversa no Viajud: número, sistema, situação na fila, versão da peça, "
                    "responsável e as intimações pendentes da lista do tribunal (com prazos).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "ver_analise",
     "description": "Íntegra da última análise do Viajud (ato pendente, providência, prazo, cálculo, riscos, "
                    "observações, regra sugerida), sem o texto da peça.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "ver_peca",
     "description": "Texto integral da peça atual gerada pelo Viajud (marcação do escritório) e a versão.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "listar_documentos",
     "description": "Lista os documentos dos autos baixados (referência mov./evento, rótulo, data, se foi na "
                    "íntegra para a análise) com o caminho do texto de cada um, para abrir com Read. Inclui os "
                    "documentos já enviados pelo escritório para a peça.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "calcular",
     "description": "Calcula o débito com o cálculo próprio do Viajud (mesmo da geração das peças): correção e "
                    "juros pelos critérios do escritório. Datas em DD/MM/AAAA ou AAAA-MM-DD.",
     "inputSchema": {"type": "object", "properties": _CALCULO, "required": ["parcelas"]}},
    {"name": "gerar_peca",
     "description": "Gera a peça agora (ou uma nova versão da peça atual) pela geração oficial do Viajud, com as "
                    "instruções, os modelos e as regras do escritório. O Viajud entrega o PDF e o DOCX na conversa "
                    "quando ficar pronta. Use uma única vez, quando o usuário pedir a peça ou concordar em gerá-la.",
     "inputSchema": {"type": "object", "required": ["orientacao"], "properties": {
         "orientacao": {"type": "string", "description": "Orientação completa e autossuficiente para a geração: "
                        "providência, pedidos, fundamentos combinados, fatos e valores informados na conversa. "
                        "Até 4.000 caracteres."},
         "resumo": {"type": "string", "description": "Uma frase sobre a peça, para o cartão na conversa."},
         "anexos": {"type": "array", "items": {"type": "string"},
                    "description": "Nomes dos arquivos enviados na conversa que devem ir para a peça."}}}},
]


def _processo():
    r = db.um("SELECT * FROM processos WHERE id=?", (PROCESSO,))
    if not r:
        raise ValueError("Processo não encontrado.")
    return r


def ver_processo(_):
    r = _processo()
    dados = db.json_carregar(r.get("dados"), {}) or {}
    responsavel = (db.um("SELECT nome FROM usuarios WHERE id=?", (r["bloqueado_por"],)) or {}).get("nome") \
        if r.get("bloqueado_por") else None
    return {"numero": r["numero"], "sistema": r["sistema"], "situacao": r["status"], "mensagem": r.get("mensagem"),
            "versao_da_peca": r.get("versao") or 0, "na_lista_do_tribunal": bool(r.get("presente")),
            "responsavel": responsavel or "livre para a equipe", "orientacao_salva": r.get("orientacao") or "",
            "intimacoes": dados.get("intimacoes") or [], "pasta_dos_autos": r.get("pasta")}


def _resultado():
    return db.json_carregar(_processo().get("resultado"), {}) or {}


def ver_analise(_):
    res = _resultado()
    if not res:
        return "Ainda não há análise deste processo."
    return {k: v for k, v in res.items() if k != "peca" and not k.startswith("_")}


def ver_peca(_):
    r = _processo()
    peca = (_resultado().get("peca") or "").strip()
    if not peca:
        return "Ainda não há peça gerada neste processo."
    return {"versao": r.get("versao") or 0, "modelo_utilizado": _resultado().get("modelo_utilizado"), "peca": peca}


def listar_documentos(_):
    r = _processo()
    pasta = Path(r["pasta"]) if r.get("pasta") else None
    if not (pasta and (pasta / "pacote.json").is_file()):
        return "Os autos deste processo ainda não foram baixados."
    pac = db.json_carregar((pasta / "pacote.json").read_text(encoding="utf-8"), {}) or {}
    docs = [{"ref": d.get("ref"), "rotulo": d.get("rotulo"), "data": d.get("data"),
             "na_integra_da_analise": d.get("integra", True), "texto": str(pasta / "documentos" / d["txt"]),
             **({"pdf": str(pasta / "documentos" / d["arquivo"])} if d.get("arquivo") else {}),
             **({"ocr": True} if d.get("ocr") else {}), **({"sem_texto": True} if d.get("sem_texto") else {})}
            for d in pac.get("documentos") or [] if d.get("txt")]
    escritorio = pasta / analise.PASTA_ESCRITORIO
    enviados = [str(t) for t in sorted(escritorio.glob("*.txt"))] if escritorio.is_dir() else []
    return {"pacote": str(pasta / "pacote.md"), "documentos": docs, "enviados_pelo_escritorio": enviados}


def calcular(entrada):
    spec = {k: v for k, v in (entrada or {}).items() if v not in (None, "")}
    spec.setdefault("criterio", "legal")
    spec.setdefault("indice", db.cfg_ler("indice_padrao", "ipca15") or "ipca15")
    spec["metodo_correcao"] = db.cfg_ler("metodo_correcao", "pro_rata") or "pro_rata"
    spec.setdefault("data_calculo", analise.hoje().isoformat())
    spec["autos"] = _processo()["numero"]
    spec.setdefault("abatimentos", [])
    spec.setdefault("acrescimos", [])
    r = calculo.para_json(calculo.calcular(spec))
    return {"total": r.get("total"), "bruto": r.get("bruto"), "abatido": r.get("abatido"),
            "acrescimos": r.get("acrescimos"), "data_calculo": spec["data_calculo"],
            "criterios": r.get("criterios_texto"), "parcelas": r.get("parcelas"),
            "totais_parcelas": r.get("totais_parcelas"), "avisos": r.get("avisos")}


def gerar_peca(entrada):
    """A geração é disparada pelo servidor do Viajud ao ler esta chamada (chat.py); aqui só a confirmação para a IA."""
    if not str((entrada or {}).get("orientacao") or "").strip():
        raise ValueError("Informe a orientação da peça.")
    return ("Pedido de geração enviado ao Viajud. O cartão da peça na conversa mostra o andamento e entrega o PDF e o "
            "DOCX quando ficar pronta (ou o motivo, se a geração não puder começar). Não redija a peça na conversa: "
            "diga em uma ou duas frases o que ela vai pedir.")


FUNCOES = {"ver_processo": ver_processo, "ver_analise": ver_analise, "ver_peca": ver_peca,
           "listar_documentos": listar_documentos, "calcular": calcular, "gerar_peca": gerar_peca}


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
        funcao = FUNCOES.get(params.get("name"))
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
