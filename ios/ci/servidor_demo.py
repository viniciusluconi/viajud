"""Servidor Viajud de demonstração para os testes de ponta a ponta do app iOS.

Sobe o servidor real (app.main) com dados temporários, um usuário e processos de exemplo (um com a peça pronta em
PDF), sem acessar os tribunais nem a IA: o chat responde pelo `claude` falso de testes/. O simulador do iOS acessa
pelo endereço http://127.0.0.1:8765.

Uso (na raiz do repositório):  python3 ios/ci/servidor_demo.py [--porta 8765]
Usuário: demo / senha: demo1234
"""
import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("VIAJUD_DADOS", tempfile.mkdtemp(prefix="viajud-demo-"))

import uvicorn  # noqa: E402
from pypdf import PdfWriter  # noqa: E402

from app import auth, db, pipeline  # noqa: E402
from app.config import SAIDA  # noqa: E402

LOGIN, SENHA = "demo", "demo1234"
NUMERO_PRONTO = "0001234-56.2024.8.16.0021"
NUMERO_NOVO = "0007654-32.2025.8.16.0001"
NUMERO_EPROC = "5001234-11.2025.8.16.0014"


def semear():
    db.iniciar()
    # Chat de IA sem IA real: o `claude` falso dos testes do servidor (testes/claude_falso.py, que passa para
    # testes/chat_falso.py no modo stream-json). O servidor chama um caminho .py com o próprio Python
    # (analise.programa), então não depende do shebang nem da permissão de execução.
    db.cfg_gravar("claude_caminho", str(RAIZ / "testes" / "claude_falso.py"))
    if auth.existe_usuario():
        return
    auth.criar_usuario("Usuária Demonstração", LOGIN, SENHA, admin=True)
    pipeline.gravar_lista("projudi", [
        {"numero": NUMERO_PRONTO, "url": "https://projudi.tjpr.jus.br/x",
         "intimacoes": [{"evento": "Despacho - intimar a parte autora para dar andamento", "data_envio": "10/11/2026",
                         "ultimo_dia_ciencia": "20/11/2026", "destino": "Empresa Exemplo Ltda.",
                         "linhas": ["Empresa Exemplo Ltda. x Fulano de Tal", "1º Juizado Especial Cível de Curitiba"]}]},
        {"numero": NUMERO_NOVO, "url": "https://projudi.tjpr.jus.br/y",
         "intimacoes": [{"evento": "Ato ordinatório - manifestar sobre AR negativo", "data_envio": "25/11/2026",
                         "ultimo_dia_ciencia": "05/12/2026",
                         "linhas": ["Comércio Modelo S.A. x Beltrano da Silva", "2ª Vara Cível de Londrina"]}]},
    ], [], "2 processo(s)")
    pipeline.gravar_lista("eproc", [
        {"numero": NUMERO_EPROC, "url": "https://eproc1g.tjpr.jus.br/z",
         "intimacoes": [{"evento": "Intimação eletrônica - sentença", "data_envio": "20/11/2026", "prazo": "15 dias",
                         "classe": "Cumprimento de sentença", "assunto": "Honorários", "juizo": "3ª Vara Cível de Maringá"}]},
    ], [], "1 processo(s)")

    pasta = SAIDA / "Peças"
    pasta.mkdir(parents=True, exist_ok=True)
    pdf = pasta / f"Petição {NUMERO_PRONTO}.pdf"
    escritor = PdfWriter()
    escritor.add_blank_page(width=595, height=842)
    with pdf.open("wb") as f:
        escritor.write(f)
    arquivos = [{"tipo": "peca_pdf", "rotulo": "Peça (.pdf)", "nome": pdf.name,
                 "caminho": pdf.relative_to(SAIDA).as_posix()}]
    resultado = {
        "providencia": "Peticionar requerendo a pesquisa de endereço pelo SISBAJUD.",
        "justificativa": "O despacho intimou a parte autora para dar andamento ao feito no prazo de 5 dias.",
        "cliente": "Empresa Exemplo Ltda.", "polo_cliente": "autora", "parte_contraria": "Fulano de Tal",
        "fase": "Cumprimento de sentença", "gerar_peca": True, "depende_do_cliente": False,
        "prazo": {"termo_final_estimado": "27/11/2026"},
        "documentos_anexar": ["Demonstrativo de cálculo atualizado"],
        "riscos": ["Extinção por abandono se não houver manifestação."],
        "observacoes": ["Confirmar o prazo no sistema."],
        "mensagem_cliente": "Olá! Peticionamos no seu processo pedindo a busca de endereço do devedor.",
    }
    pid = db.um("SELECT id FROM processos WHERE numero=?", (NUMERO_PRONTO,))["id"]
    db.executar("UPDATE processos SET status='concluido', versao=1, resultado=?, arquivos=?, assinatura_gerada=assinatura, "
                "mensagem='Peça gerada.' WHERE id=?", (db.json_texto(resultado), db.json_texto(arquivos), pid))
    db.executar("INSERT INTO versoes(processo_id, versao, usuario_id, adendo, resultado, arquivos, criado_em) "
                "VALUES(?,?,?,?,?,?,?)", (pid, 1, 1, "", db.json_texto(resultado), db.json_texto(arquivos), db.agora()))


if __name__ == "__main__":
    argumentos = argparse.ArgumentParser()
    argumentos.add_argument("--porta", type=int, default=8765)
    argumentos.add_argument("--limpar", action="store_true", help="apaga os dados de demonstração antes de subir")
    a = argumentos.parse_args()
    if a.limpar:
        shutil.rmtree(os.environ["VIAJUD_DADOS"], ignore_errors=True)
    Path(os.environ["VIAJUD_DADOS"]).mkdir(parents=True, exist_ok=True)
    semear()
    from app import main  # noqa: E402  (depois de semear: a partida do app lê o banco)
    print(f"Viajud de demonstração em http://127.0.0.1:{a.porta} (dados em {os.environ['VIAJUD_DADOS']})", flush=True)
    uvicorn.run(main.app, host="127.0.0.1", port=a.porta, log_level="info")
