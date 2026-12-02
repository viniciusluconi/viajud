#!/usr/bin/env python3
"""Substituto do `claude` para testes: devolve o JSON no formato do Claude Code (--output-format json)."""
import json
import os
import re
import sys

args = sys.argv[1:]
if "stream-json" in args:                   # chat do Viajud (app/chat.py)
    import chat_falso
    chat_falso.main(args)
    sys.exit(0)
prompt = args[args.index("-p") + 1] if "-p" in args else ""
if prompt.startswith("--"):
    prompt = sys.stdin.read()
modelo = args[args.index("--model") + 1] if "--model" in args else ""
if os.environ.get("VIAJUD_TESTE_CLAUDE_LOG"):  # registro das chamadas (testes do roteador de modelos)
    with open(os.environ["VIAJUD_TESTE_CLAUDE_LOG"], "a", encoding="utf-8") as log:
        log.write(json.dumps({"args": args, "prompt": prompt[-2000:]}, ensure_ascii=False) + "\n")
sessao = args[args.index("--resume") + 1] if "--resume" in args else "sessao-falsa-1"
if "--effort" in args:                      # nível de inteligência escolhido em Configurações
    assert args[args.index("--effort") + 1] in ("low", "medium", "high", "xhigh", "max"), args

if "--version" in args:
    print("9.9.9 (Claude Code falso)")
    sys.exit(0)
if "Responda apenas: OK" in prompt:
    print(json.dumps({"type": "result", "is_error": False, "result": "OK", "session_id": "t"}))
    sys.exit(0)

if "# GERAR REGRA DO ESCRITÓRIO" in prompt:            # aprendizado.gerar: a regra redigida pela IA
    assert "--json-schema" not in args or '"substituidas"' in args[args.index("--json-schema") + 1], args
    pedido = re.search(r"## Pedido do usuário \(com as palavras dele\)\n\n(.*?)\n\n## Contexto", prompt, re.S).group(1)
    tema = pedido.strip().rstrip(".")
    escopo = "Cumprimento de sentença e execução" if re.search(r"cumprimento|SERASAJUD|penhora", pedido, re.I) else "Geral"
    texto = (f"Regra refinada pela IA: {tema[0].lower() + tema[1:]}. Aplicar em todas as peças do escopo, "
             "fundamentando o pedido e mantendo a redação do escritório.")
    substituir = [int(n) for n in re.findall(r"SUBSTITUIR (\d+)", pedido)]
    regras = [{"texto": texto, "escopo": escopo}]
    if "DUAS REGRAS" in pedido:
        regras.append({"texto": "Regra refinada pela IA: segundo assunto do pedido, com a redação completa.", "escopo": "Novo escopo da IA"})
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "ok", "session_id": "regra",
                      "structured_output": {"regras": regras, "substituidas": substituir,
                                            "resumo": "Regra registrada para as próximas peças."}}, ensure_ascii=False))
    sys.exit(0)

ajuste = "AJUSTE PEDIDO" in prompt or sessao == "sessao-ajuste"   # a sessão retomada lembra do ajuste
correcao = "# Correção " in prompt
if ajuste:
    sessao = "sessao-ajuste"
peca = """@ENDERECAMENTO: EXCELENTÍSSIMO(A) SENHOR(A) DOUTOR(A) JUIZ(ÍZA) DE DIREITO DO 1º JUIZADO ESPECIAL CÍVEL DE CASCAVEL - PR.
@AUTOS: 0001234-56.2024.8.16.0021
@PREAMBULO: **EMPRESA EXEMPLO LTDA.**, já qualificada nos autos em epígrafe que move em face de **FULANO DE TAL**, vem, respeitosamente, à presença de Vossa Excelência, por intermédio de seus procuradores signatários, em atenção ao ato ordinatório de mov. 40.1, requerer o cumprimento de sentença.
# 1. DO CUMPRIMENTO DE SENTENÇA
A sentença de mov. 30.1 condenou o executado ao pagamento de R$ 5.000,00, com trânsito em julgado certificado no mov. 35.1.
O débito atualizado até {{DATA_CALCULO}} totaliza {{TOTAL_CALCULO}}, conforme demonstrativo anexo.
Diante do exposto, requer-se:
**a)** a intimação do executado para pagar o débito no prazo de 15 dias, sob pena de multa e honorários de 10% (art. 523, § 1º, do CPC);
**b)** decorrido o prazo sem pagamento, a penhora de ativos financeiros pelo SISBAJUD.
"""
if ajuste:
    peca = peca.replace("**b)** decorrido", "**b)** a inclusão do nome do executado no SERASAJUD;\n**c)** decorrido")
m = re.search(r"(/\S+?/tarefa\.md)", prompt)
tarefa = open(m.group(1), encoding="utf-8").read() if m else prompt
if "QUEBRAR" in tarefa and not correcao:
    peca += "Valor [A CONFIRMAR].\n"
if "RESPOSTA_INVALIDA_ATE_OPUS" in tarefa and ("haiku" in modelo or "sonnet" in modelo):   # o barato falha no formato
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "Sem JSON desta vez.",
                      "session_id": sessao, "total_cost_usd": 0.01}))
    sys.exit(0)

res = {
    "numero": "0001234-56.2024.8.16.0021", "cliente": "Empresa Exemplo Ltda.", "polo_cliente": "Exequente",
    "parte_contraria": "Fulano de Tal", "fase": "Cumprimento de sentença",
    "ato_pendente": "Ato ordinatório de mov. 40.1 intimando o exequente a dar andamento.",
    "providencia": "Petição de cumprimento de sentença", "justificativa": "Trânsito em julgado certificado.",
    "gerar_peca": True, "motivo_sem_peca": "", "depende_do_cliente": False,
    "nome_arquivo": "Petição 0001234-56.2024.8.16.0021 Fulano", "modelo_utilizado": "peticao-cumprimento-sentenca-padrao",
    "prazo": {"base_legal": "art. 218, § 3º, do CPC", "contagem": "5 dias úteis", "termo_final_estimado": "27/11/2026",
              "observacao": "Confirmar no sistema."},
    "calculo": {"necessario": True, "criterio": "legal", "indice": "ipca15",
                "parcelas": [{"descricao": "Valor da condenação", "valor": 5000, "data": "10/03/2024",
                              "juros_desde": "02/04/2024"}],
                "abatimentos": [], "acrescimos": [], "fontes": ["Sentença, mov. 30.1", "Citação, mov. 12.1"]},
    "documentos_anexar": ["Demonstrativo de cálculo"], "riscos": [], "observacoes": ["Teste."],
    "mensagem_cliente": "Olá! Pedimos o cumprimento da sentença.",
    "regra_sugerida": "Nos cumprimentos de sentença, pedir também a inclusão no SERASAJUD." if ajuste else "",
    "peca": peca,
}
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "ok", "session_id": sessao,
                  "total_cost_usd": 0.0, "structured_output": res}, ensure_ascii=False))
