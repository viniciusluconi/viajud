"""Servidor de desenvolvimento do Viajud com recarga ao vivo (para ajustar o design da web).

Sobe o servidor real (app.main) com dados de demonstração (os mesmos do CI do iOS: ios/ci/servidor_demo.py) e o
`claude` falso dos testes no chat, sem tribunais e sem IA real. Não toca no banco nem nos arquivos do escritório.
O chat já abre com conversas de exemplo (dev/conversas_exemplo.py), com respostas no tamanho das da IA real.

Recarga ao vivo:
- CSS (web/*.css): o estilo é trocado na página aberta, sem recarregar (a tela, a conversa e os campos ficam como estão).
- JS e HTML (web/): a página recarrega sozinha e volta à mesma rolagem.
- Python (app/): o servidor reinicia sozinho e a página recarrega quando ele volta.

Uso (na raiz do repositório):
    /opt/viajud/venv/bin/python dev/servidor_dev.py [--porta 8766] [--limpar]
Abra http://127.0.0.1:8766 (de outro computador, por um túnel SSH: ssh -N -L 8766:127.0.0.1:8766 usuario@servidor).
Usuário: demo / senha: demo1234
"""
import argparse
import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("VIAJUD_DADOS", str(Path(tempfile.gettempdir()) / "viajud-dev"))
Path(os.environ["VIAJUD_DADOS"]).mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(RAIZ / "ios" / "ci"))

import servidor_demo  # noqa: E402
from app import aprendizado, db  # noqa: E402

# A partida do app remonta motor/CLAUDE.md com as regras do banco; com o banco de demonstração (sem regras), isso
# apagaria as regras aprendidas do escritório gravadas no repositório. No desenvolvimento, o arquivo fica como está.
aprendizado.montar_claude_md = lambda *a, **k: None

servidor_demo.semear()
db.cfg_gravar("lista_auto_min", "0")              # sem leitura automática das listas dos tribunais
sys.path.insert(0, str(RAIZ / "dev"))
import conversas_exemplo  # noqa: E402
conversas_exemplo.semear()                        # conversas com respostas no tamanho das da IA real

from fastapi import Request  # noqa: E402
from fastapi.responses import HTMLResponse, Response, StreamingResponse  # noqa: E402

from app import main  # noqa: E402
from app.config import WEB  # noqa: E402

app = main.app
PARTIDA = str(time.time())                        # muda a cada reinício: a página recarrega quando o servidor volta

CLIENTE = """(() => {
  'use strict';
  // Recarga ao vivo do servidor de desenvolvimento (dev/servidor_dev.py).
  const CHAVE = 'viajud_dev_rolagem';
  const rolador = () => document.querySelector('.area-rolagem') || document.scrollingElement;
  try {
    const salvo = JSON.parse(sessionStorage.getItem(CHAVE) || 'null');
    if (salvo && salvo.hash === location.hash) {
      sessionStorage.removeItem(CHAVE);
      const voltar = (n) => { const r = rolador(); if (r && r.scrollHeight > salvo.y) r.scrollTop = salvo.y; else if (n) setTimeout(() => voltar(n - 1), 150); };
      addEventListener('load', () => voltar(20));
    }
  } catch { /* sem rolagem guardada */ }
  const recarregar = () => {
    sessionStorage.setItem(CHAVE, JSON.stringify({ hash: location.hash, y: rolador()?.scrollTop || 0 }));
    location.reload();
  };
  const trocarCss = (arquivo) => {
    for (const link of document.querySelectorAll('link[rel=stylesheet]')) {
      const url = new URL(link.href);
      if (!url.pathname.endsWith('/' + arquivo)) continue;
      url.searchParams.set('dev', Date.now());
      const novo = link.cloneNode();
      novo.href = url.href;
      novo.onload = () => link.remove();
      link.after(novo);
    }
  };
  let partida = null;
  const fonte = new EventSource('/__dev/eventos');
  fonte.onmessage = (e) => {
    const ev = JSON.parse(e.data);
    if (ev.tipo === 'ola') {
      if (partida && partida !== ev.partida) recarregar();          // o servidor reiniciou (Python alterado)
      partida = ev.partida;
    } else if (ev.tipo === 'css') { trocarCss(ev.arquivo); console.info('[dev] estilo atualizado:', ev.arquivo); }
    else if (ev.tipo === 'recarregar') recarregar();
  };
  const selo = document.createElement('div');
  selo.textContent = 'DEV';
  selo.title = 'Servidor de desenvolvimento: recarga ao vivo ligada';
  selo.style.cssText = 'position:fixed;left:8px;bottom:28px;z-index:99999;padding:1px 6px;border-radius:6px;' +
    'font:600 10px/16px system-ui;background:#f59e0b;color:#111;opacity:.85;pointer-events:none';
  addEventListener('DOMContentLoaded', () => document.body.append(selo));
})();
"""


@app.middleware("http")
async def _sem_cache(request: Request, call_next):
    resp = await call_next(request)
    if request.url.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


# A rota "/" do app devolve o index.html; aqui ela é trocada pela versão com o cliente da recarga.
app.router.routes = [r for r in app.router.routes if getattr(r, "path", None) != "/"]


@app.get("/")
def raiz_dev():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    html = html.replace("</body>", '  <script src="/__dev/recarga.js"></script>\n</body>')
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


@app.get("/__dev/recarga.js")
def recarga_js():
    return Response(CLIENTE, media_type="text/javascript", headers={"Cache-Control": "no-store"})


@app.get("/__dev/eventos")
async def eventos(request: Request):
    from watchfiles import awatch

    async def fluxo():
        yield f"data: {json.dumps({'tipo': 'ola', 'partida': PARTIDA})}\n\n"
        parar = asyncio.Event()

        async def vigiar_desconexao():
            while not await request.is_disconnected():
                await asyncio.sleep(1)
            parar.set()
        asyncio.create_task(vigiar_desconexao())
        async for mudancas in awatch(WEB, stop_event=parar, debounce=150, step=50):
            nomes = {Path(caminho).name for _, caminho in mudancas}
            if nomes and all(n.endswith(".css") for n in nomes):
                for n in sorted(nomes):
                    yield f"data: {json.dumps({'tipo': 'css', 'arquivo': n})}\n\n"
            elif nomes:
                yield f"data: {json.dumps({'tipo': 'recarregar', 'arquivos': sorted(nomes)})}\n\n"

    return StreamingResponse(fluxo(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


if __name__ == "__main__":
    import uvicorn

    argumentos = argparse.ArgumentParser(description="Viajud em modo de desenvolvimento, com recarga ao vivo.")
    argumentos.add_argument("--porta", type=int, default=8766)
    argumentos.add_argument("--limpar", action="store_true", help="apaga os dados de demonstração antes de subir")
    a = argumentos.parse_args()
    if a.limpar:
        import shutil
        shutil.rmtree(os.environ["VIAJUD_DADOS"], ignore_errors=True)
        print("Dados apagados; rode de novo sem --limpar.")
        sys.exit(0)
    print(f"Viajud (desenvolvimento) em http://127.0.0.1:{a.porta}  ·  demo / demo1234  ·  dados em "
          f"{os.environ['VIAJUD_DADOS']}", flush=True)
    os.chdir(RAIZ)
    uvicorn.run("dev.servidor_dev:app", host="127.0.0.1", port=a.porta, log_level="warning",
                reload=True, reload_dirs=[str(RAIZ / "app"), str(RAIZ / "dev")], reload_includes=["*.py"],
                timeout_graceful_shutdown=1)       # o fluxo de recarga fica aberto: não espera ele fechar
