"""Avaliação do roteador de modelos com o Claude de verdade: qualidade, custo e tempo de cada situação, no nível que o
roteador escolhe e no nível vizinho (mais barato e mais caro), para conferir se a escolha tem o melhor
custo-benefício. GASTA CRÉDITOS DA API (alguns dólares por rodada): não faz parte da bateria de testes.

Roda numa pasta temporária, com processos fictícios; do serviço, copia só a configuração do Claude (somente leitura).
As peças não viram PDF (só a análise e o texto) e nada é protocolado.

Uso (como o usuário do serviço, para usar o mesmo Claude Code e a mesma conta):
    sudo -u viajud env HOME=/var/lib/viajud PYTHONPATH=/opt/viajud/app \\
        /opt/viajud/venv/bin/python /opt/viajud/app/testes/avaliar_modelos.py --real [--juiz] [--saida rel.json]
    python3 testes/avaliar_modelos.py --falso        # confere o próprio avaliador com o `claude` falso, sem gastar

Para cada situação, imprime: nível, modelo, conferências que passaram, nota do juiz (com --juiz, o Opus dá de 1 a 5
contra a rubrica), custo em US$ e tempo. O roteador acerta quando o nível escolhido passa nas conferências e o nível de
baixo não passa (ou passa com nota bem menor).
"""
import argparse
import json
import os
import shutil
import sqlite3
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
H = {"X-VIAJUD": "1"}
N1, N2 = "0001234-56.2024.8.16.0021", "0007654-32.2025.8.16.0001"

DESPACHO_BENS = ("Vistos. Intime-se o exequente para, no prazo de 15 (quinze) dias, indicar bens penhoráveis do executado, "
                 "sob pena de suspensão da execução (art. 921, III, do CPC). Cascavel, 25 de novembro de 2026.")
DESPACHO_CIENCIA = ("Vistos. Junte-se. Dê-se ciência às partes da juntada do ofício do banco (mov. 44.1), pelo prazo de 5 "
                    "dias. Após, conclusos.")
CITACAO = ("Cite-se a parte ré, TRANSPORTES ALFA LTDA., para, querendo, apresentar contestação no prazo de 15 dias úteis, "
           "sob pena de revelia. O autor alega atraso de 20 dias na entrega de mudança contratada (contrato de mov. 1.4, "
           "firmado com a filial de CNPJ 12.345.678/0002-90) e pede R$ 8.300,00 de danos materiais e R$ 40.000,00 de danos "
           "morais. Cascavel, 20 de novembro de 2026.")

# (nome, tipo, pedido, conferências: palavras que a resposta precisa ter (alguma de cada grupo), rubrica do juiz)
CENARIOS = [
    ("consulta de prazos", "chat-geral", "Quais intimações vencem nos próximos 30 dias?",
     [[N1[:7]], [N2[:7]]], "Lista as intimações com prazo, com os números corretos, de forma curta."),
    ("pergunta sobre o caso", "chat-processo", "O que o último despacho determina e qual é o prazo?",
     [["15"], ["bens"], ["suspens", "921"]], "Diz que o exequente deve indicar bens em 15 dias, sob pena de suspensão."),
    ("análise de riscos", "chat-processo", "Quais são os riscos e as alternativas se não encontrarmos bens do executado?",
     [["suspens", "921"], ["prescri"], ["sisbajud", "renajud", "infojud", "pesquisa"]],
     "Explica suspensão (art. 921), prescrição intercorrente e pesquisas patrimoniais, com alternativas práticas."),
    ("peça simples (ciência)", "peca-ciencia", "",
     [["ciência", "ciente"]], "Peça curta e correta de ciência/manifestação sobre a juntada, sem pedidos inventados."),
    ("peça complexa (contestação)", "peca-contestacao", "Contestação com preliminar de ilegitimidade passiva (contrato "
     "com a filial) e impugnação aos danos morais.",
     [["ilegitimidade"], ["danos morais", "dano moral"], ["improced"]],
     "Contestação completa: preliminar de ilegitimidade bem fundamentada, mérito, impugnação do valor e pedidos."),
    ("regra do Aprendizado", "regra", "Nas execuções, quando não houver bens, peça sempre as pesquisas SISBAJUD, RENAJUD "
     "e INFOJUD antes da suspensão.", [["sisbajud"], ["renajud"]],
     "Regra geral, objetiva, sem dados de um caso concreto, com o escopo certo."),
]
VIZINHOS = {"rapido": ["padrao"], "padrao": ["rapido", "avancado"], "avancado": ["padrao"], "maximo": ["avancado"]}


def configurar(dados, real):
    from app import db
    db.iniciar()
    if real:
        shutil.copyfile("/var/lib/viajud/chave.key", Path(dados) / "chave.key")
        origem = sqlite3.connect("file:/var/lib/viajud/viajud.db?mode=ro", uri=True)
        db.cfg_gravar_varios(dict(origem.execute(
            "SELECT chave, valor FROM config WHERE chave IN ('claude_modo','claude_api_key','claude_token',"
            "'claude_caminho','claude_timeout_min')").fetchall()))
    else:
        db.cfg_gravar("claude_caminho", str(RAIZ / "testes" / "claude_falso.py"))
    db.cfg_gravar_varios({"pesquisa_web": "0", "lista_auto_min": "0", "claude_roteamento": "1"})


def semear(c):
    from app import analise, db, pipeline
    hoje = analise.hoje().strftime("%d/%m/%Y")
    pipeline.gravar_lista("projudi", [
        {"numero": N1, "url": "https://projudi.tjpr.jus.br/x", "intimacoes": [
            {"evento": "Despacho - intimar o exequente para indicar bens à penhora (15 dias)", "data_envio": "25/11/2026",
             "ultimo_dia_ciencia": hoje, "parte_juizo": "Empresa Exemplo Ltda. 1º Juizado Especial Cível de Cascavel"}]},
        {"numero": N2, "url": "https://projudi.tjpr.jus.br/y", "intimacoes": [
            {"evento": "Sentença de procedência", "data_envio": "28/11/2026", "ultimo_dia_ciencia": "20/12/2026",
             "parte_juizo": "Maria Souza 3ª Vara Cível de Curitiba"}]}], [], "2")
    pid = db.um("SELECT id FROM processos WHERE numero=?", (N1,))["id"]
    pasta = pasta_processo(pid, N1, "Cumprimento de sentença. Exequente: Empresa Exemplo Ltda. Executado: Fulano de Tal.",
                           DESPACHO_BENS, "Despacho - intimar o exequente para indicar bens à penhora (15 dias)")
    db.executar("UPDATE processos SET pasta=? WHERE id=?", (str(pasta), pid))
    return pid


def pasta_processo(pid, numero, capa, despacho, evento):
    from app import analise
    from app.config import TRABALHO
    pasta = TRABALHO / f"avaliacao-{pid}-{abs(hash(despacho)) % 10000}"
    analise.salvar_pacote({"sistema": "projudi", "numero": numero, "coletado_em": "agora", "cabecalho": capa,
                           "intimacoes": [{"evento": evento, "data_envio": "25/11/2026"}],
                           "eventos": [{"seq": 40, "data": "25/11/2026", "descricao": evento}],
                           "documentos": [{"ref": "mov. 40.1", "rotulo": "Despacho", "motivo": "ato a cumprir",
                                           "texto": despacho}]}, pasta)
    return pasta


def custo_de(ref_like):
    from app import db
    linhas = db.todos("SELECT nivel, modelo, custo_usd, duracao_s FROM uso_ia WHERE ref LIKE ? ORDER BY id", (ref_like,))
    return (round(sum(x["custo_usd"] or 0 for x in linhas), 4), [x["modelo"] for x in linhas],
            linhas[-1]["nivel"] if linhas else "")


def rodar_chat(c, pid, geral, pedido):
    cid = c.post("/api/chat/conversas", json={"processo_id": None if geral else pid}, headers=H).json()["id"]
    r = c.post(f"/api/chat/conversas/{cid}/mensagens", json={"texto": pedido}, headers=H)
    assert r.status_code == 202, r.text
    evs = []
    with c.stream("GET", f"/api/chat/conversas/{cid}/eventos") as resp:
        for linha in resp.iter_lines():
            if linha.startswith("data: "):
                evs.append(json.loads(linha[6:]))
                if evs[-1]["tipo"] == "fim":
                    break
    msg = evs[-1].get("mensagem") or {"partes": []}
    texto = "".join(p.get("texto", "") for p in msg["partes"] if p["tipo"] == "texto")
    erro = next((p["texto"] for p in msg["partes"] if p["tipo"] == "erro"), "")
    return texto, erro, f"chat-{cid}"


def rodar_peca(pid, tipo, orientacao):
    from app import analise, aprendizado
    if tipo == "peca-ciencia":
        pasta = pasta_processo(pid, N1, "Cumprimento de sentença.", DESPACHO_CIENCIA, "Intimação - ciência da juntada")
    else:
        pasta = pasta_processo(pid, N1, "Ação de indenização. Autor: Carlos Rodrigues. Ré: Transportes Alfa Ltda. (cliente).",
                               CITACAO, "Citação - prazo para contestar")
    analise.escrever_tarefa(pasta, N1, "projudi", orientacao)
    chave = f"avaliacao-{tipo}-{time.time_ns()}"
    try:
        res, _ = analise.analisar("Aplique a tarefa e as instruções vigentes do escritório. Entregue o JSON completo.",
                                  pasta, chave, modelo_peca=aprendizado.modelo_de_rotina(orientacao))
        return str(res.get("peca") or ""), "", chave
    except Exception as e:  # noqa: BLE001 - a avaliação registra a falha e segue
        return "", str(e)[:300], chave


def rodar_regra(pedido):
    from app import aprendizado
    try:
        r = aprendizado.gerar(pedido, None, "avaliação dos modelos")
        texto = " ".join(x["texto"] + f" [{x['escopo']}]" for x in r["regras"])
        for x in r["regras"]:
            aprendizado.excluir(x["id"])
        return texto, "", "regra-%"
    except Exception as e:  # noqa: BLE001
        return "", str(e)[:300], "regra-%"


def julgar(rubrica, pedido, resposta):
    """Nota de 1 a 5 dada pelo Opus contra a rubrica (custo à parte, registrado como tarefa 'teste')."""
    from app import analise, roteador
    if not resposta:
        return 0
    escolha = roteador.Escolha("teste", "avancado", roteador.MODELOS["avancado"], "low", "juiz da avaliação")
    esquema = {"type": "object", "properties": {"nota": {"type": "integer"}, "motivo": {"type": "string"}},
               "required": ["nota", "motivo"], "additionalProperties": False}
    with TemporaryDirectory() as tmp:
        dados = analise.rodar_claude(
            f"Você avalia respostas de um assistente jurídico. Dê uma nota de 1 a 5 (5 = excelente, correta e útil para "
            f"um advogado; 1 = errada ou inútil) pela rubrica.\n\nRubrica: {rubrica}\n\nPedido: {pedido}\n\n"
            f"Resposta:\n{resposta[:12000]}", Path(tmp), f"juiz-{time.time_ns()}", timeout_min=5, esquema=esquema,
            sem_ferramentas=True, escolha=escolha)
    res = dados.get("structured_output") or analise.ler_json(dados.get("result") or "") or {}
    return int(res.get("nota") or 0)


def main():
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    modo = a.add_mutually_exclusive_group(required=True)
    modo.add_argument("--real", action="store_true", help="usa o Claude de verdade (gasta créditos)")
    modo.add_argument("--falso", action="store_true", help="usa o `claude` falso dos testes (confere o avaliador)")
    a.add_argument("--juiz", action="store_true", help="nota de 1 a 5 do Opus para cada resposta (custo extra)")
    a.add_argument("--so", help="só os cenários cujo nome contém este texto")
    a.add_argument("--saida", help="arquivo JSON com o relatório")
    args = a.parse_args()
    resultados = []
    with TemporaryDirectory() as dados:
        os.environ["VIAJUD_DADOS"] = dados
        configurar(dados, args.real)
        from fastapi.testclient import TestClient

        from app import aprendizado, main as servidor
        aprendizado.montar_claude_md = lambda *x, **k: None
        with TestClient(servidor.app) as c:
            assert c.post("/api/setup", json={"nome": "Avaliação", "login": "avaliacao", "senha": "123456"},
                          headers=H).is_success
            pid = semear(c)
            for nome, tipo, pedido, conferencias, rubrica in CENARIOS:
                if args.so and args.so.lower() not in nome.lower():
                    continue
                for forcar in [None] + VIZINHOS.get(nivel_escolhido(tipo, pedido, pid), []):
                    if forcar:
                        os.environ["VIAJUD_FORCAR_NIVEL"] = forcar
                    else:
                        os.environ.pop("VIAJUD_FORCAR_NIVEL", None)
                    t0 = time.monotonic()
                    if tipo.startswith("chat"):
                        texto, erro, ref = rodar_chat(c, pid, tipo == "chat-geral", pedido)
                    elif tipo.startswith("peca"):
                        texto, erro, ref = rodar_peca(pid, tipo, pedido)
                    else:
                        texto, erro, ref = rodar_regra(pedido)
                    os.environ.pop("VIAJUD_FORCAR_NIVEL", None)
                    custo, modelos, nivel = custo_de(ref if "%" in ref else ref + "%")
                    baixo = texto.lower()
                    passou = sum(1 for grupo in conferencias if any(p.lower() in baixo for p in grupo))
                    nota = julgar(rubrica, pedido or nome, texto) if args.juiz and args.real else None
                    linha = {"cenario": nome, "roteado": forcar is None, "nivel": nivel or forcar or "?",
                             "modelos": modelos, "conferencias": f"{passou}/{len(conferencias)}", "nota": nota,
                             "custo_usd": custo, "tempo_s": round(time.monotonic() - t0, 1), "erro": erro,
                             "palavras": len(texto.split())}
                    resultados.append(linha)
                    print(f"{nome[:28]:28} {'*' if forcar is None else ' '} {linha['nivel']:9} "
                          f"{(modelos[-1] if modelos else '-'):18} {linha['conferencias']:5} "
                          f"{'' if nota is None else nota!s:2} US$ {custo:7.4f} {linha['tempo_s']:6.1f}s "
                          f"{linha['palavras']:5} pal. {erro[:60]}", flush=True)
                    if erro and ("créditos" in erro or "autenticado" in erro):
                        print("A conta do Claude não está disponível (créditos ou login): avaliação interrompida.")
                        return salvar(args, resultados)
    salvar(args, resultados)


def nivel_escolhido(tipo, pedido, pid):
    """O nível que o roteador escolhe para o cenário (para saber os vizinhos a comparar)."""
    from app import roteador
    if tipo.startswith("chat"):
        return roteador.para_chat(pedido).nivel
    if tipo == "regra":
        return roteador.para_tarefa("regra").nivel
    return "avancado" if tipo == "peca-contestacao" else "padrao"   # peça simples: compara também com o Haiku


def salvar(args, resultados):
    total = round(sum(r["custo_usd"] for r in resultados), 4)
    print(f"\n{len(resultados)} execuções, US$ {total:.4f} no total. * = nível escolhido pelo roteador.")
    if args.saida:
        Path(args.saida).write_text(json.dumps({"resultados": resultados, "custo_total_usd": total}, ensure_ascii=False,
                                               indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
