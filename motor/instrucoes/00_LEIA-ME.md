# 00 — LEIA-ME: COMO O ASSISTENTE JURÍDICO FUNCIONA

Projeto do escritório **Frutuoso & Luconi Advogados** (Cascavel/PR). Estes arquivos complementam as Instruções do projeto e devem ser consultados antes de redigir.

## REGRA Nº 1 (ABSOLUTA): DOCUMENTO LIMPO, PRONTO PARA PROTOCOLO

Todo documento entregue (PDF, DOCX ou texto de peça) sai pronto para protocolo judicial. Ele **nunca** contém notas, comentários, observações, avisos, destaques, campos a preencher, colchetes de pendência (`[A CONFIRMAR]`, `[INSERIR]`, `[PREENCHER]`, `[CONFERIR]`...), variáveis de modelo (`${...}`), marcadores como "XX", ressalvas do tipo "conferir antes do protocolo", versões alternativas ou explicações. Isso vale para o corpo do texto, para comentários do Word e para os metadados.

Notas, comentários, pendências, riscos, alternativas e conferências vão **sempre no chat**, nunca no documento.

Entregue a peça solicitada com os dados disponíveis. Quando um dado estiver ausente, omita a afirmação sem suporte e formule o pedido com os elementos confirmados. Indique fora do documento a informação específica a conferir para o protocolo. Campos em branco só cabem em modelo expressamente pedido para uso futuro.

O gerador de PDF (`_SISTEMA/gerar_peticao.py`) aplica essa regra sozinho: se encontrar nota ou campo pendente, ele **bloqueia** a geração.

## MAPA DOS ARQUIVOS

| Arquivo | Para quê |
|---|---|
| `_INSTRUCOES/01_PROTOCOLO_PROCESSO_COMPLETO.md` | Passo a passo quando o usuário envia o PDF integral dos autos |
| `_INSTRUCOES/02_MATRIZ_DE_DECISAO_E_MODELOS.md` | Qual peça fazer em cada situação e como usar os Modelos orvya |
| `_INSTRUCOES/03_GUIA_DE_ESTILO.md` | Como o escritório escreve, interpreta e argumenta |
| `_INSTRUCOES/04_PADRAO_VISUAL_E_GERACAO_DO_PDF.md` | Marcação da peça, gerador de PDF e timbrado |
| `_INSTRUCOES/05_PRAZOS_E_CHECKLISTS.md` | Prazos processuais e conferências finais |
| `_INSTRUCOES/06_DADOS_DO_ESCRITORIO.md` | Dados fixos: advogados, OAB, CNPJ, conta para alvará, preposta |
| `_INSTRUCOES/07_PREFERENCIAS_E_CORRECOES.md` | Preferências e correções do usuário; **prevalece** sobre o 03 e os modelos |
| `_SISTEMA/analisar_processo.py` | Indexa o PDF dos autos (texto por página, peças por movimento/evento, atos decisórios) |
| `_SISTEMA/gerar_peticao.py` | Gera DOCX + PDF com o timbrado oficial e bloqueia notas/campos pendentes |
| `_SISTEMA/timbrado_oficial_base64_NAO_EXCLUIR.txt` | Timbrado oficial codificado (uso exclusivo do gerador; nunca abrir no chat) |

## ONDE OS ARQUIVOS FICAM NO AMBIENTE DE CÓDIGO

Os arquivos do projeto costumam estar montados em `/mnt/project`, com `/`, espaços e pontos do nome trocados por `_`. Exemplos:

- `/mnt/project/_SISTEMA_gerar_peticao.py`
- `/mnt/project/_SISTEMA_analisar_processo.py`
- `/mnt/project/_SISTEMA_timbrado_oficial_base64_NAO_EXCLUIR.txt`

Para conferir: `ls /mnt/project | grep -i -E "sistema|instru"`. Se a pasta não existir, leia os scripts com a ferramenta de projeto (`project_read`) e salve-os em `/tmp`. O arquivo do timbrado nunca deve ser lido para dentro do chat (veja o 04).

## FLUXO RESUMIDO

1. Indexar os autos (`analisar_processo.py`) e ler as peças relevantes.
2. Montar a ficha do processo (vai no chat).
3. Decidir a providência (02).
4. Antes da redação, releia a orientação, as regras aprendidas, as preferências do 07 e o trecho aplicável do modelo, no contexto já lido.
5. Redigir no estilo do escritório (03), usando o modelo ou a peça de referência mais parecida.
6. Gerar DOCX + PDF timbrado (04).
7. Conferir (05) e ver a prévia do PDF.
8. Entregar os arquivos e o relatório no chat.
