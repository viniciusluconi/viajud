"""Teste de ponta a ponta do servidor (sem acessar os tribunais): API, bloqueio, análise com um `claude` falso,
cálculo, geração do PDF/DOCX, ajuste com nova versão e regra aprendida.

Uso: VIAJUD_DADOS=/tmp/viajud_teste_srv python3 testes/test_servidor.py
"""
import os
import shutil
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("VIAJUD_DADOS", "/tmp/viajud_teste_srv")
shutil.rmtree(os.environ["VIAJUD_DADOS"], ignore_errors=True)

from fastapi.testclient import TestClient  # noqa: E402

from app import analise, db, indices, main, pipeline  # noqa: E402

H = {"X-VIAJUD": "1"}


def esperar(cliente, pid, finais=("concluido", "sem_peca", "erro", "coletado", "cancelado"), limite=240):
    t0 = time.time()
    while time.time() - t0 < limite:
        d = cliente.get(f"/api/processos/{pid}").json()
        if d["status"] in finais:
            return d
        time.sleep(1)
    raise AssertionError("tempo esgotado")


def main_teste():
    with TestClient(main.app) as c, TestClient(main.app) as c2:
        assert c.get("/api/estado-inicial").json()["tem_usuario"] is False
        assert c.post("/api/setup", json={"nome": "Vinicius", "login": "vini", "senha": "123"}, headers=H).status_code == 400
        assert c.post("/api/setup", json={"nome": "Vinicius", "login": "vini", "senha": "123456"}).status_code == 403
        r = c.post("/api/setup", json={"nome": "Vinicius Luconi", "login": "vini", "senha": "123456"}, headers=H)
        assert r.status_code == 200, r.text
        assert c.get("/api/estado-inicial").json()["usuario"]["admin"] is True
        assert c.post("/api/usuarios", json={"nome": "Érico", "login": "erico", "senha": "abcdef"}, headers=H).is_success
        assert c2.post("/api/login", json={"login": "erico", "senha": "errada"}, headers=H).status_code == 401
        assert c2.post("/api/login", json={"login": "ERICO", "senha": "abcdef"}, headers=H).is_success
        assert c2.post("/api/usuarios", json={"nome": "X", "login": "x", "senha": "abcdef"}, headers=H).status_code == 403

        c.post("/api/config", json={"claude_caminho": str(RAIZ / "testes" / "claude_falso.py"), "claude_modelo": "",
                                    "claude_esforco": "xhigh"},
               headers=H)
        t0 = time.time()                       # a atualização automática dos índices começa na partida
        while time.time() - t0 < 180 and not db.cfg_ler("indices_atualizados_em"):
            time.sleep(2)
        assert indices.serie("taxa_legal"), "índices não foram baixados"
        assert c.post("/api/claude/testar", headers=H).json()["ok"] is True

        # processo de exemplo, como se a lista e a coleta já tivessem ocorrido
        pipeline.gravar_lista("projudi", [{"numero": "0001234-56.2024.8.16.0021", "url": "https://projudi.tjpr.jus.br/x",
                                           "intimacoes": [{"evento": "Ato ordinatório", "data_envio": "10/11/2026",
                                                           "ultimo_dia_ciencia": "20/11/2026",
                                                           "linhas": ["Empresa Exemplo x Fulano", "1º JEC"]}]}],
                              [], "1 processo(s)")
        fila = c.get("/api/fila?sistema=projudi").json()
        assert len(fila["itens"]) == 1 and fila["listas"]["projudi"]["total"] == 1
        pid = fila["itens"][0]["id"]
        pasta = Path(os.environ["VIAJUD_DADOS"]) / "trabalho" / "projudi_teste"
        analise.salvar_pacote({"sistema": "projudi", "numero": "0001234-56.2024.8.16.0021", "coletado_em": "agora",
                               "intimacoes": [], "cabecalho": "Capa", "eventos": [{"seq": 40, "data": "10/11/2026",
                                                                                     "descricao": "Ato ordinatório"}],
                               "documentos": [{"ref": "mov. 30.1", "rotulo": "Sentença", "texto": "Julgo procedente…",
                                               "motivo": "peça-chave"}]}, pasta)
        db.executar("UPDATE processos SET pasta=? WHERE id=?", (str(pasta), pid))

        r = c.post("/api/processar", json={"ids": [pid], "modo": "analisar", "orientacao": "QUEBRAR"}, headers=H).json()
        assert r["enfileirados"], r
        # bloqueio: o outro usuário não consegue mexer
        r2 = c2.post("/api/processar", json={"ids": [pid], "modo": "gerar"}, headers=H).json()
        assert not r2["enfileirados"] and (r2["bloqueados"] or r2["ignorados"]), r2
        d = esperar(c, pid)
        assert d["status"] == "concluido", d["mensagem"]
        assert (pasta / "correcao_1.md").exists(), "o laço de correção deveria ter rodado"
        tipos = {a["tipo"] for a in d["arquivos"]}
        assert {"peca_pdf", "peca_docx", "calculo_pdf", "relatorio"} <= tipos, tipos
        assert d["resultado"]["_calculo"]["total"] > 5000
        texto = (pasta / "peca.txt").read_text(encoding="utf-8")
        assert "{{" not in texto and "reais" in texto and "@ANEXO" in texto
        assert d["bloqueado_por"] is not None
        assert c2.post(f"/api/processos/{pid}/liberar", headers=H).status_code == 400
        pdf = next(a for a in d["arquivos"] if a["tipo"] == "peca_pdf")
        assert c.get("/api/arquivos/" + pdf["caminho"]).content[:4] == b"%PDF"
        assert c.get("/api/arquivos/../viajud.db").status_code == 404

        # ajuste com nova versão e regra aprendida
        r = c.post(f"/api/processos/{pid}/ajustar", json={"adendo": "Incluir pedido de SERASAJUD", "salvar_regra": True},
                   headers=H).json()
        assert r["enfileirados"], r
        d = esperar(c, pid)
        assert d["status"] == "concluido" and d["versao"] == 2, (d["status"], d["mensagem"])
        assert "SERASAJUD" in (pasta / "peca.txt").read_text(encoding="utf-8")
        # "Usar também nas próximas peças": a IA redige a regra a partir do ajuste e escolhe o escopo (à parte da fila).
        for _ in range(60):
            regras = c.get("/api/regras").json()["regras"]
            if regras:
                break
            time.sleep(0.5)
        assert len(regras) == 1, regras
        assert regras[0]["texto"].startswith("Regra refinada pela IA: incluir pedido de SERASAJUD"), regras
        assert regras[0]["escopo"] == "Cumprimento de sentença e execução" and "ajuste do processo" in regras[0]["origem"]
        assert "Regra refinada pela IA: incluir pedido de SERASAJUD" in (RAIZ / "motor" / "CLAUDE.md").read_text(encoding="utf-8")

        # Tela Aprendizado: o pedido do usuário vira o texto redigido pela IA, com o escopo escolhido por ela.
        assert c.post("/api/regras", json={"texto": "abc"}, headers=H).status_code == 400
        g = c.post("/api/regras", json={"texto": "Nas petições simples, DUAS REGRAS; SUBSTITUIR %d" % regras[0]["id"]},
                   headers=H).json()
        assert [x["escopo"] for x in g["regras"]] == ["Geral", "Novo escopo da IA"], g
        assert g["substituidas"] == [regras[0]["id"]] and g["resumo"], g
        todas = {x["id"]: x for x in c.get("/api/regras").json()["regras"]}
        assert not todas[regras[0]["id"]]["ativo"] and all(todas[x["id"]]["ativo"] for x in g["regras"])
        assert all(todas[x["id"]]["texto"].startswith("Regra refinada pela IA") for x in g["regras"])
        assert "Novo escopo da IA" in c.get("/api/regras").json()["escopos"]
        # A regra sugerida na página do processo também passa pela IA.
        p = c.post(f"/api/processos/{pid}/regra", json={"texto": "Pedir SERASAJUD nos cumprimentos"}, headers=H).json()
        assert p["regras"][0]["texto"].startswith("Regra refinada pela IA: pedir SERASAJUD"), p
        assert "no processo" in c.get("/api/regras").json()["regras"][-1]["origem"]
        assert len(d["versoes"]) == 2

        # liberação; sem arquivamento interno: a fila reproduz a lista do tribunal
        assert c.post(f"/api/processos/{pid}/liberar", headers=H).is_success
        assert c2.post(f"/api/processos/{pid}/arquivar", json={"arquivar": True}, headers=H).status_code in (404, 405)
        assert [i["id"] for i in c.get("/api/fila?sistema=projudi").json()["itens"]] == [pid]
        db.executar("UPDATE processos SET arquivado=1 WHERE id=?", (pid,))     # marca de versões anteriores: ignorada
        assert [i["id"] for i in c.get("/api/fila?sistema=projudi").json()["itens"]] == [pid]
        pipeline.gravar_lista("projudi", [], [], "0 processo(s)")               # saiu do tribunal: sai da fila
        assert not c.get("/api/fila?sistema=projudi").json()["itens"]
        assert c.get("/api/estado-inicial").status_code == 200

        # zip e cálculo avulso
        assert c.post("/api/zip", json={"ids": [pid]}, headers=H).content[:2] == b"PK"
        calc = c.post("/api/calculo/documento", json={"criterio": "correcao", "data_calculo": "2026-01-01",
                                                      "parcelas": [{"valor": "1.000,00", "data": "2025-01-01"}]},
                      headers=H).json()
        assert calc["ok"] and calc["resultado"]["total"] > 1000

        # segredos: TOTP inválido é recusado, válido é aceito e não volta para a tela
        assert c.post("/api/config/segredos", json={"projudi_totp": "!!!"}, headers=H).status_code == 400
        assert c.post("/api/config/segredos", json={"projudi_usuario": "123", "projudi_senha": "x",
                                                    "projudi_totp": "JBSWY3DPEHPK3PXP"}, headers=H).is_success
        cfg = c.get("/api/config").json()
        assert cfg["segredos"]["projudi_totp"] and "JBSWY" not in str(cfg)

        # limpeza das regras de teste (o CLAUDE.md do motor é compartilhado)
        for x in c.get("/api/regras").json()["regras"]:
            c.delete(f"/api/regras/{x['id']}", headers=H)
    print("servidor: todos os testes passaram")


if __name__ == "__main__":
    # A inicialização e a limpeza das regras regeneram o CLAUDE.md do motor (compartilhado com o serviço) a partir do
    # banco de teste, sem as regras aprendidas do escritório. Preserva o arquivo original.
    from app.config import CLAUDE_MD
    original = CLAUDE_MD.read_bytes()
    try:
        main_teste()
    finally:
        CLAUDE_MD.write_bytes(original)
