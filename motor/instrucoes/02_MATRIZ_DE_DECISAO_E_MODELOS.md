# 02 — MATRIZ DE DECISÃO E CATÁLOGO DOS MODELOS ORVYA

**Como usar:**

1. Identifique a fase do processo e o último ato pendente para o cliente.
2. Ache a linha correspondente na tabela.
3. Use o modelo indicado (texto-base do escritório, na pasta `Modelos orvya/`), adaptado ao caso. Sem modelo, use a peça de referência indicada.
4. Formule apenas os pedidos previstos nos modelos informados e cabíveis no caso. Essa regra também vale para pedidos acessórios e subsidiários e para a redação de peça própria. Combine pedidos previstos quando o despacho exigir mais de uma providência.
5. Confira prazo e cabimento no 05.

**Variáveis dos modelos.** Todas devem ser substituídas por dados reais; nenhuma pode sobrar na peça.

- `${Juizo_processo}`: juízo por extenso, como consta nos autos (ex.: "2º JUIZADO ESPECIAL CÍVEL DE CASCAVEL - PR").
- `${Numero_processo}`: número CNJ.
- `${Polo_ativo}` e `${Polo_passivo}`: nomes completos, em caixa alta.
- `${Data_atual_extenso}`: o gerador preenche sozinho.
- `${WhatsApp}`: telefone autorizado pelo devedor no termo de acordo.
- `${Valor_causa}` e `${Valor_causa_processo}`: valor da causa.
- Qualificação (`${Nome_pessoa}`, `${CPF/CNPJ_pessoa}`, `${RG_pessoa}`, endereço...): dados do cliente.

Resolva também os "(a)" e "o(a)" conforme o gênero e o número da parte.

---

## A. FASE INICIAL E CITAÇÃO

| Situação nos autos | Providência | Modelo / referência |
|---|---|---|
| Cobrar nota promissória, cheque ou duplicata no Juizado | Execução de título extrajudicial (art. 784, I, CPC; art. 53 da Lei 9.099/95) | `inicial-execucao` |
| Crédito sem título executivo, ou título sem força executiva, no Juizado | Ação de cobrança (art. 3º, I, Lei 9.099/95) | `inicial-cobranca` |
| Honorários contratuais do próprio escritório inadimplidos | Execução de honorários (art. 24 da Lei 8.906/94; art. 784, XII, CPC) | `01-inicial-execucao-honorarios` |
| Juízo aponta falta de força executiva e ainda **não** houve citação | Emenda convertendo a execução em cobrança (arts. 321 e 329, I, CPC) | `03-emenda-conversao-execucao-cobranca` |
| Mesmo apontamento, mas **depois** da citação | Conversão vedada (Tema 320/STJ). Defender a executividade ou avaliar nova ação; explicar no chat | Peça própria (ref.: Impugnacao_Embargos_5003021) |
| Juízo questiona a competência pelo local de pagamento do título | Local de pagamento consta do título; competência pelo art. 4º, II, Lei 9.099/95 | `peticao-manifestacao-local-de-pagamento` |
| Juízo pede esclarecimentos (legitimidade, titularidade, documentos) | Esclarecimentos com pedido subsidiário de complementação (art. 321 CPC) | Peça própria (ref.: Manifestacao_PML) |
| AR negativo ("mudou-se", "desconhecido", "ausente") e há novo endereço nos autos ou na orientação | Informar o endereço identificado e o telefone disponível para citação | `peticao-informar-endereco` |
| AR negativo e não há endereço | Busca de endereços (SISBAJUD, RENAJUD, INFOJUD, SIEL, COPEL, SANEPAR) | `peticao-busca-endereco` |
| Busca já deferida, mas o autor foi intimado sem ela ter sido feita | Requerer o cumprimento do despacho anterior | `peticao-cumprir-despacho-retro` |
| AR com motivo "não procurado" | Citação por oficial de justiça (art. 249 CPC) | `peticao-ar-nao-procurado-citacao-oficial-justica` |
| Réu em local incerto depois de esgotadas as buscas | No Juizado não há citação por edital (art. 18, § 2º, Lei 9.099/95). Na execução de título extrajudicial no Juizado, devedor não encontrado leva à extinção (art. 53, § 4º). Fora do Juizado: edital (art. 256 CPC) | Peça própria; avisar riscos no chat |

## B. FASE DE CONHECIMENTO

| Situação | Providência | Modelo / referência |
|---|---|---|
| Contestação juntada e intimação para réplica (procedimento comum) | Impugnação à contestação (arts. 350 e 351 CPC) | Peça própria |
| Intimação para especificar provas | Especificação de provas, com pertinência de cada uma | Peça própria |
| Instrução encerrada, prazo para alegações finais ou memoriais | Alegações finais | Peça própria (ref.: Alegacoes_Finais_Fenix_Cabelos) |
| Cliente precisa de gratuidade | Pedido de gratuidade (arts. 98 e 99 CPC) + declaração | `03-peticao-justica-gratuita` + `declaracao-de-hipossuficiencia` |
| Escritório ingressa no processo | Habilitação (art. 272, §§ 2º e 5º, CPC) | `03-peticao-habilitacao` + `procuracao` ou `substabelecimento` |
| Pedido de peça de desistência | Redigir a desistência, adaptando a menção a poderes específicos ao que consta dos autos (arts. 200, parágrafo único, 485, VIII, e 775 CPC) | `03-peticao-desistencia` |
| Proposta de acordo, contraproposta ou ajuste de vencimentos pendente de resposta nos autos, em qualquer fase | Redigir a manifestação solicitada, pela parte representada e nos termos conhecidos. Na triagem, aplicar a regra ativa do escritório para definir o teor da resposta à proposta | Peça própria |
| Acordo fechado com a parte contrária | Petição conjunta para homologação | `acordo-digital` |
| Audiência com preposto | Carta de preposição | `carta-de-preposicao` |
| Terceiro atingido por decisão que pode ser proferida sem contraditório | Intervenção / limites subjetivos (arts. 119 a 124 e 506 CPC) | Peça própria (ref.: Manifestacao_Rescisao_Jeferson) |
| Denúncia recebida (criminal) | Resposta à acusação (arts. 396 e 396-A CPP) | Peça própria (ref.: Resposta 0035714972024.pdf) |

## C. DECISÕES E RECURSOS (prazos no 05)

| Situação | Providência | Referência |
|---|---|---|
| Decisão com omissão, contradição, obscuridade ou erro material | Embargos de declaração (art. 1.022 CPC; art. 48 Lei 9.099/95) | Peça própria |
| Sentença desfavorável no procedimento comum | Apelação (art. 1.009 CPC): interposição + razões | Apelacao_Mauricio.pdf |
| Sentença desfavorável no Juizado | Recurso inominado (art. 41 Lei 9.099/95), com preparo em 48 horas (art. 42, § 1º) | Estrutura da apelação, adaptada à Turma Recursal |
| Decisão interlocutória do rol do art. 1.015, ou proferida em liquidação, cumprimento ou execução (parágrafo único) | Agravo de instrumento | Peça própria |
| Parte contrária recorreu | Contrarrazões | Contrarrazoes apelação ...pdf; contrarrazoes recurso especial ...pdf |
| Parte contrária opôs embargos de declaração com possível efeito modificativo | Contrarrazões aos embargos (art. 1.023, § 2º, CPC) | Contrarrazoes embargos 0008022892025.pdf |
| Acórdão que viola lei federal ou diverge de outro tribunal | Recurso especial (art. 105, III, CF). Na resposta da parte contrária, explorar as Súmulas 5, 7, 83 e 211/STJ | contrarrazoes recurso especial ...pdf |

## D. CUMPRIMENTO DE SENTENÇA E EXECUÇÃO (rotinas Orvya)

| Situação | Providência | Modelo |
|---|---|---|
| Sentença ou acordo transitado sem pagamento; executado com advogado ou citado | Início do cumprimento: intimação para pagar em 15 dias (art. 523 CPC c/c art. 52, IV, Lei 9.099/95), SISBAJUD/RENAJUD e pesquisas subsidiárias | `peticao-cumprimento-sentenca-padrao` |
| Executado revel | Cumprimento direto, com as diligências | `peticao-cumprimento-sentenca-revel` |
| Acordo homologado descumprido, com WhatsApp autorizado no termo | Execução do saldo com multa de 20%, intimação pelo WhatsApp (art. 19, § 2º, Lei 9.099/95) e diligências | `peticao-descumprimento-acordo` |
| Acordo descumprido (versão enxuta: SISBAJUD e, se infrutífera, RENAJUD) | Execução do saldo com multa de 20% | `03-peticao-descumprimento-acordo` |
| Prosseguimento após acordo, só com intimação pelo WhatsApp | Intimação e prosseguimento das medidas já deferidas | `peticao-execucao-acordo-sem-intimacao` |
| Intimação para apresentar cálculo atualizado | Redigir a manifestação com os valores documentados e instruí-la com o demonstrativo quando disponível | `peticao-calculos-atualizados` |
| SISBAJUD "teimosinha" em curso e intimação para manifestação | Aguardar o decurso e depois apreciar os pedidos pendentes (indicar itens e movimento reais) | `peticao-aguarda-retorno-sisbajud` |
| Bloqueio ou depósito integral; executado intimado e silente (ou concordou) | Alvará e extinção (arts. 924, II, e 925 CPC) | `peticao-alvara-integral-extincao` |
| Bloqueio integral; executado não localizado porque mudou sem comunicar | Considerar intimado (art. 19, § 2º, Lei 9.099/95), alvará e extinção | `peticao-alvara-sem-intimacao` |
| Bloqueio parcial; executado intimado e silente | Alvará do valor e novas diligências | `peticao-alvara-parcial-e-diligencias` |
| Bloqueio parcial; executado mudou sem comunicar | Considerar intimado, alvará e diligências | `peticao-alvara-bloqueio-sem-intimacao-e-diligencias` |
| Bloqueio sem intimação do executado nos autos e com endereço válido | Requerer a intimação (art. 854, §§ 2º e 3º, CPC); depois, conversão em penhora (§ 5º) e alvará; mais diligências se o bloqueio foi parcial | Adaptar o modelo de alvará (ver o exemplo DEMO no 04) |
| Diligências negativas | Nova rodada: SISBAJUD "teimosinha", RENAJUD, SERPJUD, PREVJUD, INFOJUD, SERASAJUD e intimação para indicar bens (art. 774, V, CPC) | `peticao-diligencias-infrutiferas-nova-tentativa` |
| PREVJUD ou ofício indica vínculo de emprego ou benefício | Penhora de 15% dos rendimentos (EREsp 1.874.222/DF; Enunciado 8 da Turma Recursal Plena do TJPR) | `03-peticao-penhora-conta-salario` |
| Pesquisas esgotadas e SERASAJUD já deferido | Suspensão por 1 ano, mantida a inscrição (art. 921, III e § 1º, CPC) | `peticao-suspensao-serasajud`. Na execução de título extrajudicial no Juizado há risco de extinção (art. 53, § 4º, Lei 9.099/95); avisar no chat |
| Executado alega impenhorabilidade (salário, pensão, Bolsa Família) | Manifestação: ônus do executado (art. 854, § 3º, I, CPC) e análise do extrato | Peça própria (ref.: peticao_impugnacao_embargos) |
| Embargos à execução ou impugnação ao cumprimento | Impugnação aos embargos (art. 920, I, CPC) | Peça própria (refs.: Impugnacao_Embargos_5003021; Impugnacao_Embargos_Toscan_Joao_Biesek) |
| Exceção de pré-executividade da parte contrária | Impugnação: cabimento restrito a matérias de ordem pública sem dilação probatória (Súmula 393/STJ, aplicada por analogia), representação e mérito | Peça própria (ref.: impugnacao excessao preexec ...pdf) |
| Cliente é o executado | Exceção de pré-executividade ou embargos, conforme a matéria | Peça própria (ref.: PEtição Exceção de Pré Executividade - Jonir x Cascavel) |
| Pagamento ou quitação fora dos autos | Informar a quitação e requerer a extinção (art. 924, II, CPC) | Adaptar `peticao-alvara-integral-extincao` |

## E. DOCUMENTOS SEM ENDEREÇAMENTO JUDICIAL

`procuracao`, `substabelecimento`, `declaracao-de-hipossuficiencia`, `contrato-de-honorarios`, `carta-de-preposicao`. Gere com o timbrado, sem o fecho padrão (`@FECHO: nenhum`), com a assinatura adequada e linhas de assinatura do cliente quando necessário (veja o 04).

## F. REGRAS DE ADAPTAÇÃO DOS MODELOS

- **Nunca entregue o modelo cru.** Confira se cada pedido faz sentido no caso concreto. Exemplos:
  - não repetir RENAJUD recém-negativo sem motivo;
  - não pedir intimação por WhatsApp sem autorização no termo de acordo;
  - não pedir multa e intimação para pagamento a quem já é revel, se o modelo próprio for o de revel;
  - indicar os itens e o movimento reais onde o modelo traz "XX".
- **Combine modelos** quando o despacho exigir. Exemplo: informar endereço e requerer citação por oficial de justiça.
- **Preserve a redação-padrão** do escritório nas partes que se aplicam. Ela é o "jeito" do escritório.
- **Contextualize:** cite o ato que motivou a petição ("em atenção ao ato ordinatório de mov. 37.1") e os dados concretos (valor bloqueado, data, movimento), em uma frase e sem narrar o histórico (03, seção 2.1).
- **Dados bancários para alvará:** sempre os do 06 (conta do escritório), salvo instrução diferente.
