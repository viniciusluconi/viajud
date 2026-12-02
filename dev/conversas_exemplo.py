"""Conversas de exemplo do chat para o servidor de desenvolvimento (dev/servidor_dev.py).

Respostas no tamanho das da IA real (tabela, listas, relatório da peça, consultas aos autos e um arquivo enviado),
para ajustar o design do chat sem gastar a IA. Só grava no banco de demonstração, e só se a usuária de demonstração
ainda não tiver conversas.
"""
from app import chat, db

N1 = "0001234-56.2024.8.16.0021"
N2 = "0007654-32.2025.8.16.0001"
N3 = "5001234-11.2025.8.16.0014"

PRAZOS = f"""Encontrei **3 intimações** com prazo nesta semana:

| Processo | Ato | Prazo | Peça |
|---|---|---|---|
| [{N1}](#processo/1) | Contestação | 04/12 | Pronta |
| [{N2}](#processo/2) | Manifestação sobre o laudo | 05/12 | Sem peça |
| [{N3}](#processo/3) | Réplica | 08/12 | Sem peça |

### Pontos de atenção
- O prazo do **{N2}** vence na sexta e ainda não tem peça: o laudo pericial foi juntado no mov. 87.1 e é \
desfavorável no ponto do nexo causal.
- No **{N3}**, a réplica precisa enfrentar a preliminar de prescrição levantada na contestação (evento 23, CONT1).

Quer que eu gere alguma dessas peças?"""

RELATORIO = """Comecei a gerar a contestação. Resumo do que a peça vai pedir:

## Relatório
**Providência:** contestação no prazo de 15 dias úteis (termo final em 04/12/2026).

**Preliminares**
- Ilegitimidade passiva: o contrato foi firmado com a filial, de CNPJ diverso (mov. 1.4, p. 3).
- Impugnação ao valor da causa: o autor somou os danos morais em duplicidade.

**Mérito**
- Inexistência de falha na prestação do serviço: os registros do sistema (mov. 1.7) mostram a entrega no prazo.
- Subsidiariamente, redução do valor pedido a título de danos morais.

**Pedidos:** acolhimento da preliminar, com extinção sem resolução do mérito (art. 485, VI, do CPC); no mérito, \
improcedência.

**Documentos que acompanham:** contrato social (enviado nesta conversa), procuração e os registros de entrega.

A peça fica pronta em alguns minutos e aparece aqui, em PDF e Word."""

RESUMO = f"""## Resumo do processo {N1}

Ação de indenização por danos materiais e morais movida por **Carlos Rodrigues** contra a **Transportes Alfa \
Ltda.** (cliente), na 2ª Vara Cível de Cascavel. Valor da causa: R$ 48.300,00.

### Partes
- **Autor:** Carlos Rodrigues, representado pela Dra. Ana Souza (OAB/PR 54.321).
- **Ré:** Transportes Alfa Ltda., representada pelo escritório.

### Andamento
1. Petição inicial (mov. 1.1), com pedido de tutela de urgência indeferido (mov. 8.1).
2. Citação da ré por carta, juntada em 10/11/2026 (mov. 11.1).
3. Despacho determinando a apresentação de contestação em 15 dias úteis (mov. 12.1, DESPADEC1).

### Situação atual
- **Prazo:** contestação até **04/12/2026**.
- **Peça:** a versão 1 da contestação já foi gerada e está pronta para protocolar.
- **Risco:** moderado. A tese de ilegitimidade é forte se o contrato da filial for juntado.

Se quiser, posso revisar algum ponto da contestação ou gerar uma nova versão com outro pedido."""


def semear():
    u = db.um("SELECT id FROM usuarios ORDER BY id LIMIT 1")
    if not u or db.um("SELECT id FROM conversas WHERE usuario_id=?", (u["id"],)):
        return
    agora = db.agora()

    def conversa(titulo, processo_id=None):
        cid, _ = db.executar("INSERT INTO conversas(usuario_id, processo_id, titulo, criado_em, atualizado_em) "
                             "VALUES(?,?,?,?,?)", (u["id"], processo_id, titulo, agora, agora))
        return cid

    def mensagem(cid, papel, partes):
        mid, _ = db.executar("INSERT INTO mensagens(conversa_id, papel, partes, criado_em) VALUES(?,?,?,?)",
                             (cid, papel, db.json_texto(partes), agora))
        return mid

    def atividade(texto):
        return {"tipo": "atividade", "texto": texto}

    # Processo citado: o resumo do processo, na aba Chat da página dele.
    cid = conversa("Resuma o processo e a situação atual.", 1)
    mensagem(cid, "usuario", [{"tipo": "texto", "texto": "Resuma o processo e a situação atual."}])
    mensagem(cid, "assistente", [atividade("Lendo os autos (pacote.md)"), atividade("Lendo a análise do Viajud"),
                                 atividade("Lendo a peça atual"), {"tipo": "texto", "texto": RESUMO}])
    # Ensinar ao Viajud: a regra proposta espera o clique em Salvar.
    mensagem(cid, "usuario", [{"tipo": "texto", "texto": "A partir de agora, nas contestações de pessoa física, peça "
                                                         "sempre a gratuidade da justiça."}])
    mensagem(cid, "assistente", [
        {"tipo": "texto", "texto": "Certo. A regra abaixo passa a valer para as próximas peças depois que você salvar."},
        {"tipo": "regra", "id": "exemploregra", "estado": "proposta", "escopo": "Geral",
         "texto": "Nas contestações em que o cliente for pessoa física, pedir sempre a gratuidade da justiça (art. 98 "
                  "do CPC), com a declaração de hipossuficiência."}])

    # Chat geral: prazos da semana e a contestação pedida com @, com um arquivo enviado.
    cid = conversa("Prazos da semana e a contestação do 0001234")
    mensagem(cid, "usuario", [{"tipo": "texto", "texto": "Quais prazos vencem esta semana?"}])
    mensagem(cid, "assistente", [atividade("Listando as intimações (prazo)"), {"tipo": "texto", "texto": PRAZOS}])
    pasta = chat.pasta_conversa(cid) / "anexos"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "a1-contrato-social.pdf").write_bytes(b"%PDF-1.4\n% exemplo\n")
    (pasta / "a1-contrato-social.pdf.txt").write_text("Contrato social da Transportes Alfa Ltda. (exemplo).",
                                                     encoding="utf-8")
    aid, _ = db.executar("INSERT INTO anexos(conversa_id, nome, arquivo, tipo, tamanho, paginas, caracteres, ocr, "
                         "criado_em) VALUES(?,?,?,?,?,?,?,?,?)",
                         (cid, "Contrato social - Transportes Alfa.pdf", "a1-contrato-social.pdf", "pdf", 20, 3, 52, 0,
                          agora))
    pedido = f"Gere a contestação do @{N1}, com a preliminar de ilegitimidade passiva. Segue o contrato social."
    mid = mensagem(cid, "usuario", [
        {"tipo": "texto", "texto": pedido},
        {"tipo": "mencao", "alvo": "processo", "id": 1, "rotulo": N1},
        {"tipo": "anexo", "id": aid, "nome": "Contrato social - Transportes Alfa.pdf", "anexo_tipo": "pdf"}])
    db.executar("UPDATE anexos SET mensagem_id=? WHERE id=?", (mid, aid))
    # Na ordem em que a IA trabalha: consultas, a chamada de gerar_peca e o relatório escrito depois dela.
    mensagem(cid, "assistente", [
        atividade("Lendo a análise do processo"), atividade("Lendo DESPADEC1 (mov. 12.1)"),
        atividade("Lendo Contrato social - Transportes Alfa.pdf"),
        {"tipo": "peca", "id": "exemplo00001", "processo_id": 1, "numero": N1, "estado": "gerando",
         "orientacao": "Contestação com preliminar de ilegitimidade passiva e impugnação ao valor da causa.",
         "resumo": "Contestação com preliminar de ilegitimidade passiva", "versao_esperada": 1,
         "modo": "nova_peca", "incluidos": [aid], "enviada_em": agora},
        {"tipo": "texto", "texto": RELATORIO},
        {"tipo": "sugestoes", "itens": ["Revisar a preliminar de ilegitimidade", f"Consultar o processo @{N3} no eproc",
                                       "Gerar a réplica do 5001234"]}])
