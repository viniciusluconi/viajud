"""Escolha automática do modelo do Claude (app/roteador.py), sem gastar IA: o `claude` falso registra o modelo e o
nível de raciocínio de cada chamada.

Confere o nível escolhido para pedidos típicos do chat (consultas, perguntas sobre o caso, análises, continuação da
conversa), para peças (simples, comuns, complexas, autos grandes, ajuste, correção), para regras e classificações; o
piso das peças (nunca o modelo rápido); o escalonamento quando a resposta falha; o modo fixo de Configurações; e o
registro de uso e custo.

Uso: python3 testes/test_roteador.py (pela bateria: sudo bash testes/rodar.sh test_roteador)
"""
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

# (pedido, opções, nível esperado). Rápido = Haiku; padrão = Sonnet; avançado = Opus.
CHAT = [
    ("Quais prazos vencem esta semana?", {}, "rapido"),
    ("Quais intimações chegaram hoje?", {}, "rapido"),
    ("Liste as intimações novas", {}, "rapido"),
    ("Quantos processos estão aguardando o cliente?", {}, "rapido"),
    ("Faça o resumo do dia", {}, "rapido"),
    ("Saiu algo novo no eproc do 5001234-11.2025.8.16.0014?", {}, "rapido"),
    ("Busque o processo da Maria Souza", {}, "rapido"),
    ("Quais peças estão prontas para protocolar?", {}, "rapido"),
    ("Obrigado!", {}, "rapido"),
    ("Bom dia", {}, "rapido"),
    ("Quais são os pedidos da petição inicial?", {}, "padrao"),
    ("Resuma o processo e a situação atual.", {}, "padrao"),
    ("O que a última intimação determina e qual é o prazo?", {}, "padrao"),
    ("Qual a nova data da audiência?", {}, "padrao"),
    ("Gere a contestação com a preliminar de ilegitimidade passiva", {}, "padrao"),
    ("Escreva uma mensagem para o cliente explicando o andamento", {}, "padrao"),
    ("Veja os documentos que mandei", {"anexos": [{"paginas": 3, "caracteres": 4000}]}, "padrao"),
    ("Compare estes dois processos", {"processos_citados": 2}, "avancado"),
    ("Quais são os riscos e as alternativas neste caso?", {}, "avancado"),
    ("Vale a pena recorrer da sentença?", {}, "avancado"),
    ("Quais teses de defesa você recomenda contra a cobrança?", {}, "avancado"),
    ("Analise a contestação e aponte os pontos fracos", {}, "avancado"),
    ("Baixe os autos do 0005555-11.2025.8.16.0001 e analise junto com este", {}, "avancado"),
    ("Leia o contrato anexo", {"anexos": [{"paginas": 80, "caracteres": 150000}]}, "avancado"),
    ("Explique " + "o caso em detalhes com todos os fatos " * 20, {}, "avancado"),
    # continuação: confirmação curta herda o nível do turno anterior (pode disparar a peça combinada)
    ("sim", {"nivel_anterior": "avancado"}, "avancado"),
    ("pode gerar", {"nivel_anterior": "avancado"}, "padrao"),
    ("e o prazo?", {"nivel_anterior": "avancado"}, "avancado"),
    ("ok", {}, "padrao"),
    ("Quais prazos vencem esta semana?", {"tamanho": "detalhada"}, "padrao"),
]


def pasta_peca(base, nome, intimacao, documento="", orientacao="", ajuste="", tamanho=0):
    pasta = Path(base) / nome
    pasta.mkdir(parents=True)
    historico = "- 12 | 01/03/2024 | Contestação\n- 30 | 10/05/2024 | Sentença\n- 31 | 20/05/2024 | Recurso inominado\n"
    corpo = (f"# Pacote do processo\n\n## Intimações\n- evento: {intimacao}\n\n## Capa e dados do processo\n```text\nx\n```\n\n"
             f"## Índice completo de movimentos/eventos\n{historico}\n## Documentos coletados (íntegra)\n"
             f"### mov. 40.1 · Despacho\n{documento}\n")
    if tamanho:
        corpo += "\n### mov. 2.1 · Inicial\n" + ("Texto dos autos. " * (tamanho // 16))
    (pasta / "pacote.md").write_text(corpo, encoding="utf-8")
    tarefa = "# Tarefa: análise automática de intimação\n\n## O que fazer\n1. Leia.\n"
    if orientacao:
        tarefa += f"\n## ORIENTAÇÃO DO USUÁRIO (prevalece)\n\n{orientacao}\n"
    if ajuste:
        tarefa += f"\n## AJUSTE PEDIDO PELO USUÁRIO NESTA VERSÃO (prevalece)\n\n{ajuste}\n"
    tarefa += "\n## Releitura obrigatória antes de redigir\n\nReleia.\n"
    (pasta / "tarefa.md").write_text(tarefa, encoding="utf-8")
    return pasta


def main():
    with TemporaryDirectory() as dados:
        os.environ["VIAJUD_DADOS"] = dados
        log = Path(dados) / "claude.jsonl"
        os.environ["VIAJUD_TESTE_CLAUDE_LOG"] = str(log)
        from app import analise, aprendizado, db, roteador

        db.iniciar()
        db.cfg_gravar("claude_caminho", str(RAIZ / "testes" / "claude_falso.py"))
        aprendizado.montar_claude_md = lambda *a, **k: None       # não reescreve o CLAUDE.md da cópia do código

        # ---- chat
        erros = []
        for texto, opcoes, esperado in CHAT:
            e = roteador.para_chat(texto, **opcoes)
            if e.nivel != esperado:
                erros.append(f"{texto[:60]!r} {opcoes}: {e.nivel} ({e.motivo}), esperado {esperado}")
        assert not erros, "\n".join(erros)
        e = roteador.para_chat("Quais prazos vencem hoje?")
        assert (e.modelo, e.esforco) == ("claude-haiku-5-5", "low") and e.args() == ["--model", "claude-haiku-5-5", "--effort", "low"], e
        assert roteador.para_chat("Resuma o processo").args() == ["--model", "claude-sonnet-5-5", "--effort", "medium"]
        assert roteador.para_chat("Quais os riscos?").modelo == "claude-opus-5-5"

        # ---- cache da conversa: com a resposta anterior recente, não desce de modelo, só de raciocínio
        e = roteador.para_chat("Quais prazos vencem hoje?", nivel_anterior="avancado", minutos_desde_anterior=3)
        assert (e.nivel, e.modelo, e.esforco) == ("avancado", "claude-opus-5-5", "low"), e
        e = roteador.para_chat("Quais prazos vencem hoje?", nivel_anterior="avancado", minutos_desde_anterior=90)
        assert e.modelo == "claude-haiku-5-5", e                        # cache frio: escolhe livremente
        e = roteador.para_chat("Quais os riscos?", nivel_anterior="rapido", minutos_desde_anterior=2)
        assert e.modelo == "claude-opus-5-5", e                        # subir de modelo nunca espera pelo cache
        e = roteador.para_chat("Quais prazos vencem hoje?", nivel_anterior="maximo", minutos_desde_anterior=2)
        assert e.modelo == "claude-opus-5-5", e                        # o Fable (escalonamento) não prende a conversa

        # ---- peças: o ato atual (intimação e despacho) decide; o histórico do processo não conta
        base = Path(dados) / "pecas"
        casos = [
            (pasta_peca(base, "ciencia", "Intimação para ciência da juntada de documento", "Dê-se ciência às partes."),
             {}, ("padrao", "claude-sonnet-5-5", "low")),
            (pasta_peca(base, "andamento", "Despacho - intimar a parte autora para dar andamento",
                        "Intime-se a parte autora para dar andamento ao feito."), {}, ("padrao", "claude-sonnet-5-5", "low")),
            (pasta_peca(base, "bens", "Despacho - intimar o exequente para indicar bens à penhora em 15 dias",
                        "Intime-se o exequente para indicar bens penhoráveis.", tamanho=100_000), {},
             ("padrao", "claude-sonnet-5-5", "medium")),
            (pasta_peca(base, "contestacao", "Citação - prazo para contestar",
                        "Cite-se a parte ré para, querendo, apresentar contestação em 15 dias."), {},
             ("avancado", "claude-opus-5-5", "high")),
            (pasta_peca(base, "sentenca", "Intimação da sentença", "Julgo procedentes os pedidos..."), {},
             ("avancado", "claude-opus-5-5", "high")),
            (pasta_peca(base, "grande", "Despacho - manifestar sobre o cálculo", "Manifestem-se sobre o cálculo.",
                        tamanho=450_000), {}, ("avancado", "claude-opus-5-5", "high")),
            (pasta_peca(base, "orientada", "Despacho - manifestar", "Manifestem-se.",
                        orientacao="Fazer a réplica rebatendo a preliminar de prescrição."), {},
             ("avancado", "claude-opus-5-5", "high")),
            (pasta_peca(base, "orientada-simples", "Despacho - manifestar", "Manifestem-se.",
                        orientacao="Juntar o comprovante de pagamento das custas."), {}, ("padrao", "claude-sonnet-5-5", "low")),
            (pasta_peca(base, "ajuste", "Despacho - manifestar", "Manifestem-se.",
                        ajuste="Trocar o endereço do cliente no preâmbulo."), {}, ("padrao", "claude-sonnet-5-5", "medium")),
            (pasta_peca(base, "ajuste-tese", "Despacho - manifestar", "Manifestem-se.",
                        ajuste="Acrescentar a tese de prescrição intercorrente."), {}, ("avancado", "claude-opus-5-5", "high")),
            (base / "ciencia", {"correcao": True}, ("avancado", "claude-opus-5-5", "high")),
            (base / "contestacao", {"correcao": True}, ("maximo", "claude-fable-5-2", "high")),
        ]
        for pasta, opcoes, (nivel, modelo, esforco) in casos:
            e = roteador.para_peca(pasta, **opcoes)
            assert (e.nivel, e.modelo, e.esforco) == (nivel, modelo, esforco), (pasta.name, opcoes, e)
        # o modelo do escritório escolhido para a peça também indica a complexidade
        assert roteador.para_peca(base / "ciencia", modelo_peca=Path("modelos/contestacao-consumidor.md")).nivel == \
            "avancado"

        # ---- piso e escalonamento
        assert roteador._escolha("peca", "rapido", "x").nivel == "padrao", "peça nunca usa o modelo rápido"
        cadeia, e = [], roteador.para_chat("Quais prazos vencem hoje?")
        while e:
            cadeia.append(e.modelo)
            e = roteador.subir(e)
        assert cadeia == ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2"], cadeia
        assert roteador.para_tarefa("regra").args() == ["--model", "claude-sonnet-5-5", "--effort", "low"]
        assert roteador.para_tarefa("classificacao").args() == ["--model", "claude-haiku-5-5", "--effort", "low"]

        # ---- chamada real ao `claude` (falso): os argumentos levam o modelo escolhido e o uso fica registrado
        aprendizado.gerar("Nos cumprimentos de sentença, pedir a penhora on-line.", None, "teste")
        chamadas = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
        assert chamadas[-1]["args"][chamadas[-1]["args"].index("--model") + 1] == "claude-sonnet-5-5", chamadas[-1]["args"]
        assert chamadas[-1]["args"][chamadas[-1]["args"].index("--effort") + 1] == "low"

        # ---- análise: a resposta fora do formato no Sonnet é refeita no Opus
        pasta = pasta_peca(base, "invalida", "Despacho - manifestar", "Manifestem-se.")
        (pasta / "tarefa.md").write_text((pasta / "tarefa.md").read_text(encoding="utf-8")
                                         + "\nRESPOSTA_INVALIDA_ATE_OPUS\n", encoding="utf-8")
        antes = len(chamadas)
        res, _ = analise.analisar(f"Aplique a tarefa em {pasta / 'tarefa.md'}.", pasta, "job-invalido")
        assert res["gerar_peca"] is True, res
        modelos = [c["args"][c["args"].index("--model") + 1]
                   for c in map(json.loads, log.read_text(encoding="utf-8").splitlines()[antes:])]
        assert modelos == ["claude-sonnet-5-5", "claude-opus-5-5"], modelos
        uso = db.todos("SELECT tarefa, nivel, modelo, ok, custo_usd FROM uso_ia WHERE ref='job-invalido' ORDER BY id")
        assert [(u["nivel"], u["modelo"]) for u in uso] == [("padrao", "claude-sonnet-5-5"), ("avancado", "claude-opus-5-5")], uso
        resumo = roteador.resumo_uso(30)
        assert resumo["chamadas"] >= 3 and any(x["tarefa"] == "regra" for x in resumo["linhas"]), resumo

        # ---- conta sem crédito: não adianta subir de modelo
        assert analise.erro_conta_claude("Credit balance is too low").startswith("A conta da API")

        # ---- modo fixo (escolha automática desligada em Configurações): vale o modelo de lá, como antes
        db.cfg_gravar("claude_roteamento", "0")
        db.cfg_gravar("claude_modelo", "opus")
        db.cfg_gravar("claude_esforco", "high")
        for e in (roteador.para_chat("Quais prazos vencem hoje?"), roteador.para_peca(base / "ciencia"),
                  roteador.para_tarefa("regra")):
            assert (e.nivel, e.modelo, e.esforco) == ("fixo", "opus", "high"), e
        assert roteador.subir(roteador.para_chat("oi")) is None
        db.cfg_gravar("claude_roteamento", "1")
    print("Roteador de modelos verificado.")


if __name__ == "__main__":
    main()
