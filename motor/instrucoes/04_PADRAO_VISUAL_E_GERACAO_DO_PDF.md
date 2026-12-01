# 04 — PADRÃO VISUAL, MARCAÇÃO DA PEÇA E GERAÇÃO DO PDF TIMBRADO

## 1. REGRA DE ENTREGA

Toda peça para protocolo (petição, manifestação, recurso, contrarrazões, inicial, acordo, procuração, substabelecimento, declaração, contrato) sai em **PDF com o timbrado oficial**, acompanhada do **DOCX editável**. Os dois são gerados pelo `_SISTEMA/gerar_peticao.py`.

O documento sai limpo, pronto para protocolo. O gerador **bloqueia** a geração (código de saída 2) e lista o problema quando encontra:

- colchetes com A CONFIRMAR, INSERIR, PREENCHER, CONFERIR, COMPLETAR, VERIFICAR, INFORMAR, PENDENTE, NOTA, OBS, COMENTÁRIO, ATENÇÃO, REVISAR, AJUSTAR ou DEFINIR;
- campos como [NOME], [CPF], [CNPJ], [DATA], [VALOR], [Nº], [●] ou [ ];
- variáveis de modelo `${...}`;
- marcadores "mov. XX", "itens XX", "XX.X";
- "R$ 0,00 (zero)";
- parágrafos iniciados por NOTA:, NOTAS PARA, OBS:, OBSERVAÇÃO:, COMENTÁRIO:, PENDÊNCIA: ou ATENÇÃO:;
- "NÃO PROTOCOLAR", "CONFERIR ANTES DO PROTOCOLO", ou "MINUTA"/"RASCUNHO" no início de parágrafo.

Em caso de bloqueio por campo pendente, reescreva o trecho com os elementos confirmados e gere novamente. A opção `--modelo-com-campos` só pode ser usada quando o usuário pedir expressamente um MODELO EM BRANCO para uso futuro.

O gerador não insere comentários do Word nem destaques, e limpa os metadados de título, assunto e comentários.

## 2. PADRÃO VISUAL (APLICADO AUTOMATICAMENTE, IGUAL AO MODELO OFICIAL)

- **Página e cabeçalho:** A4; margens de 2,5 cm; logo FRUTUOSO & LUCONI ADVOGADOS centralizado no cabeçalho.
- **Rodapé:** faixa azul com "Cascavel - PR | Rua Cuiabá, 4624 - Alto Alegre | Cascavel - PR, 85805-260 | faleconosco@frutuosoeluconi.com.br | frutuosoeluconi.com.br | (45) 3189-0000".
- **Texto:** Arial 12; justificado; entrelinhas 1,3; recuo de 1ª linha de 2 cm; uma linha em branco entre parágrafos.
- **Citações:** recuo de 5 cm, fonte 10.
- **Fecho:** fecho e local/data centralizados; assinaturas em negrito, lado a lado.

## 3. MARCAÇÃO DA PEÇA

A peça é um arquivo `.txt`. Cada linha vira um parágrafo; linhas em branco são ignoradas.

| Marcação | Resultado |
|---|---|
| `@ENDERECAMENTO: texto` | Endereçamento em negrito e caixa alta, seguido de 3 linhas em branco |
| `@AUTOS: 0000000-00.0000.8.16.0021` | "Autos nº ..." em negrito, seguido de 3 linhas em branco. Para vários números seguidos, escreva o rótulo completo em cada linha ("Recurso Especial Cível nº ...", "Autos de origem nº ..."); eles ficam juntos |
| `@PREAMBULO: texto` | Parágrafo de abertura com recuo |
| `@ENDERECO: endereço completo` | Um endereço por linha sob o título **Endereços** |
| `@TELEFONE: número` | Um telefone por linha sob o título **Telefones** |
| `@TITULO: NOME DA PEÇA` | Centralizado, negrito, caixa alta |
| `# 1. TÍTULO DO TÓPICO` | Tópico em negrito e caixa alta, recuo de 2 cm, linha em branco antes |
| `## 1.1. Subtítulo` | Subtópico em negrito |
| `### Subtítulo menor` | Negrito e itálico |
| texto comum | Parágrafo justificado com recuo de 1ª linha (inclui alíneas "**a)** ...", itens "1. ...") |
| `> texto` | Citação (recuo de 5 cm, fonte 10). Uma linha `>` por parágrafo citado |
| `@CENTRO: texto` | Parágrafo centralizado |
| `@SEMRECUO: texto` | Parágrafo sem recuo; linhas seguidas ficam juntas (quadro Apelante/Apelado, dados bancários) |
| `@RECUO: texto` | Recuo de 2 cm à esquerda ("Egrégia Câmara,") |
| `\| col \| col \|` | Tabela; a 1ª linha é o cabeçalho e os valores ficam alinhados à direita |
| `@QUEBRA` | Quebra de página |
| `@ESPACO` | Linha em branco extra |
| `@ENCERRAMENTO` | Insere fecho, local/data e assinaturas neste ponto (fim da interposição, antes das razões) |
| `**negrito**`, `*itálico*`, `***ambos***` | Formatação no texto |

Ao indicar contatos na petição, agrupe as linhas `@ENDERECO:` e depois as linhas `@TELEFONE:`, mesmo quando houver um único item. Escreva apenas o dado após a diretiva, sem marcador ou numeração. Omita a categoria sem dados. O gerador insere cada título em negrito e inicia a lista na linha seguinte. Tanto o título quanto cada item têm recuo de 2 cm apenas na primeira linha.

**Configurações**, em qualquer linha:

- `@FECHO: texto` ou `@FECHO: nenhum`. Padrão: "Termos em que, pede deferimento."
- `@DATA: 17 de novembro de 2026`. Padrão: hoje.
- `@CIDADE: Cascavel`
- `@LOCALDATA: texto completo` ou `@LOCALDATA: nenhum`
- `@ASSINATURA: ambos | erico | vinicius | nenhuma`

Fecho, local/data e assinaturas entram automaticamente no fim. Não os escreva à mão.

O gerador também impede quebra de linha entre "R$" e o valor, e entre "§", "nº" e "art." e o número.

## 4. EXEMPLO COMPLETO (PEÇA FICTÍCIA DE DEMONSTRAÇÃO)

Situação: bloqueio parcial na SISBAJUD, RENAJUD negativo, sem intimação do executado nos autos e intimação do exequente para se manifestar (mov. 37.1).

```
@ENDERECAMENTO: EXCELENTÍSSIMO(A) SENHOR(A) DOUTOR(A) JUIZ(ÍZA) DE DIREITO DO 2º JUIZADO ESPECIAL CÍVEL DE CASCAVEL - PR.
@AUTOS: 0009999-11.2026.8.16.0021
@PREAMBULO: **COMERCIAL ALFA LTDA**, já qualificada nos autos em epígrafe que move em face de **JOÃO EXEMPLO DA SILVA**, vem, respeitosamente, à presença de Vossa Excelência, por intermédio de seus procuradores signatários, em atenção ao ato ordinatório de mov. 37.1, dizer e, ao final, requerer o que segue.
A penhora online via SISBAJUD bloqueou **R$ 1.230,55**, de uma ordem de R$ 5.612,40, e a pesquisa RENAJUD não localizou veículos (mov. 35.1).
Como não consta dos autos a intimação do Executado acerca do bloqueio, requer sua intimação no endereço em que foi citado (mov. 22.1), para manifestação em 5 (cinco) dias (art. 854, §§ 2º e 3º, do CPC). Retornando negativa, requer seja considerado intimado (art. 19, § 2º, da Lei nº 9.099/95).
Decorrido o prazo sem impugnação, requer a conversão da indisponibilidade em penhora (art. 854, § 5º, do CPC) e o levantamento do valor bloqueado, expedindo-se alvará eletrônico nos seguintes dados bancários:
@SEMRECUO: **Banco:** 364 - Gerencianet Pagamentos do Brasil Ltda (Efí Bank)
@SEMRECUO: **Agência:** 0001 - **Conta:** 450615-4
@SEMRECUO: **Beneficiário:** Frutuoso e Luconi Advogados
@SEMRECUO: **CNPJ:** 34.503.694/0001-00
Ademais, diante do numerário insuficiente para satisfazer o crédito e da frustração das diligências ordinárias de penhora, requer-se:
1. Nova tentativa de penhora online através do sistema SISBAJUD, pelo saldo remanescente, com a ordem reiterada pelo período de 30 (trinta) dias (modalidade “teimosinha”);
2. Requisição de informações sobre os imóveis de propriedade do Executado, através do sistema SERPJUD (ou SREI, caso aquele ainda não esteja disponível);
3. Busca no sistema PREVJUD, para a verificação da existência de eventual benefício e/ou vínculo de emprego formalmente registrado e ativo em nome do Executado;
4. A quebra do sigilo fiscal através do sistema INFOJUD para o fim de pesquisar: a) as cópias das 3 (três) últimas DIRPF/DIRPJ e DITR do Executado; e b) a DOI desde janeiro/1980 até a presente data;
5. Inexitosas as buscas anteriores, a inscrição do Executado nos órgãos de proteção ao crédito, através do sistema SERASAJUD (art. 782, § 3º, do CPC);
6. No mais, não sendo encontrados bens, a intimação do Executado para indicar quais são e onde estão os seus bens sujeitos à penhora e os respectivos valores, sob pena de multa de até 20% (vinte por cento) do valor atualizado do débito, por ato atentatório à dignidade da justiça (art. 774, V, do CPC).
```

**Recurso** (interposição + razões no mesmo arquivo):

```
@ENDERECAMENTO: EXCELENTÍSSIMO(A) SENHOR(A) DOUTOR(A) JUIZ(ÍZA) DE DIREITO DA 1ª VARA DA COMARCA DE PENHA/SC.
@AUTOS: 5003520-87.2025.8.24.0089
@PREAMBULO: **NOME**, já qualificado..., interpõe o presente
@TITULO: RECURSO DE APELAÇÃO
@SEMRECUO: contra a sentença do evento 74, pelas razões anexas.
(pedidos da interposição)
@ENCERRAMENTO
@QUEBRA
@CENTRO: **EGRÉGIO TRIBUNAL DE JUSTIÇA DO ESTADO DE SANTA CATARINA**
@TITULO: RAZÕES DE APELAÇÃO
@SEMRECUO: **Apelante:** ...
@SEMRECUO: **Apelados:** ...
@SEMRECUO: **Origem:** ...
@SEMRECUO: **Processo nº:** ...
@RECUO: Egrégia Câmara,
@RECUO: Eminentes Desembargadores,
# 1. CABIMENTO, TEMPESTIVIDADE E PREPARO
(...)
```

**Documento sem endereçamento** (procuração, declaração, contrato):

```
@TITULO: PROCURAÇÃO
@SEMRECUO: **OUTORGANTE:** ...
(...)
@FECHO: nenhum
@ASSINATURA: nenhuma
@CENTRO: ___________________________________
@CENTRO: **NOME DO OUTORGANTE**
```

## 5. COMANDOS

1. **Localizar os scripts:** `ls /mnt/project | grep -i sistema`. Devem aparecer `_SISTEMA_gerar_peticao.py`, `_SISTEMA_analisar_processo.py` e `_SISTEMA_timbrado_oficial_base64_NAO_EXCLUIR.txt`.
2. **Gerar:**
   ```bash
   python3 /mnt/project/_SISTEMA_gerar_peticao.py /tmp/peca.txt --saida "/mnt/user-data/outputs/Tipo_Da_Peca_<numero>" --previa
   ```
3. **Timbrado:** o gerador o encontra sozinho em `/mnt/project`. Se não encontrar, peça ao usuário que anexe na conversa o arquivo `Timbrado_Frutuoso_Luconi.docx` e rode com `--timbrado /mnt/user-data/uploads/<arquivo>.docx`.
4. **Se `/mnt/project` não existir:** obtenha os scripts com `project_read` (`_SISTEMA/gerar_peticao.py`, `_SISTEMA/analisar_processo.py`), salve-os em `/tmp` e execute. **Nunca** use `project_read` no arquivo do timbrado: ele é grande e inútil no chat. Nesse caso, use o anexo do usuário.
5. **Biblioteca faltando:** `pip install python-docx pypdf pillow --break-system-packages`. O PDF exige LibreOffice (`soffice`).
6. **Conferir a prévia** (PNG em `/tmp`, 1ª e última página): timbrado, endereçamento, número dos autos, fecho, data e assinaturas. A prévia não é entregue.
7. **Entregar o PDF e o DOCX** com nome descritivo (`Tipo_Da_Peca_<numero-do-processo>`). Relatório e notas vão no chat.

## 6. MANUTENÇÃO DO TIMBRADO

Para trocar endereço, telefone, e-mail ou logo:

1. Edite o cabeçalho e o rodapé no modelo Word oficial (`Timbrado_Frutuoso_Luconi.docx`).
2. Gere de novo o arquivo base64:
   ```python
   import base64
   b = base64.b64encode(open("Timbrado_Frutuoso_Luconi.docx", "rb").read()).decode()
   cab = ["ARQUIVO DE SISTEMA DO ASSISTENTE JURIDICO - NAO EXCLUIR, NAO EDITAR, NAO LER.",
          "-----BEGIN TIMBRADO DOCX BASE64-----"]
   linhas = [b[i:i + 76] for i in range(0, len(b), 76)]
   open("timbrado_oficial_base64_NAO_EXCLUIR.txt", "w").write(
       "\n".join(cab + linhas + ["-----END TIMBRADO DOCX BASE64-----", ""]))
   ```
3. Substitua `_SISTEMA/timbrado_oficial_base64_NAO_EXCLUIR.txt` no projeto.

Histórico: em 17/11/2026, o e-mail do rodapé passou a ser faleconosco@frutuosoeluconi.com.br.
