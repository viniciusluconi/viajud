"""Modo chat do `claude` falso (claude_falso.py): saída stream-json, como o Claude Code com
--output-format stream-json --verbose --include-partial-messages.

Sobe o servidor MCP indicado em --mcp-config (app/chat_ferramentas.py) e conversa com ele pelo protocolo, como o
Claude Code faz. As palavras na mensagem escolhem o roteiro:
  FERRAMENTAS  chama ver_processo, listar_documentos e ver_analise e responde com os dados recebidos
  PROPOR       chama gerar_peca (os nomes de arquivo .txt citados na mensagem vão como anexos)
  DEMORAR      começa a responder e espera (para testar o botão Parar)
  BUSCAR:termo chama buscar e listar_intimacoes e responde com os números encontrados
  RESUMO       chama resumo_do_dia (chat geral)
  LER          chama ler_documento do processo citado (ou da conversa) com a referência "mov. 30.1"
  TRIBUNAL     chama consultar_tribunal do processo citado (ou da conversa) e responde com o resultado ou o erro
  PECA_GERAL   chama gerar_peca para o processo citado com @ (chat geral)
  ENSINAR      chama propor_regra (regra para o Aprendizado, salva só com o clique do usuário)
  SUGERIR      termina a resposta com o bloco <sugestoes> de próximos passos
--resume sessao-perdida simula a sessão que o Claude Code não encontra mais.
Cada chamada é registrada (argumentos e mensagem) no arquivo de VIAJUD_TESTE_CHAT_LOG.
"""
import json
import os
import re
import subprocess
import sys
import time
import uuid


def _saida(obj):
    print(json.dumps(obj, ensure_ascii=False), flush=True)


PROCESSO_CONVERSA = {"ver_processo", "ver_analise", "ver_peca", "listar_documentos", "ler_documento", "calcular",
                     "gerar_peca", "buscar", "listar_intimacoes", "consultar_tribunal", "baixar_autos",
                     "propor_regra"}
CHAT_GERAL = {"resumo_do_dia", "abrir_processo", "listar_intimacoes", "buscar", "ver_analise", "ver_peca",
              "listar_documentos", "ler_documento", "calcular", "consultar_tribunal", "baixar_autos", "gerar_peca",
              "propor_regra"}


class Mcp:
    def __init__(self, caminho):
        cfg = json.load(open(caminho, encoding="utf-8"))["mcpServers"]["viajud"]
        self.geral = cfg["env"].get("VIAJUD_CHAT_PROCESSO") == "0"
        self.proc = subprocess.Popen([cfg["command"], *cfg["args"]], env=cfg["env"], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, text=True, encoding="utf-8")
        self.n = 0
        info = self.pedir("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                         "clientInfo": {"name": "claude-falso", "version": "0"}})
        assert info["serverInfo"]["name"] == "viajud", info
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self.proc.stdin.flush()
        nomes = {t["name"] for t in self.pedir("tools/list", {})["tools"]}
        assert nomes == (CHAT_GERAL if self.geral else PROCESSO_CONVERSA), nomes

    def pedir(self, metodo, params):
        self.n += 1
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": metodo, "params": params}) + "\n")
        self.proc.stdin.flush()
        resposta = json.loads(self.proc.stdout.readline())
        assert resposta["id"] == self.n and "error" not in resposta, resposta
        return resposta["result"]

    def chamar(self, nome, entrada, erro_ok=False):
        r = self.pedir("tools/call", {"name": nome, "arguments": entrada})
        assert erro_ok or not r.get("isError"), r
        return r["content"][0]["text"]

    def fechar(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=10)


def _ferramenta(mcp, nome, entrada, erro_ok=False):
    uso = "toolu_" + uuid.uuid4().hex[:8]
    _saida({"type": "assistant", "message": {"id": "msg_" + uuid.uuid4().hex[:8], "role": "assistant", "content": [
        {"type": "tool_use", "id": uso, "name": "mcp__viajud__" + nome, "input": entrada}]}})
    texto = mcp.chamar(nome, entrada, erro_ok)
    _saida({"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": uso, "content": texto}]}})
    return texto


def _texto(texto):
    mid = "msg_" + uuid.uuid4().hex[:8]
    _saida({"type": "stream_event", "event": {"type": "message_start", "message": {"id": mid}}})
    for i in range(0, len(texto), 7):
        _saida({"type": "stream_event", "event": {"type": "content_block_delta", "index": 0,
                                                  "delta": {"type": "text_delta", "text": texto[i:i + 7]}}})
    _saida({"type": "assistant", "message": {"id": mid, "role": "assistant", "content": [{"type": "text", "text": texto}]}})


def main(args):
    prompt = sys.stdin.read()
    log = os.environ.get("VIAJUD_TESTE_CHAT_LOG")
    if log:
        with open(log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"args": args, "prompt": prompt, "cwd": os.getcwd()}, ensure_ascii=False) + "\n")
    assert "--verbose" in args and "--strict-mcp-config" in args and "--include-partial-messages" in args, args
    assert args[args.index("--tools") + 1].startswith("Read,Glob,Grep"), args
    assert "MODO CHAT DO VIAJUD" in args[args.index("--append-system-prompt") + 1]
    assert os.environ.get("MCP_TOOL_TIMEOUT"), "a consulta ao tribunal precisa de tempo na ferramenta"
    retomada = args[args.index("--resume") + 1] if "--resume" in args else None
    if retomada == "sessao-perdida":
        _saida({"type": "result", "subtype": "error_during_execution", "is_error": True,
                "result": "No conversation found with session ID: sessao-perdida", "session_id": "x"})
        sys.exit(1)
    sessao = "sessao-chat-fork" if "--fork-session" in args else (retomada or "sessao-chat-1")
    _saida({"type": "system", "subtype": "init", "session_id": sessao, "tools": []})
    mcp = Mcp(args[args.index("--mcp-config") + 1])
    pedido = prompt.rsplit("## Mensagem do usuário", 1)[-1]
    partes = []
    if "DEMORAR" in pedido:
        _texto("Analisando com calma…")
        time.sleep(120)
    if "FERRAMENTAS" in pedido:
        processo = json.loads(_ferramenta(mcp, "ver_processo", {}))
        documentos = json.loads(_ferramenta(mcp, "listar_documentos", {}))
        _ferramenta(mcp, "ver_analise", {})
        partes.append(f"Processo {processo['numero']} ({processo['situacao']}), "
                      f"{len(documentos['documentos'])} documento(s) nos autos.")
    if "PROPOR" in pedido:
        anexos = re.findall(r"\b([\w-]+\.txt)\b", pedido)
        r = _ferramenta(mcp, "gerar_peca", {"orientacao": "Pedir a inclusão do executado no SERASAJUD.",
                                            "resumo": "Pedido de inclusão no SERASAJUD", "anexos": anexos})
        assert "Pedido de geração enviado" in r, r
        partes.append("A peça está sendo gerada.")
    citado = re.search(r"processo id (\d+) no Viajud", prompt)
    alvo = {"processo": citado.group(1)} if citado else {}
    busca = re.search(r"BUSCAR:(\S+)", pedido)
    if busca:
        r = _ferramenta(mcp, "buscar", {"texto": busca.group(1)})
        achados = json.loads(r) if r.startswith("{") else {}
        _ferramenta(mcp, "listar_intimacoes", {"filtro": "todas"})
        partes.append("Encontrei: " + ", ".join(p["numero"] for p in achados.get("processos", [])) + ".")
    if "RESUMO" in pedido:
        r = json.loads(_ferramenta(mcp, "resumo_do_dia", {}))
        partes.append(f"Hoje: {r['novas']['total']} nova(s), {r['prazos']['total']} prazo(s).")
    if "LER" in pedido:
        r = json.loads(_ferramenta(mcp, "ler_documento", {**alvo, "documento": "mov. 30.1"}))
        partes.append(f"Li {r['documento']}: {r['texto'][:40]}")
    if "TRIBUNAL" in pedido:
        r = _ferramenta(mcp, "consultar_tribunal", alvo, erro_ok=True)
        if r.startswith("Erro:"):
            partes.append("Consulta recusada. " + r)
        else:
            r = json.loads(r)
            novos = r["eventos_novos_desde_a_ultima_coleta"]
            partes.append(f"Consulta: {r['total_de_eventos']} evento(s); novos: "
                          f"{[e['seq'] for e in novos] if isinstance(novos, list) else novos}.")
    if "PECA_GERAL" in pedido:
        r = _ferramenta(mcp, "gerar_peca", {**alvo, "orientacao": "Pedir a penhora on-line pelo SISBAJUD.",
                                            "resumo": "Pedido de penhora on-line"}, erro_ok=True)
        partes.append("A peça está sendo gerada." if "Pedido de geração enviado" in r else r)
    if "ENSINAR" in pedido:
        partes.append("Vou propor a regra.")
        r = _ferramenta(mcp, "propor_regra", {"regra": "Nos cumprimentos de sentença, pedir sempre a atualização pelo "
                                              "IPCA-E até a citação.", "escopo": "Cumprimento de sentença e execução"})
        assert "Regra proposta" in r, r
    mcp.fechar()
    texto = " ".join(partes) or "Resposta de teste do chat."
    if "SUGERIR" in pedido:            # próximos passos no fim da resposta, como pedem as instruções do chat
        texto += ("\n\n<sugestoes>\n- Baixar os autos do @0005555-11.2025.8.16.0001 e analisar junto\n"
                  "- Gerar a peça\n</sugestoes>")
    _texto(texto)
    _saida({"type": "result", "subtype": "success", "is_error": False, "result": texto, "session_id": sessao,
            "total_cost_usd": 0.0})
