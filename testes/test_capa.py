"""Classe e juízo da capa coletada (app/capa.py) na lista e na página do processo."""
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
TEMP = TemporaryDirectory()
os.environ["VIAJUD_DADOS"] = TEMP.name
from app import capa, db, pipeline
from app.config import TRABALHO

CAPA_EPROC = """Consulta Processual - Detalhes do Processo
Nº do processo
6000211-39.2026.8.16.0021
Classe da ação: EXECUÇÃO DE TÍTULO EXTRAJUDICIAL
Competência Juizado Especial Cível - Matéria Residual
Data de autuação: 09/07/2026 15:17:27Situação MOVIMENTO
Órgão Julgador: Juízo da 3º Juizado Especial Cível, Criminal e da Fazenda Pública de Cascavel
Juiz(a): Fulana de Tal
"""
CAPA_PROJUDI = """Processo:
0003710-36.2026.8.16.0021
Vara:
2º Juizado Especial Cível de Cascavel
Classe Processual:
12154 - Execução de Título Extrajudicial
Assunto Principal:
4980 - Nota Promissória
"""
ATO = {"juizo": "CAS17VJ01Cadastrar", "classe": "EXECUÇÃO DE TÍTULO EXTRAJUDICIAL", "evento": "Intimação",
       "data_envio": "02/09/2026 17:08:19", "inicio_prazo": "", "final_prazo": ""}


def principal():
    db.iniciar()
    assert capa.codigo_juizo("CAS17VJ01Cadastrar") == "CAS17VJ01"
    assert capa.codigo_juizo("CAS17VJ01 Cadastrar Lembrete") == "CAS17VJ01"
    assert capa.da_cabecalho(CAPA_EPROC) == {
        "classe": "EXECUÇÃO DE TÍTULO EXTRAJUDICIAL",
        "juizo": "Juízo da 3º Juizado Especial Cível, Criminal e da Fazenda Pública de Cascavel"}
    assert capa.da_cabecalho(CAPA_PROJUDI) == {"classe": "Execução de Título Extrajudicial",
                                               "juizo": "2º Juizado Especial Cível de Cascavel"}
    assert capa.da_cabecalho("") == {}

    # Sem coleta: o código limpo da lista do eproc; a classe da lista.
    pipeline.gravar_lista("eproc", [{"numero": "6000211-39.2026.8.16.0021", "url": "u1", "intimacoes": [ATO]},
                                    {"numero": "6000434-89.2026.8.16.0021", "url": "u2", "intimacoes": [dict(ATO, data_envio="11/09/2026 16:17:49")]}],
                          [], "ok")
    fila = {i["numero"]: i for i in pipeline.listar_fila("eproc")}
    assert fila["6000211-39.2026.8.16.0021"]["capa"] == {"classe": "EXECUÇÃO DE TÍTULO EXTRAJUDICIAL", "juizo": "CAS17VJ01", "parte": ""}
    pid1 = fila["6000211-39.2026.8.16.0021"]["id"]
    assinatura = db.um("SELECT assinatura FROM processos WHERE id=?", (pid1,))["assinatura"]

    # Coleta de um processo: o nome do juízo vale também para o outro do mesmo código, ainda não coletado.
    capa.gravar(pid1, "eproc", {"cabecalho": CAPA_EPROC, "intimacoes": [ATO]})
    fila = {i["numero"]: i for i in pipeline.listar_fila("eproc")}
    nome = "Juízo da 3º Juizado Especial Cível, Criminal e da Fazenda Pública de Cascavel"
    assert fila["6000211-39.2026.8.16.0021"]["capa"]["juizo"] == nome
    assert fila["6000434-89.2026.8.16.0021"]["capa"]["juizo"] == nome
    assert json.loads(db.cfg_ler(capa.CFG_MAPA)) == {"eproc|CAS17VJ01": nome}

    # A atualização da lista mantém a capa e não mexe na assinatura (os dados das intimações não mudam).
    pipeline.gravar_lista("eproc", [{"numero": "6000211-39.2026.8.16.0021", "url": "u1", "intimacoes": [ATO]}], [], "ok",
                          marcar_ausentes=False)
    r = db.um("SELECT dados, assinatura FROM processos WHERE id=?", (pid1,))
    assert json.loads(r["dados"])["capa"]["juizo"] == nome and r["assinatura"] == assinatura
    assert pipeline.detalhe(pid1)["capa"]["classe"] == "EXECUÇÃO DE TÍTULO EXTRAJUDICIAL"

    # Projudi coletado antes desta versão: a capa é lida do pacote guardado na partida (uma vez).
    linhas = ["M DE CRISTO", "2º Juizado Especial Cível de Cascavel"]
    pipeline.gravar_lista("projudi", [{"numero": "0003710-36.2026.8.16.0021", "url": "p",
                                       "intimacoes": [{"evento": "Sentença", "data_envio": "13/11/2026", "linhas": linhas}]}], [], "ok")
    pid2 = pipeline.listar_fila("projudi")[0]["id"]
    assert pipeline.listar_fila("projudi")[0]["capa"] == {"classe": "", "juizo": linhas[1], "parte": "M DE CRISTO"}
    pasta = TRABALHO / "projudi_teste"
    pasta.mkdir()
    (pasta / "pacote.json").write_text(json.dumps({"cabecalho": CAPA_PROJUDI}), encoding="utf-8")
    db.executar("UPDATE processos SET pasta=? WHERE id=?", (str(pasta), pid2))
    capa.preencher_existentes()
    assert pipeline.listar_fila("projudi")[0]["capa"]["classe"] == "Execução de Título Extrajudicial"
    (pasta / "pacote.json").unlink()
    capa.preencher_existentes()                       # já preenchido: não relê
    assert pipeline.listar_fila("projudi")[0]["capa"]["classe"] == "Execução de Título Extrajudicial"
    print("OK: classe e juízo da capa, mapa de juízos do eproc, lista preservando a capa e preenchimento dos já coletados.")


if __name__ == "__main__":
    principal()
