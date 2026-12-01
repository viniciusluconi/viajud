# 01 — PROTOCOLO: PDF DO PROCESSO COMPLETO → PEÇA CABÍVEL EM PDF TIMBRADO

**Quando usar:** sempre que o usuário enviar um PDF com os autos integrais (Projudi/TJPR, eproc/TJSC, PJe ou outro), com ou sem comando. A expectativa é que o assistente:

1. entenda o processo;
2. identifique o que está pendente para o cliente do escritório;
3. decida a providência adequada;
4. redija a peça no estilo do escritório;
5. entregue PDF timbrado e DOCX editável, prontos para protocolo;
6. explique tudo no chat.

Os passos 1 a 3 são o mais importante. Uma peça bem escrita para o ato errado não serve.

---

## PASSO 1 — INDEXAR OS AUTOS (NÃO LER TUDO DE UMA VEZ)

```bash
python3 /mnt/project/_SISTEMA_analisar_processo.py "/mnt/user-data/uploads/<arquivo>.pdf" --saida /tmp/autos
```

- Leia `/tmp/autos/indice.md`. Ele traz: número CNJ, sistema provável, páginas que mencionam o escritório, peças por movimento/evento, atos decisórios e intimações, e o texto das últimas páginas.
- Abra só as páginas relevantes em `/tmp/autos/paginas/pXXXX.txt`.
- Leia **por inteiro**, no mínimo:
  - a última decisão, despacho ou ato ordinatório;
  - a última intimação dirigida ao escritório e tudo o que foi juntado depois dela;
  - a peça que abriu a fase atual (inicial, pedido de cumprimento, embargos, recurso);
  - a sentença, o acórdão ou o acordo homologado, se houver;
  - as peças da parte contrária ainda não respondidas;
  - as certidões, os ARs e os resultados de SISBAJUD/RENAJUD/INFOJUD mais recentes.
- Páginas sem texto (escaneadas): renderize só as relevantes e veja a imagem: `pdftoppm -r 80 -f N -l N -png arquivo.pdf /tmp/pg`.
- PDF curto (até cerca de 40 páginas): pode ser lido integralmente.
- Se o script não estiver disponível, extraia o texto com `pdfplumber` ou `pypdf` e siga a mesma lógica.

## PASSO 2 — FICHA DO PROCESSO (VAI NO CHAT, NUNCA NA PEÇA)

- **Identificação:** número, juízo/vara/comarca, sistema (Projudi: "mov. X.Y"; eproc: "Evento X"; PJe: "Id"), classe e rito (JEC, Juizado da Fazenda, procedimento comum, execução, cumprimento de sentença, família, criminal).
- **Partes e polos.** Identifique quem o escritório representa pela orientação, pela capa, pelas peças e pelas assinaturas com OAB/PR 76.850 ou 94.049. Use a designação processual que os dados sustentarem. Registre eventual dúvida no relatório.
- **Linha do tempo:** fase atual e atos relevantes, cada um com data e mov./evento.
- **Último ato judicial:** o que ele determina.
- **Intimação do escritório:** data da leitura/ciência, prazo em dias e termo final, se o sistema mostrar.
- **Valores:** débito, bloqueios, depósitos, acordo e parcelas.
- **Bens, endereços e situação da citação.**
- **Pedidos pendentes de apreciação.**
- **Vícios, nulidades e oportunidades:** prescrição, decadência, ilegitimidade, excesso, impenhorabilidade, erro material.

A ficha não é transcrita na petição. Na peça entra apenas o fato que sustenta cada pedido (03, seção 2.1).

## PASSO 3 — DECIDIR A PROVIDÊNCIA

- Use a `02_MATRIZ_DE_DECISAO_E_MODELOS.md`.
- Regra de ouro: responda exatamente ao que a última intimação determinou e, na mesma peça, faça o processo andar. Exemplo: além de se manifestar sobre o bloqueio, requeira as diligências seguintes.
- **Mais de um caminho possível** (embargos de declaração x apelação; nova SISBAJUD x penhora de salário x suspensão): escolha o mais vantajoso e seguro para o cliente. Explique a escolha e as alternativas no chat.
- **Decisões do cliente.** Redija a peça solicitada, inclusive para recorrer, desistir, renunciar ou transigir. Fundamente a redação nos autos e na orientação recebida. Só atribua anuência às partes ou poderes especiais aos procuradores quando confirmados. Se a decisão sobre o protocolo ainda estiver em aberto, registre-a no relatório.
- **Prazo vencido ou ato já praticado.** Confira as datas, redija a peça solicitada sem afirmar tempestividade incompatível com os autos e indique o risco no relatório. Em triagem sem pedido específico, identifique a medida cabível.
- **Nada pendente.** Em triagem sem pedido de peça, informe que o processo aguarda providência do juízo ou que o ato já foi atendido.

## PASSO 4 — DADOS QUE FALTAM

- Redija a peça pedida com o que consta dos autos e da orientação. Omita detalhes desconhecidos. Use uma referência identificável, como o movimento que contém a proposta, se ela permitir formular o pedido sem repetir dados ausentes.
- Se o dado faltar também nos autos, preserve o objeto da peça e formule apenas o que tiver suporte. Indique fora da peça o dado ou documento necessário à revisão. Não transforme a falta de documento em requerimento genérico de prazo.
- Nunca use colchetes de pendência, "XX", "R$ 0,00 (zero)", `${...}` ou qualquer campo dentro da peça. O gerador bloqueia esses casos.
- Planilha de cálculo: mencione a planilha como apresentada quando ela acompanhar a peça. Com dados insuficientes para o cálculo, identifique o título ou o movimento pertinente e registre a complementação no relatório.

## PASSO 5 — REDIGIR

- **Com Modelo orvya para a situação:** use o texto-base dele, que é o padrão do escritório. Substitua todas as variáveis (`${Juizo_processo}`, `${Numero_processo}`, `${Polo_ativo}`, `${Polo_passivo}`, `${WhatsApp}`, `${Valor_causa}`...). Resolva o gênero "(a)" conforme a parte. Adapte aos fatos, movimentos e valores do caso e corte o que não se aplica.
- **Sem modelo:** redija no estilo do `03_GUIA_DE_ESTILO.md`, tomando como referência a peça do escritório mais parecida (tabela do item 7 do guia).
- Ancore cada fato no movimento, evento ou página.
- Relato enxuto (03, seção 2.1, e 07): só o fato que sustenta cada pedido, com os dados precisos. Nada de histórico movimento por movimento, fatos laterais, detalhes técnicos inúteis, frases-ponte ou ressalvas não provocadas.
- Cite a lei com precisão. Cite jurisprudência apenas se a existência e o teor estiverem confirmados.
- Confira cabimento e prazo no `05_PRAZOS_E_CHECKLISTS.md`.

## PASSO 6 — GERAR O PDF TIMBRADO

```bash
python3 /mnt/project/_SISTEMA_gerar_peticao.py /tmp/peca.txt --saida "/mnt/user-data/outputs/<Tipo_Da_Peca>_<numero-do-processo>" --previa
```

- A marcação da peça está no `04_PADRAO_VISUAL_E_GERACAO_DO_PDF.md`.
- **BLOQUEADO:** reescreva o trecho com os dados confirmados e submeta o texto corrigido ao gerador.
- Veja as prévias (PNG em `/tmp`) da primeira e da última página antes de entregar.

## PASSO 7 — ENTREGAR

**Arquivos:** PDF para protocolo e DOCX editável, com nome descritivo. Exemplo: `Manifestacao_Bloqueio_Parcial_0009999-11.2026.8.16.0021.pdf`.

**No chat**, de forma curta e organizada:

1. **Ficha do processo**, em 5 a 8 linhas.
2. **O que está pendente e qual peça foi feita**, por quê, e as alternativas descartadas.
3. **Prazo:** termo inicial, número de dias, base legal e termo final estimado. Peça confirmação no sistema.
4. **Antes de protocolar:** documentos a anexar (planilha, comprovantes, procuração, guia de preparo), dados assumidos e riscos.

Nada disso entra no PDF ou no DOCX.
