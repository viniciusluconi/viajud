"""Modo chat do `claude` falso (claude_falso.py): saída stream-json, como o Claude Code com
--output-format stream-json --verbose --include-partial-messages.

Sobe o servidor MCP indicado em --mcp-config (app/chat_ferramentas.py) e conversa com ele pelo protocolo, como o
Claude Code faz. As palavras na mensagem escolhem o roteiro:
  FERRAMENTAS  chama ver_processo, listar_documentos e ver_analise e responde com os dados recebidos
  PROPOR       chama gerar_peca (os nomes de arquivo .txt citados na mensagem vão como anexos)
  DEMORAR      começa a responder e espera (para testar o botão Parar)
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


class Mcp:
    def __init__(self, caminho):
        cfg = json.load(open(caminho, encoding="utf-8"))["mcpServers"]["viajud"]
        self.proc = subprocess.Popen([cfg["command"], *cfg["args"]], env=cfg["env"], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, text=True, encoding="utf-8")
        self.n = 0
        info = self.pedir("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                         "clientInfo": {"name": "claude-falso", "version": "0"}})
        assert info["serverInfo"]["name"] == "viajud", info
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self.proc.stdin.flush()
        nomes = {t["name"] for t in self.pedir("tools/list", {})["tools"]}
        assert nomes == {"ver_processo", "ver_analise", "ver_peca", "listar_documentos", "calcular", "gerar_peca"}, nomes

    def pedir(self, metodo, params):
        self.n += 1
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": metodo, "params": params}) + "\n")
        self.proc.stdin.flush()
        resposta = json.loads(self.proc.stdout.readline())
        assert resposta["id"] == self.n and "error" not in resposta, resposta
        return resposta["result"]

    def chamar(self, nome, entrada):
        r = self.pedir("tools/call", {"name": nome, "arguments": entrada})
        assert not r.get("isError"), r
        return r["content"][0]["text"]

    def fechar(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=10)


def _ferramenta(mcp, nome, entrada):
    uso = "toolu_" + uuid.uuid4().hex[:8]
    _saida({"type": "assistant", "message": {"id": "msg_" + uuid.uuid4().hex[:8], "role": "assistant", "content": [
        {"type": "tool_use", "id": uso, "name": "mcp__viajud__" + nome, "input": entrada}]}})
    texto = mcp.chamar(nome, entrada)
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
    mcp.fechar()
    texto = " ".join(partes) or "Resposta de teste do chat."
    _texto(texto)
    _saida({"type": "result", "subtype": "success", "is_error": False, "result": texto, "session_id": sessao,
            "total_cost_usd": 0.0})
