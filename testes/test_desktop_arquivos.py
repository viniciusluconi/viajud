"""Abrir e salvar arquivos pela janela do app (rotas /api/desktop).

Cobre o defeito em que "Abrir" e "Baixar" caíam no navegador padrão do Windows,
sem a sessão do app, e respondiam "Faça login para continuar".

Só roda no Windows: usa o registro e os programas do sistema.

Uso: VIAJUD_DADOS=... python testes/test_desktop_arquivos.py
"""
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

if os.name != "nt":
    print("test_desktop_arquivos: só no Windows; pulando.")
    raise SystemExit(0)

import json
import threading
import time
import urllib.error
import urllib.request

import desktop.dados as dados
import desktop.plataforma as plataforma

dados.preparar()
plataforma.preparar()

import desktop.integracao as integracao  # noqa: E402

revelados = []
integracao.revelar_no_explorer = lambda p: revelados.append(p)   # sem abrir o Explorer no teste
abertos = []
integracao.abrir_no_windows = lambda p, com_word=False: (abertos.append((p, com_word)), "Word" if com_word else "padrão")[1]

import uvicorn  # noqa: E402
from app.config import SAIDA  # noqa: E402
from app.main import app  # noqa: E402

integracao.registrar(app)

porta = dados.reservar_porta()
cfg = uvicorn.Config(app, host="127.0.0.1", port=porta, log_level="warning", access_log=False)
srv = uvicorn.Server(cfg)
threading.Thread(target=srv.run, daemon=True).start()
base = f"http://127.0.0.1:{porta}"
for _ in range(120):
    try:
        urllib.request.urlopen(base + "/", timeout=2)
        break
    except urllib.error.HTTPError:
        break
    except Exception:
        time.sleep(0.5)

cookie = {"v": ""}


def pedir(metodo, caminho, corpo=None, com_cookie=True):
    dados_req = json.dumps(corpo).encode() if corpo is not None else None
    req = urllib.request.Request(base + caminho, data=dados_req, method=metodo)
    req.add_header("X-VIAJUD", "1")
    if dados_req:
        req.add_header("Content-Type", "application/json")
    if com_cookie and cookie["v"]:
        req.add_header("Cookie", cookie["v"])
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            bruto = r.read().decode("utf-8", "replace")
            sc = r.headers.get("set-cookie")
            if sc:
                cookie["v"] = sc.split(";")[0]
            return r.status, (json.loads(bruto) if bruto.startswith(("{", "[")) else bruto)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


falhas = []


def conferir(descricao, condicao, detalhe=""):
    print(("  ok    " if condicao else "  FALHA ") + descricao + ("" if condicao else f"  <- {detalhe}"))
    if not condicao:
        falhas.append(descricao)


# usuário de teste (primeiro acesso cria o administrador)
st, _ = pedir("POST", "/api/setup", {"nome": "Teste", "login": "teste", "senha": "teste-viajud"})
if st != 200:
    pedir("POST", "/api/login", {"login": "teste", "senha": "teste-viajud"})

st, r = pedir("GET", "/api/desktop")
conferir("/api/desktop responde e detecta o Word", st == 200 and r.get("desktop") and r.get("word") is True, f"{st} {r}")

# arquivo de peça, como o app gera
pasta = SAIDA / "2026-11-24"
pasta.mkdir(parents=True, exist_ok=True)
peca = pasta / "Petição 00022095-66.2025.8.16.0021 Mayara.docx"
peca.write_bytes(b"PK\x03\x04 docx de teste")
url = "/api/arquivos/" + "/".join(urllib.request.quote(p) for p in ("2026-11-24", peca.name))

st, r = pedir("POST", "/api/desktop/abrir-url", {"url": url, "word": True})
conferir("abrir .docx manda para o Word, sem cópia",
         st == 200 and r.get("programa") == "Word" and abertos and abertos[-1][0] == peca, f"{st} {r}")

st, r = pedir("POST", "/api/desktop/abrir-url", {"url": url + "?ver=1", "salvar": True})
salvo = Path(r["destino"]) if isinstance(r, dict) and r.get("destino") else None
if salvo is None and isinstance(r, dict):
    salvo = integracao.pasta_downloads() / r.get("nome", "")
conferir("salvar copia para Downloads e mostra no Explorer",
         st == 200 and salvo and salvo.is_file() and revelados, f"{st} {r}")
if salvo and salvo.is_file():
    salvo.unlink()

st, r = pedir("POST", "/api/desktop/abrir-url", {"url": "https://exemplo.com/x.pdf"})
conferir("recusa endereço de fora do app", st == 400, f"{st} {r}")

st, r = pedir("POST", "/api/desktop/abrir-url", {"url": "/api/arquivos/../../../../etc/senha"})
conferir("recusa caminho que sai da pasta de saída", st in (400, 404), f"{st} {r}")

guardado, cookie["v"] = cookie["v"], ""
st, r = pedir("POST", "/api/desktop/abrir-url", {"url": url}, com_cookie=False)
conferir("exige login", st == 401, f"{st} {r}")
cookie["v"] = guardado

# rota sem caminho em disco: passa pela busca interna com o cookie do usuário
st, r = pedir("POST", "/api/desktop/abrir-url", {"url": "/api/regras/exportar", "salvar": True})
outro = integracao.pasta_downloads() / r["nome"] if isinstance(r, dict) and r.get("nome") else None
conferir("abre arquivo servido por outra rota (exportar regras)",
         st == 200 and outro and outro.is_file(), f"{st} {r}")
if outro and outro.is_file():
    outro.unlink()

srv.should_exit = True
print("\nFALHAS:" if falhas else "\nTUDO OK")
for f in falhas:
    print("  - " + f)
sys.exit(1 if falhas else 0)
