#!/usr/bin/env python3
"""Simula somente as mensagens públicas do Codex utilizadas nos testes, sem acesso à rede."""
import json
import os
import sys
import threading
import time
from pathlib import Path


def emitir(mensagem):
    print(json.dumps(mensagem), flush=True)


def autorizar(perfil):
    while not (perfil.parent / "autorizar-teste").exists():
        time.sleep(.02)
    (perfil / "auth.json").write_text('{"token_de_teste": true}')
    emitir({"method": "account/login/completed", "params": {"loginId": "login-teste", "success": True}})


def executar(perfil, args):
    assert (perfil / "auth.json").is_file()
    assert "OPENAI_API_KEY" not in os.environ and "CODEX_API_KEY" not in os.environ
    assert "--ephemeral" in args and args[args.index("--sandbox") + 1] == "read-only"
    (perfil.parent / "codex-ultimos-args.json").write_text(json.dumps(args))   # conferido pelos testes
    texto = sys.stdin.buffer.read().decode("utf-8")   # como o Codex; no Windows o padrão seria cp1252
    if "--output-schema" in args:
        assert "PACOTE FICTÍCIO" in texto and "--image" in args
        if "AJUSTE DO TESTE" in texto:
            assert "VERSÃO ANTERIOR" in texto
        corrigindo = "## Resposta a corrigir" in texto
        if corrigindo:
            assert "Redija a peça com os elementos confirmados" in texto
        resposta = json.dumps({"gerar_peca": corrigindo, "depende_do_cliente": True,
                               "motivo_sem_peca": "" if corrigindo else "Faltam documentos e autorização do cliente.",
                               "peca": "@ENDERECAMENTO: Ao Juízo\nA parte requer a busca de endereço." if corrigindo else "",
                               "numero": "Teste", "ato_pendente": "Teste", "justificativa": "Teste",
                               "providencia": "Busca de endereço", "prazo": {}, "calculo": None})
    else:
        assert "Responda apenas OK." in texto and "PACOTE FICTÍCIO" not in texto
        resposta = "OK"
    Path(args[args.index("--output-last-message") + 1]).write_text(resposta)


if __name__ == "__main__":
    perfil = Path(os.environ["CODEX_HOME"])
    if "logout" in sys.argv:
        (perfil / "auth.json").unlink()
    elif "exec" in sys.argv:
        executar(perfil, sys.argv)
    elif "debug" in sys.argv and "models" in sys.argv:
        emitir({"models": [
            {"slug": "modelo-a", "display_name": "Modelo A", "visibility": "list", "priority": 2,
             "default_reasoning_level": "medium", "supported_in_api": True,
             "supported_reasoning_levels": [{"effort": e} for e in ("low", "medium", "high", "max", "ultra")]},
            {"slug": "modelo-oculto", "display_name": "Oculto", "visibility": "hide", "priority": 1,
             "supported_reasoning_levels": [{"effort": "low"}]},
            {"slug": "modelo-b", "display_name": "Modelo B", "visibility": "list", "priority": 3,
             "default_reasoning_level": "low", "supported_reasoning_levels": [{"effort": "low"}, {"effort": "high"}]}]})
    else:
        assert "app-server" in sys.argv
        for linha in sys.stdin:
            pedido = json.loads(linha)
            metodo = pedido["method"]
            if metodo == "initialize":
                emitir({"id": pedido["id"], "result": {"userAgent": "codex-teste"}})
            elif metodo == "account/login/start":
                assert pedido["params"]["type"] == "chatgptDeviceCode"
                emitir({"id": pedido["id"], "result": {"type": "chatgptDeviceCode", "loginId": "login-teste",
                        "verificationUrl": "https://auth.openai.com/codex/device", "userCode": "COD-FICTICIO"}})
                threading.Thread(target=autorizar, args=(perfil,), daemon=True).start()
            elif metodo == "account/login/cancel":
                assert pedido["params"]["loginId"] == "login-teste"
                emitir({"id": pedido["id"], "result": {"status": "canceled"}})
                break
