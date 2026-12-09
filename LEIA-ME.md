# Viajud (versão servidor)

App web do escritório, instalado na VPS. Ele entra sozinho no Projudi e no eproc (TJPR) com CPF, senha e o código 2FA, lê as intimações pendentes, exporta o processo completo pelo próprio sistema do tribunal nos processos que você escolher, analisa com o provedor de IA escolhido pela equipe, calcula o débito quando for o caso e gera a peça em PDF e DOCX com o timbrado, pronta para baixar.

- **Fila por sistema:** no menu **Intimações**, escolha Projudi (Mesa do Advogado › Intimações, nas situações Aguardando ciência e Aguardando cumprimento) e eproc (Painel do Advogado › Citações/Intimações, nas situações Pendentes de citação/intimação e Com prazo em aberto), com os mesmos dados da lista de cada sistema. A lista do aplicativo reproduz a do tribunal: o que está visível no Projudi ou no eproc aparece aqui, e o processo sai da lista quando sai do tribunal (na próxima atualização). A intimação que já tem protocolo no tribunal pelo app (petição protocolada ou prazo renunciado, no Projudi ou no eproc) sai da lista na hora, sem esperar a atualização; o histórico continua na página do processo. Não há arquivamento interno.
- **Manual:** você seleciona um, vários ou todos os processos e manda "Gerar peças" ou "Só baixar os autos". Não há agendamento.
- **Página do processo:** cada processo abre numa página própria, com abas (Análise, Peça, Intimações e Autos) e a peça em PDF visível ao lado do ajuste.
- **Bloqueio:** quando alguém começa a trabalhar num processo, ele fica com essa pessoa até ela liberar. Os outros usuários veem quem está com ele e não conseguem alterá-lo.
- **Cálculo próprio:** correção pelo IPCA-15 (IBGE), juros pela Selic até 29/08/2024 (Tema 1.368/STJ) e pela taxa legal desde 30/08/2024 (Lei 14.905/2024; Res. CMN 5.171/2024). Os índices são baixados e atualizados sozinhos (Banco Central e IBGE).
- **Aprendizado:** as regras são redigidas pela IA. Na tela Aprendizado, escreva em **Texto da nova regra** o que deseja, com as suas palavras, e use **Gerar nova regra**: o provedor de IA em uso interpreta o pedido, confere com as instruções do escritório e com as regras ativas, redige o texto completo e detalhado (uma regra por assunto) e escolhe o escopo, criando um novo se nenhum servir. Só o texto redigido pela IA é cadastrado; se ele superar uma regra ativa, a antiga é desativada (continua na lista, riscada). O mesmo vale na página do processo: em **Ajustar a peça**, a opção "Usar também nas próximas peças" faz a IA redigir a regra a partir do ajuste depois da nova versão, e **Gerar nova regra** transforma a regra sugerida pela análise. O escopo não é escolhido à mão. A geração é uma consulta à IA e pode levar alguns minutos.

- **Chat de IA (página inicial e aba Chat do processo):** converse sobre o escritório ou sobre um processo com a mesma IA e as mesmas instruções da geração das peças, cite processos com `@`, consulte os andamentos no tribunal e gere a peça pela conversa. Detalhes em [Chat de IA](#chat-de-ia).

## Segurança e regras de coleta

- O processo é aberto sempre pelo link do número. O índice de movimentos e documentos é lido pelo "Navegar" (Projudi) e pela página do processo (eproc).
- **Coleta do processo completo (padrão).** O app usa a exportação do próprio sistema e recebe todos os documentos e movimentações de uma vez:
  - **Projudi:** **Exportar Processo ▼ › Tudo**. O Projudi gera o PDF numa tarefa assíncrona, e o servidor baixa o arquivo do serviço de exportação do TJPR. A tarefa sai da lista de tarefas do advogado depois do download.
  - **eproc:** **Download Completo**. O eproc agenda a geração e avisa por e-mail o endereço cadastrado no eproc. O arquivo fica disponível por 72 horas e é reaproveitado enquanto cobrir o último evento e todos os documentos, sem gerar de novo nem enviar outro e-mail.
  - **Separação:** o PDF é separado por documento pelo rodapé que o tribunal imprime em cada página, o que mantém a citação "mov. 12.3" e "evento 5, DESPADEC1". Documentos que a exportação não trouxer são lidos um a um.
  - **Falha:** se a exportação falhar, a coleta volta sozinha à leitura documento a documento e registra o aviso no processo.
- **O que vai para a IA.** Todos os documentos ficam no servidor, em `documentos/`. Seguem na íntegra os prioritários:
  - tudo desde o penúltimo ato decisório;
  - o resultado mais recente de cada pesquisa (SISBAJUD, RENAJUD, INFOJUD, PREVJUD etc.);
  - inicial, título e cálculo da inicial;
  - sentença ou acórdão;
  - termo do acordo homologado;
  - defesa da parte contrária;
  - cálculo mais recente;
  - documentos citados nos atos.

  Os demais aparecem no pacote com o caminho do texto. O Claude pode abri-los.
- **Documentos escaneados (OCR).** Páginas com imagem e sem texto além do carimbo do tribunal são lidas pelo tesseract, em português:
  - entram ARs, procurações e pesquisas em imagem (INFOJUD, RENAJUD, SIEL, COPEL etc.);
  - o texto entra no arquivo do documento, identificado como "obtido por OCR", e pode ter erros de leitura;
  - os documentos mais recentes são lidos primeiro, até o limite de páginas por coleta;
  - leva cerca de 1 segundo por página, com 3 páginas em paralelo;
  - quando um documento lido por OCR vai na íntegra, a imagem também segue para o Codex e a OpenAI, para conferir marcas e carimbos.
- Durante a coleta, a guarda do navegador bloqueia ações de ciência e de protocolo. Na exportação, só passam os endereços de exportação e download de cada sistema. O botão **Assinar e protocolar no Projudi** fica no alto da página do processo e na barra de ações dos processos selecionados na lista.
- CAPTCHA nunca é resolvido automaticamente. Se o sistema pedir CAPTCHA ou a liberação do dispositivo, o login para e você conclui em Configurações › **Ver a tela do tribunal**. Depois disso o login volta a ser automático.
- Se um login for recusado (senha, código, conta bloqueada, CAPTCHA ou liberação do dispositivo), o app para e não tenta de novo sozinho, nem depois de reiniciar o serviço, para não bloquear a conta. O cartão do tribunal em Configurações mostra **Login parado: precisa de atenção** com o motivo. Corrija os dados e use **Testar login**, ou conclua o acesso em **Ver a tela do tribunal**: a partir daí o login volta a ser automático. O app nunca reenvia a senha mais de duas vezes no mesmo login.
- O código do autenticador recusado uma vez é repetido com o código seguinte antes de ser tratado como recusa. Se o relógio do servidor estiver adiantado ou atrasado em relação ao tribunal, o código é gerado pelo relógio do tribunal (o cartão do tribunal avisa a diferença).
- Falhas passageiras (tribunal fora do ar ou em manutenção, lentidão, rede) não suspendem o login. Com o tribunal em manutenção, o app não digita a senha. Uma tela diferente da esperada faz o app recomeçar do zero, numa tela limpa e depois num navegador novo. Se a tela desconhecida se repetir, ele espera 10 minutos, depois 30 minutos, depois 2 horas, e então para de tentar sozinho.
- Senhas, chaves TOTP e o token do Claude ficam criptografados no servidor. Acesso só por HTTPS e com login.

## Requisitos

- VPS Linux (Ubuntu 22.04/24.04 ou Debian 12), com 4 GB de RAM ou mais (8 GB recomendados) e acesso root por SSH.
- Um domínio apontando para o IP da VPS. Serve o nome que a Hostinger dá à VPS (algo como `srv123456.hstgr.cloud`, no painel da VPS). Sem domínio também funciona, pelo IP, com um alerta de certificado no navegador.
- Portas 80 e 443 liberadas (no firewall da Hostinger, se estiver ativo).
- Um acesso para análise por IA. As opções são Codex com uma conta ChatGPT habilitada, OpenAI API com chave de projeto e Claude por assinatura ou API Anthropic.

## Instalação (uma vez)

0. **Gere o pacote** (no computador com o código-fonte, Windows):
   ```
   powershell -ExecutionPolicy Bypass -File construir\empacotar_vps.ps1
   ```
   Sai `saida\Viajud VPS.zip`, com a pasta `viajud-web/` (app, web, motor, assinador, testes e os scripts `instalar.sh`, `atualizar.sh` e `backup.sh`). O script grava os `.sh` com fim de linha LF e os caminhos do zip com `/`, como o Linux espera.
1. **Envie o arquivo para a VPS.** No PowerShell do seu computador, na pasta onde está o zip:
   ```
   scp "Viajud VPS.zip" root@IP-DA-VPS:/root/
   ```
2. **Entre na VPS e instale:**
   ```
   ssh root@IP-DA-VPS
   apt-get update && apt-get install -y unzip
   unzip -o "Viajud VPS.zip" -d /root
   cd /root/viajud-web
   sudo bash instalar.sh srv123456.hstgr.cloud
   ```
   Troque `srv123456.hstgr.cloud` pelo seu domínio (o DNS precisa apontar para a VPS antes, para o certificado sair). A instalação leva de 5 a 10 minutos e faz tudo sozinha:
   - pacotes do Ubuntu: Python 3, LibreOffice Writer (sem interface), Tesseract com português, Poppler, Java 17 e as fontes Liberation (métricas iguais às da Arial usada nas peças);
   - usuário de sistema `viajud`, código em `/opt/viajud/app`, ambiente Python em `/opt/viajud/venv` e Chromium do Playwright em `/opt/viajud/navegadores`;
   - Assinador do TJPR baixado do portal e conferido por SHA-256, com o adaptador `AssinarProjudi` compilado (`/opt/viajud/assinador-tjpr`);
   - Claude Code CLI (no perfil do serviço) e Codex CLI (pelo npm). Use `--sem-clis` para pular;
   - serviço `viajud` (systemd, só em `127.0.0.1:8765`, reinicia sozinho em caso de falha e ao religar a VPS);
   - HTTPS automático pelo Caddy, com o certificado do Let's Encrypt renovado sozinho. Com `--sem-https`, o Caddy não é instalado e o app fica só em `127.0.0.1:8765`, para usar atrás de outro proxy (Nginx, por exemplo, com `proxy_read_timeout` alto e os cabeçalhos `X-Forwarded-For`/`X-Forwarded-Proto`);
   - 2 GB de swap, se a VPS tiver menos de 7 GB de RAM e nenhum swap; libera as portas 80 e 443 no `ufw`, se ele estiver ativo.

   Sem domínio: `sudo bash instalar.sh 203.0.113.10` (ou só `sudo bash instalar.sh`, que usa o IP público). O HTTPS usa um certificado próprio e o navegador mostra um alerta, que é preciso aceitar uma vez.
3. **Abra o endereço** mostrado no fim (ex.: `https://srv123456.hstgr.cloud`) e crie o primeiro usuário. Ele é o administrador e cadastra os demais em **Configurações › Equipe › Novo usuário** (senha com no mínimo 6 caracteres).

O instalador pode ser rodado de novo quantas vezes for preciso: confere o que já está instalado e nunca apaga os dados. Para trocar o domínio, rode `sudo bash instalar.sh novo.dominio.com.br`.

## Configuração

### Projudi e eproc (Configurações)

Para cada sistema, informe **CPF**, **senha** e a **chave do autenticador (2FA)**. Depois clique em **Testar login**. No Projudi, a opção "Trazer também as intimações enviadas à sociedade de advogados" fica no mesmo quadro. O endereço de login só precisa ser mudado em casos raros (fica em "Endereço de login diferente do padrão").

A chave TOTP é o segredo que o aplicativo autenticador usa para gerar os códigos de 6 dígitos. Com ela, o servidor gera o código sozinho. Como obter:

- Ao ativar (ou reativar) a autenticação em dois fatores no Projudi ou no eproc, o sistema mostra um QR code e, em geral, a opção de ver a chave em texto ("não consegue ler o código?"). Copie esse texto e cole no campo. Também serve o endereço completo `otpauth://...` lido do QR code.
- Cadastre a mesma chave no celular. Os dois passam a gerar os mesmos códigos.
- Se o 2FA já está ativo e você não tem a chave em texto, recadastre o autenticador no próprio sistema para obtê-la. Aplicativos como 2FAS e Aegis também mostram a chave das contas já cadastradas.

O primeiro login pode pedir CAPTCHA ou a liberação do novo dispositivo, principalmente no eproc. Nesse caso, use **Ver a tela do tribunal**: a imagem é a tela do Chromium do servidor; clique nela para clicar na página, digite pela caixa de texto e use os botões Enter/Tab. Para o código 2FA, o botão "Mostrar o código 2FA do momento" (só para administradores) exibe o código atual.

### Sessão e atualização das intimações

- **Sessão aberta o máximo possível.** Depois do login, o navegador do servidor fica aberto. Se ficar 10 minutos parado, ele volta ao início no próprio tribunal (menu Início no Projudi, a lista do painel no eproc), o que renova a sessão e confere se ela continua viva. Se a sessão tiver caído, o login é refeito na hora, com senha e código. O cartão do tribunal mostra **Conectado · sessão confirmada** com o horário.
- **Dispositivo confiável.** No login, o app marca as caixas que o tribunal oferece para manter a sessão e dispensar o código neste navegador, como **Mantenha-me conectado** e, no eproc, **Não usar o 2FA neste dispositivo e navegador**. Elas ficam no perfil do navegador do servidor, então o tribunal deixa de pedir o código a cada login (enquanto ele aceitar o dispositivo).
- **Fila de cada tribunal.** O que alguém está esperando na tela passa na frente das leituras longas de lista e de autos: protocolo, renúncia, a consulta do evento no protocolo do eproc, a consulta pedida no chat e o **Testar login**. A consulta do evento no eproc abre o processo pelo link da última leitura da lista, sem reler as listas do tribunal.
- **Desempenho.** Cada operação do navegador (lista, autos, protocolo, consultas) fica registrada em `diagnostico/desempenho.jsonl`, com a duração, a espera na fila do tribunal e o tempo de carregamento das páginas (as últimas 2000).
- **Sessão que cai no meio do trabalho.** Uma leitura (lista ou autos) que encontra a sessão caída refaz o login e é repetida uma vez. Protocolo e renúncia nunca são repetidos sozinhos.
- **Reinício do serviço.** Os cookies da sessão ficam guardados, criptografados, e voltam quando o navegador reabre (reinício do serviço, ou a reabertura do Chromium a cada 8 horas para liberar memória). Se o tribunal ainda mantiver a sessão, não há novo login.
- **Atualização das intimações só a pedido, um tribunal de cada vez.** A lista de um tribunal só é relida no tribunal quando alguém pede: o botão **Atualizar lista** na página do tribunal, ou **Atualizar a lista** no clique direito do item dele no painel. Só aquele tribunal é lido; os outros ficam como estão até alguém pedir a atualização de cada um. Não há atualização automática (nem de tempos em tempos, nem ao abrir, voltar ou fechar o Viajud) nem atualização de todos os tribunais ao mesmo tempo. Abrir a página de um tribunal mostra a última lista lida, sem ir ao tribunal.

### Peticionar no eproc

Em **Intimações › eproc**, use **Protocolar** na linha de uma peça pronta, **Protocolar no eproc** no alto da página do processo ou a seleção em lote. Confira a versão da peça, escolha o evento e marque apenas os prazos que deseja encerrar. Você pode deixar todos desmarcados quando o evento admitir. Se a intimação ainda estiver **pendente de citação/intimação** (sem ciência), a conferência avisa, e ao peticionar o sistema primeiro usa **Abrir Prazo** na lista de pendentes do eproc, marcando só aquele processo. Depois confere no eproc que o processo passou para **com prazo em aberto** e então protocola a petição. A abertura dá início ao prazo. Se o eproc responder que não há prazo apto para abertura (intimações pelo DJEN, cujo prazo abre sozinho depois da publicação), a petição é protocolada mesmo assim, sem abrir o prazo (o ato antes do início do prazo é tempestivo, CPC, art. 218, § 4º); o prazo só é encerrado se o eproc o mostrar no formulário. Se a página do eproc não tiver o **Abrir Prazo**, nada é protocolado. A ciência e a passagem para prazo em aberto não mudam a peça gerada.

Abra o PDF para revisá-lo e confira o tipo e o sigilo de cada documento. Em **Adicionar outros documentos (PDF)**, inclua arquivos do computador: eles seguem junto com a petição sempre com o tipo **OUTROS**, e a descrição digitada (obrigatória) vai no campo de descrição do eproc. **Peticionar no eproc** autoriza o envio pela sessão do advogado. O eproc identifica o ato pelo login e aceita os PDFs sem assinatura prévia ou certificado digital.

Se um PDF já estiver na seleção do eproc, o aplicativo confere seu conteúdo e reaproveita o arquivo quando ele corresponde ao envio. Se a seleção contiver uma versão anterior da peça, confira as versões indicadas e marque **Substituir o PDF** para autorizar a troca ao peticionar.

O aplicativo registra o número do evento nos autos. Se o tribunal perder a conexão depois do envio final, o processo fica em **Conferir protocolo**. Abra os autos e registre o número do evento da petição ou confirme que a movimentação não ocorreu.

### Renunciar prazo no eproc

**Renunciar prazo** fica disponível após a análise de uma intimação do eproc de primeiro grau, com ou sem peça. Sem peça, é o botão em destaque na linha; com peça pronta, fica em **Mais ações** (na lista e na página do processo). O eproc não tem um botão próprio: a renúncia é o evento **Renúncia ao Prazo** do formulário Movimentar/Peticionar, lançado sem documentos. Um pedido encerra de uma vez **todos os prazos do processo** que estão na lista do eproc (com várias intimações, o botão se chama **Renunciar prazos**).

A confirmação mostra cada prazo (evento, data de envio e fim do prazo). Quando a análise indica decisão pendente do cliente, ou não registra se há pendência numa análise sem peça, é preciso marcar **Conferi essa pendência** antes de confirmar. Se a intimação ainda estiver pendente de citação/intimação, o aplicativo primeiro usa **Abrir Prazo**, como no protocolo, e depois lança a renúncia; se o eproc não deixar abrir (intimação pelo DJEN), o aplicativo usa o evento **Ciência, com Renúncia ao Prazo**, que dá a ciência e renuncia num ato só. Se o formulário do eproc não mostrar o prazo dessa intimação, nada é enviado (a página fica no diagnóstico) e dá para tentar de novo depois que o prazo abrir.

O aplicativo escolhe o evento de renúncia na lista que o próprio eproc oferece no processo (o **Ciência, com Renúncia ao Prazo** só no caso do DJEN), marca os prazos, confere que não há PDF pendente na seleção de documentos do eproc (ele seguiria junto com a renúncia) e só então envia. O número do evento nos autos aparece no histórico do processo como **prazo renunciado**, e o processo sai da lista na hora. A peça gerada continua disponível para consulta, mas não pode mais ser protocolada por esta intimação. Se a conexão cair depois do envio, o processo fica em **Conferir renúncia**: abra os autos e registre o número do evento ou confirme que a renúncia não entrou.

### Chat de IA

O **Chat** é a página inicial do Viajud: uma conversa sobre o escritório inteiro. Na página do processo, a aba **Chat** abre uma conversa sobre aquele processo. Ela usa o Claude Code do servidor, com a mesma conta, o mesmo modelo, o mesmo nível de inteligência e as mesmas instruções do escritório da geração das peças. O chat exige o Claude configurado em Configurações, mesmo que a equipe gere as peças com o Codex ou a OpenAI.

- **O que a IA lê:** os autos baixados (o pacote e os documentos), a análise e a peça atual, os dados da lista de intimações e o cálculo próprio do Viajud. Se a peça já foi gerada pelo Claude e os autos não mudaram, a conversa parte da própria sessão que gerou a peça.
- **Arquivos:** envie PDF, imagem (PNG, JPG, WEBP), texto ou documento (DOCX, DOC, ODT, RTF), até 25 MB e 10 por mensagem, pelo clipe ou arrastando para a conversa. O texto é extraído no servidor, com OCR nas páginas escaneadas.
- **Gerar a peça pelo chat:** peça a peça na conversa e a geração começa na hora. A IA não escreve a peça na conversa: ela resume a conversa numa orientação, escolhe os arquivos enviados que vão para a peça, e a geração é a mesma do botão das intimações (instruções, matriz, modelos, regras aprendidas, cálculo, timbrado e conferências). A primeira peça vai como orientação; com peça pronta, vai como ajuste de uma nova versão. O bloqueio do processo vale como no botão: se o processo estiver com outra pessoa, o cartão diz por que a geração não começou.
- **Peça na conversa:** a resposta traz primeiro o relatório curto da peça (providência e prazo, teses, pedidos e o que conferir) e, por último, o cartão da peça, numa linha. O cartão acompanha a geração e, pronta a versão, entrega o PDF e o DOCX. Clicar no cartão abre a peça no visualizador do Viajud, numa janela sobre a conversa (no celular, ajustada à largura da tela); o botão **Word** baixa o DOCX e o botão **Protocolar** abre a mesma conferência do protocolo do cabeçalho do processo (aparece só para a versão atual, quando o protocolo é possível).
- **Próximos passos:** acima da caixa de mensagem ficam as sugestões da situação. Depois de uma resposta, são os próximos passos que a IA sugere para aquele ponto da conversa (por exemplo, "Baixar os autos do @0005555-11.2025.8.16.0001 e analisar junto" quando a resposta cita um processo relacionado ainda não lido). Sem elas, as do processo (baixar os autos, gerar ou revisar a peça) ou as do dia (prazos, intimações novas, prontas para protocolar). Um `@número` de processo do Viajud digitado na mensagem vira menção.
- **Ensinar ao Viajud:** diga "a partir de agora…" ou "sempre que…" e a IA propõe a regra num cartão. Ela só entra no Aprendizado, e passa a valer para as próximas peças, quando você clica em **Salvar**.
- **Respostas curtas:** a IA começa pela resposta, em tópicos curtos (por padrão, cerca de 150 palavras), e aprofunda só quando você pede uma análise completa. Tabelas só para comparar vários itens. O texto do chat tem o mesmo tamanho do resto do app. **Copiar**, embaixo da resposta (aparece ao passar o mouse), copia o texto com a formatação, para colar no Word ou no e-mail.
- **Arquivos enviados para a peça** ficam na pasta do processo, em `escritorio/`, e entram em todas as gerações seguintes daquele processo, identificados como documentos do escritório (não como movimentos dos autos).
- **Chat geral (página inicial):** sem conversa aberta, a página mostra só a saudação, a caixa de mensagem e as sugestões do dia (o resumo do dia vem pela sugestão **Resumo do dia**, respondido pela IA). A IA lista as intimações com filtros (novas, prazo, sem peça, aguardando cliente, prontas, em andamento), busca no escritório e abre qualquer processo. As conversas recentes ficam no menu, em **Chat**; **Todas as conversas** lista também as dos processos, com busca, **Renomear** e **Apagar**.
- **`@`:** digite `@` e o começo do número, do nome da parte ou do juízo para citar um processo, ou o nome de um sistema cadastrado (Projudi, eproc). A menção vira um link para o item, e a IA recebe os dados dele e acesso aos autos baixados. No chat geral, a peça só é gerada para um processo citado com `@`.
- **Busca:** índice de texto (SQLite FTS5) com o número do processo (com ou sem máscara), as partes, o juízo, as intimações, a análise e o texto dos documentos coletados, sem diferença de acento e de maiúsculas. O índice se atualiza sozinho: na partida do serviço e antes de cada busca, só os processos que mudaram são reindexados.
- **Consulta ao tribunal:** peça, por exemplo, "veja no Projudi se saiu algo novo no processo X". A IA lê os andamentos atuais pela conta do escritório (a capa e os eventos, sem baixar documentos) e aponta os eventos novos desde a última coleta. A consulta entra na fila do navegador do tribunal, abaixo do protocolo e da renúncia, com a mesma guarda da coleta, que bloqueia os endereços de ciência, de protocolo e de renúncia: não há efeito no tribunal e nada é gravado no processo. Limites: 30 consultas por hora por sistema (`chat_consultas_hora`), nada roda com o login suspenso ou sem cadastro, e cada consulta espera até 5 minutos. Cada consulta fica registrada (quem, processo, quando, resultado). Processo que não está no Viajud: só no eproc, pela pesquisa rápida pelo número. Para ler os documentos, a IA pode pôr o processo na fila para baixar os autos (o mesmo **Só baixar os autos**), exceto quando ele tem peça pronta para a intimação atual.
- **Limites:** o chat não protocola, não dá ciência e não renuncia. As ferramentas da IA só leem.
- **Privacidade:** cada conversa só aparece para quem a criou. **Apagar esta conversa** remove as mensagens e os arquivos enviados.
- **iPhone:** o app tem a aba **Chat** como primeira aba, com a conversa em tempo real, `@`, anexos (fotos, arquivos e documento escaneado pela câmera) e ditado por voz; as tabelas das respostas aparecem como lista e os próximos passos sugeridos pela IA ficam embaixo da última resposta. O menu, as conversas, as intimações e o perfil ficam num painel lateral, aberto pelo botão no alto da tela (como no app do Claude), que continua acessível com o teclado aberto. O áudio é transcrito no próprio iPhone (reconhecimento de fala da Apple, sem enviar o áudio a servidor algum); o texto aparece no campo para conferir antes de enviar. O ditado existe só no app do iPhone.
- **Escolha automática do modelo:** a equipe não escolhe nem vê o modelo. A cada pedido, o Viajud estima a dificuldade e usa o modelo do Claude de melhor custo-benefício, com o nível de raciocínio adequado:

  | Nível | Modelo | Quando |
  |---|---|---|
  | Rápido | Claude Haiku 5.5 | consultas e listas (prazos, intimações novas, status, busca, consulta ao tribunal), agradecimentos, classificações internas |
  | Padrão | Claude Sonnet 5.5 | perguntas sobre o caso, pedido de peça, regras do Aprendizado, peças simples e comuns |
  | Avançado | Claude Opus 5.5 | análise jurídica (riscos, teses, estratégia, comparação), arquivos longos, peças complexas (contestação, réplica, recursos, sentença), autos grandes |
  | Máximo | Claude Fable 5.2 | só quando o avançado falha |

  Peças nunca usam o nível rápido. Se a resposta falha na conferência (JSON fora do formato, peça incompleta, erro do modelo), a tarefa é refeita uma vez no nível de cima; falta de crédito e tempo esgotado não sobem de modelo. Numa conversa com o cache ainda válido, o chat não desce de modelo (trocar de modelo relê a conversa inteira sem cache); só baixa o nível de raciocínio, que mantém o cache, e o chat usa o cache de 1 hora. Cada chamada fica registrada com o modelo, o custo estimado e o tempo (`uso_ia`); em **Configurações › IA**, o administrador vê o total dos últimos 30 dias e pode desligar a escolha automática para usar um modelo fixo. Para conferir a qualidade e o custo de cada nível com o Claude de verdade, rode `testes/avaliar_modelos.py --real --juiz` (gasta créditos; veja o cabeçalho do arquivo).
- **Servidor:** no máximo 2 respostas ao mesmo tempo e 10 minutos por resposta (`chat_simultaneos` e `chat_timeout_min` na configuração). A resposta continua se a página for fechada ou a conexão cair. Ao voltar, a conversa mostra o que chegou. **Parar** interrompe a resposta. Se o serviço reiniciar no meio de uma resposta, ela se perde e a pergunta precisa ser enviada de novo.

### Certificado e protocolo no Projudi

Em **Configurações › Projudi › Certificado digital do Projudi**, o administrador envia o arquivo A1 `.pfx` e informa a senha. O certificado fica disponível para a equipe. O servidor guarda o arquivo e a senha criptografados. Para renovar o certificado, selecione o novo arquivo e use **Substituir certificado**.

Abra o processo na fila do Projudi e confira a versão da petição, o demonstrativo de cálculo, quando houver, e o **Tipo de documento** sugerido. Clique em **Assinar e protocolar no Projudi**. O aplicativo assina os PDFs com o Assinador TJPR para advogados. Quando a peça abrange duas intimações, confirma a ciência, volta aos autos e usa o botão **Cumprir prazo**. Confere o processo, a parte intimada e a data de postagem de cada linha antes de selecionar as duas e enviar os documentos em um único movimento. O número retornado pelo tribunal aparece na página do processo e na fila com o selo **Intimação cumprida**. O histórico preserva o recibo quando chega outra intimação no mesmo processo.

Na confirmação, **Adicionar outros documentos (PDF)** inclui arquivos do computador em cada processo. Cada um precisa de uma descrição. Ele é assinado com o certificado da equipe junto com a peça e incluído no Projudi num envio à parte, com o tipo do arquivo **Outros** e a descrição digitada, que também dá o nome ao arquivo no tribunal. Se o Projudi não oferecer o tipo **Outros**, nada é concluído e a página fica no diagnóstico. O anexo fica guardado no servidor até o protocolo (ou por 3 dias).

Para protocolar em lote, selecione os processos na lista do Projudi e clique em **Assinar e protocolar** na barra de seleção. Confira os PDFs e o tipo de documento de cada processo. Ao lado do tipo fica **Pedido de urgência?**, como no Projudi (envolve pedido de tutela, liminar, arrestos etc.). A caixa vem sempre desmarcada: marque-a só na petição que deve seguir como urgente. O aplicativo marca o mesmo campo no formulário do tribunal antes de **Concluir movimento** e não conclui o envio se não o encontrar. A página do processo indica o protocolo enviado com pedido de urgência. Uma única confirmação coloca as peças aptas na fila. A tela informa o motivo de cada exclusão, e o recibo de cada envio aparece na respectiva linha.

**Renunciar prazo** fica disponível após a análise de uma intimação do Projudi, com ou sem peça, quando a análise não depende de decisão do cliente. A Mesa mostra uma linha por intimação. Quando **Protocolar** estiver em destaque, encontre a renúncia em **Mais ações**. Na página do processo, a ação fica no cabeçalho ou em **Mais ações**. Com várias intimações, use **Renunciar este prazo** na aba **Intimações**.

Confira o número do processo, o ato, a postagem e o destinatário. **Confirmar renúncia deste prazo** autoriza abrir a intimação e encerrar o prazo dela no Projudi. Se outras intimações do processo ainda aguardam ciência, a confirmação avisa que o Projudi pode dar ciência delas também. O aplicativo abre **Ver Intimação**, confere o ato, aciona **Renunciar Prazo** e registra o protocolo. Quando o quadro de pendências mostra linhas iguais, como três alvarás expedidos no mesmo dia, o aplicativo abre cada linha até encontrar o ato escolhido. A renúncia é feita uma intimação por vez, e o protocolo aparece na linha da intimação e no histórico do processo.

Após a renúncia, a intimação sai da lista do aplicativo na hora (e o Projudi também a tira da lista dele); o processo sai inteiro quando todos os prazos dele foram renunciados. As demais continuam com a mesma análise, e a peça gerada fica disponível para consulta. Para protocolar a peça pelos prazos restantes, atualize a lista e gere uma nova versão baixando os autos.

Se aparecer **Conferir renúncia**, consulte o movimento no Projudi. A aba **Intimações** da página do processo permite registrar o número do protocolo (basta digitá-lo) ou indicar que o tribunal não registrou a renúncia antes de uma nova tentativa.

Se a conexão cair após **Concluir movimento**, abra o processo no Projudi e confira se o movimento foi registrado. A aba **Intimações** da página do processo permite registrar o número do protocolo ou liberar outra tentativa após verificar que o movimento não ocorreu.

Se o app chegou a abrir a intimação (ciência) e o protocolo ou a renúncia falharam depois, o processo ganha o aviso **Prazo correndo**: no Projudi ele aparece em **Aguardando cumprimento**, entra no filtro **A conferir** e o app pede confirmação antes de liberá-lo.

Os scripts de instalação e atualização instalam o adaptador Java e verificam o SHA-256 da distribuição do TJPR. [Assinador para advogados na página de softwares do Projudi](https://projudi.tjpr.jus.br/projudi/softwaresRequeridos.jsp).

### Inteligência artificial

Em **Configurações › Inteligência artificial**, o administrador conecta os provedores da equipe. O indicador **Em uso** mostra quem recebe os documentos das próximas análises. O provedor inicial é o Claude.

- **Codex CLI**. Clique em **Gerar código de dispositivo** e depois em **Abrir página da OpenAI**. Entre na conta do ChatGPT e informe o código mostrado no aplicativo. A aba mostra **Conta conectada** ao concluir. Se a conta exigir, habilite o login por código de dispositivo nas configurações de segurança do ChatGPT ou peça a liberação ao administrador do workspace. Deixe o modelo em branco para usar o padrão da conta. [Autenticação do Codex](https://developers.openai.com/codex/auth/).
- **OpenAI API**. Cole a chave do projeto, confira o modelo e clique em **Salvar conexão**. A API cobra o uso no projeto associado à chave. Você pode substituir ou remover a chave nessa mesma aba. [Chaves da OpenAI](https://platform.openai.com/api-keys).
- **Claude**. Para usar a assinatura, clique em **Conectar com o Claude**, entre na conta na página que abre, autorize e cole de volta o código exibido. Para usar a API Anthropic, selecione essa forma de acesso e cole a chave. Escolha o modelo e clique em **Salvar configuração**.

Em qualquer aba, **Testar conexão** faz uma chamada curta ao provedor. Clique em **Usar nas análises** para aplicar sua escolha à equipe. O Codex CLI guarda a sessão no perfil privado do serviço. A OpenAI API guarda a chave criptografada no banco do aplicativo.

### Geração e cálculo

Ficam à vista: demonstrativo de cálculo, pesquisa na internet, índice padrão, correção monetária e leitura dos escaneados. As demais opções estão em **Opções avançadas**:

- **Tempo máximo de cada análise**. O padrão é 25 minutos.
- **Pesquisa na internet durante a análise**. Ative para permitir pesquisa em fontes oficiais durante as análises.
- **Como baixar os autos:** "Processo completo, gerado pelo tribunal" (padrão) ou "Documento a documento".
- **Documentos enviados por inteiro à IA:** limita quantos documentos seguem na íntegra para a IA (até 40). Na leitura documento a documento, é o número de documentos baixados (tudo a partir do último ato decisório, até 4 atos decisórios anteriores e as peças-chave: inicial, sentença, acordo, cálculos, defesa).
- **Limite de texto enviado por inteiro à IA:** padrão 200.000 caracteres. Os documentos que passarem do limite ficam em arquivo, listados no pacote.
- **OCR:** "Ler documentos escaneados" (ligado por padrão) e "Páginas escaneadas lidas por processo" (padrão 300). A instalação e a atualização instalam o `tesseract-ocr` com o idioma português.
- **Análises ao mesmo tempo:** padrão 2. Vale depois de reiniciar o serviço. Os números dessas opções são conferidos ao salvar.
- **Demonstrativo de cálculo:** no fim da peça e em arquivo próprio (padrão), só no fim da peça ou só em arquivo próprio. Sempre sai sem o cabeçalho e o rodapé do timbrado: no fim da peça, começa numa página nova sem eles.

### Equipe e Meu perfil

A página **Configurações** reúne só as configurações do escritório. As seções ficam na barra lateral secundária da própria página: **Tribunais** (um bloco compacto por tribunal, com a situação do acesso), **Inteligência artificial**, **Geração e cálculo** e, para o administrador, **Equipe**. Como a página tem a largura da coluna do chat, essa barra fica numa linha acima do conteúdo. Os dados de cada pessoa ficam em **Meu perfil**, no menu com o nome dela, à direita do cabeçalho.

- **Meu perfil** (todos): nome, usuário de acesso e senha. Para trocar a senha, informe a atual e a nova (mínimo de 6 caracteres); o botão com o olho mostra o que foi digitado. Ao trocar a senha, as sessões abertas em outros aparelhos são encerradas. **Sair dos outros aparelhos** faz o mesmo sem trocar a senha (útil quando alguém entrou num computador e não clicou em Sair).
- **Equipe** (administrador): lista compacta com nome, usuário, função, situação e último acesso. **Novo usuário** e **Editar** abrem a mesma janela (nome, usuário e função); a senha inicial só é pedida no cadastro. **Mais ações** oferece **Redefinir senha** (a pessoa sai dos aparelhos conectados e entra com a senha nova), **Desativar acesso** / **Reativar acesso** e **Excluir**.
- **Desativar × excluir:** desativar bloqueia a entrada na hora, encerra as sessões e devolve à equipe os processos reservados, mas mantém o nome nas peças, protocolos e renúncias já registrados; o acesso pode ser reativado. **Excluir** só aparece para quem ainda não tem peça, protocolo ou renúncia registrados (por exemplo, um cadastro feito por engano).
- O administrador não pode desativar, excluir ou tirar a função de administrador da própria conta; na linha dele, a Equipe leva a Meu perfil. Assim, sempre resta um administrador ativo.

## Uso diário

Abaixo do número de cada processo ficam a classe (no Projudi, enquanto os autos não foram baixados, a parte) e o juízo por extenso com a UF, como em “Execução de Título Extrajudicial” e “3º Juizado Especial Cível, Criminal e da Fazenda Pública de Cascavel/PR”. Textos em maiúsculas aparecem só com a inicial de cada palavra em maiúscula (menos da, de, dos, e…). A lista do eproc traz só o código do juízo (CAS17VJ01): o nome vem da capa dos autos baixados e vale também para os outros processos do mesmo juízo; até lá, aparece o código. Os dados guardados das intimações não mudam.

Clique no número do processo (ou em qualquer ponto da linha) para abrir a **página do processo**. Com Ctrl (ou o botão do meio do mouse), ela abre em outra aba do navegador. A página não tem botão de voltar: o voltar do navegador (ou Alt + ←) e o item da lista no painel devolvem à lista na mesma posição, com a pesquisa e os filtros mantidos.

Na lista, cada linha começa pelo cadeado, seguido do próximo passo em destaque (**Gerar peça**, **Protocolar**, **Renunciar prazo**, **Conferir**, **Ver peça** ou **Cancelar**) e do menu **Mais ações** com o restante: gerar de novo, só baixar os autos, baixar arquivos, copiar a mensagem para o cliente. O cadeado aberto indica processo livre: um clique o reserva para você. Fechado, o processo está com você, e um clique o libera para a equipe. O mesmo cadeado fica no alto da página do processo. Percorra as opções com as setas e use Esc para fechar. A coluna **Responsável** mostra com quem está o processo. As situações sem nenhum processo ficam ocultas nos filtros. No celular, a pesquisa e os filtros ficam sempre visíveis; depois de marcar processos, use **Ações em lote** na parte inferior da tela.

1. **Intimações**: escolha o tribunal no menu Intimações (no TJPR, Projudi ou Eproc) e use **Atualizar lista** para ler a lista no tribunal. Só aquele tribunal é atualizado (ver "Sessão e atualização das intimações").
   No Projudi, como na Mesa do Advogado, a **Situação** acima da pesquisa separa as intimações **Aguardando ciência** (ainda não abertas) das **Aguardando cumprimento** (já abertas no Projudi, por alguém do escritório ou pelo próprio sistema, com o prazo correndo). Cada opção mostra quantos processos tem. Na situação Aguardando cumprimento, a coluna **Ciência até** dá lugar ao período do prazo. Um processo com intimações nas duas situações aparece nas duas. Quando a intimação é aberta, ela passa de uma situação à outra sem virar "Nova intimação": a peça já gerada continua valendo. A IA recebe a situação de cada intimação e, nas já abertas, conta o prazo pelas datas do Projudi.
2. Selecione os processos (ou todos os da página pelo cabeçalho) e clique em **Gerar peças**. Se quiser só os documentos, use **Só baixar os autos**. Ele entrega o resumo dos autos, os documentos separados (.zip) e, na exportação, o **Processo completo (.pdf)** gerado pelo tribunal.
3. Abra o processo. No alto ficam o número (com botão de copiar), as partes, a situação, os prazos e o próximo passo (por exemplo, **Assinar e protocolar no Projudi** ou **Protocolar no eproc**, que abre a conferência dos documentos). As abas:
   - **Análise:** providência, prazo estimado (sempre confirme no sistema), ficha do processo, cálculo, documentos a anexar, riscos, observações e a mensagem para o cliente (com botão de copiar).
   - **Peça:** a peça em PDF dentro da própria página, aberta em 100% (o tamanho real da folha) sobre fundo branco. A barra acima da peça passa as páginas e muda o zoom pelos botões − e +, pela lista de tamanhos (que inclui **Ajustar à largura**) ou com Ctrl + roda do mouse; Ctrl + 0 volta a 100%. O texto da peça pode ser selecionado e copiado. No celular, um botão abre o PDF. Ao lado ficam os arquivos para abrir ou baixar, **Ajustar a peça**, a orientação para a IA, a regra sugerida e as versões.
   - **Intimações:** as intimações do processo, os protocolos e as renúncias, com as conferências pendentes.
   - **Autos:** os documentos baixados do tribunal (os lidos por inteiro pela IA e os demais), que abrem com um clique.
4. **Orientação para a IA:** escreva antes de gerar, se quiser direcionar a peça (ex.: "pedir RENAJUD"). Prevalece sobre as instruções padrão e vale para todas as gerações do processo.
5. **Ajustar a peça:** descreva a mudança e clique em "Gerar nova versão". As versões ficam guardadas.
6. Terminou? O cadeado fechado devolve o processo para a equipe. Com o protocolo concluído (ou o prazo renunciado), a intimação sai da lista na hora. O processo também sai sozinho quando a intimação sai do tribunal, na próxima atualização.
7. **Baixar arquivos** (com vários selecionados) baixa um zip com as peças.

O Claude e o ChatGPT leem as instruções do escritório e, antes de redigir, releem a orientação, as regras aplicáveis e o texto-base do modelo na mesma chamada. Manifestações de rotina vão direto ao pedido. Em recursos e impugnações, cada fundamento da decisão ou da parte contrária recebe resposta com base nos autos.

Ao pedir uma peça ou um ajuste, a equipe recebe a redação com os dados disponíveis. Um documento a complementar ou uma decisão do cliente para o protocolo aparece na análise. **Sem peça** se aplica à triagem de atos de mera ciência, já atendidos ou sem medida cabível e à dispensa expressa pela equipe.

### Referência visual e revisão de usabilidade

A interface segue o **[Material Design 3](https://m3.material.io/) (Material You)**, gerado pela lógica do [Material Color Utilities](https://github.com/material-foundation/material-color-utilities): a cor semente vira HCT (matiz, croma, tom), daí saem as seis paletas tonais de referência e, delas, os esquemas claro e escuro inteiros. A paleta do app é **monocromática**: a croma das paletas primária, secundária, terciária e das duas neutras é zerada, então **todo papel é um tom de cinza puro** — fundos, superfícies, contornos, textos, botões e a pílula do item selecionado. O que separa um papel do outro é só o tom, como manda o M3 (no claro primário 40 = `#5e5e5e` e containers 90 = `#e2e2e2`; no escuro primário 80 = `#c6c6c6` e containers 30 = `#474747`). As únicas cores do app são as de estado — **erro, sucesso e atenção** —, porque um aviso de perigo em cinza não avisa nada. A variante do esquema é a **TonalSpot** (a padrão do M3), na especificação de cor de **2021**, que é a que dá containers em tons claros; a semente `#db4914` continua no gerador para o dia em que o tema voltar a ser colorido, mas com croma 0 o matiz não tem efeito nenhum.

Os tokens ficam todos em `web/tema.css`, **gerado por `dev/tema_m3.py`** (não edite o CSS à mão): paletas de referência `--md-ref-palette-*`, cores do sistema `--md-sys-color-*` nos dois esquemas, escala tipográfica `--md-sys-typescale-*`, forma `--md-sys-shape-*`, elevação `--md-sys-elevation-level0..5`, movimento `--md-sys-motion-*`, state layer `--md-sys-state-*`, espaçamento na grade de 4 px, breakpoints e as medidas de componente `--md-comp-*`. As receitas dos componentes estão em `web/app.css`, em CSS puro (o Viajud não usa React nem Tailwind), e consomem só esses tokens: nenhuma cor, tamanho de fonte, raio, sombra ou duração solta. Para mudar o tema, mude a semente no gerador e rode-o de novo (`pip install materialyoucolor` e `python3 dev/tema_m3.py`); ele confere o contraste par a par e só grava se tudo passar no **WCAG AA** (4,5:1 em texto, 3:1 em contornos), nos dois esquemas. O tema claro ou escuro acompanha a preferência do sistema. Além do M3, o app tem as cores próprias `--md-sys-color-success` e `--md-sys-color-warning`, com os quatro papéis de cada uma (cor, on, container, on-container) montados pela mesma convenção do M3 para cores custom; junto com `error`, são as únicas cores de uma paleta que no resto é cinza.

**Densidade compacta.** A forma, as proporções, os estados e os alvos de toque são os da especificação, mas as alturas seguem um degrau abaixo das oficiais (o nível de densidade que a própria spec prevê para interfaces de trabalho com muita informação): botão 36 px (spec 40), campo 48 px (56), item de lista e de navegação 48 px (56), linha de tabela 36 px, Top App Bar 56 px (64), corpo em `body-medium` (14 px). Sem isso, a mesa de intimações e a planilha de cálculo mostrariam bem menos linhas por tela. Os alvos de toque continuam com os 48 px da spec, garantidos por área clicável.

| Componente | Aplicação no Viajud |
| --- | --- |
| Barra de título | A moldura do aplicativo desktop mostra a página atual e os botões Minimizar, Maximizar/Restaurar e Fechar. O Windows controla o arraste, o Snap, o redimensionamento, o duplo clique para maximizar e o menu da janela (Alt + Espaço). `?moldura=1` no endereço permite visualizar a barra no navegador. |
| Top App Bar | A barra de 56 px com o botão de ícone do painel, o caminho da página e, à direita, o menu de perfil (leva a **Meu perfil** e à saída). Os atalhos Alt + setas permitem voltar, avançar e subir um nível. As variantes medium (88 px) e large (120 px) da spec existem em `.cabecalho-app.medio` e `.grande`. |
| Navegação | A barra lateral é o **Navigation Drawer** do M3, com a anatomia da spec: marca no topo, itens em pílula de canto cheio e 48 px, item atual em `secondary-container`, **seções separadas por divisor** e, nas que têm nome, um **título de seção** em `title-small`/`on-surface-variant` (hoje: o bloco do dia a dia, *Ferramentas* e, colado no pé, Configurações). No pé do painel ficam a versão e o botão que **recolhe o painel aos ícones** (o `‹` vira `›` quando recolhido); o botão do cabeçalho continua fazendo o mesmo. Os subitens abrem **em árvore dentro do próprio painel**: clicar num item com lista (a seta `›` no fim da linha diz que há uma) expande os subitens logo abaixo, com o rótulo começando onde começa o rótulo do item que os abriu; clicar de novo recolhe. A seta faz parte do próprio item (não é um botão à parte) e gira um quarto de volta quando a lista está aberta. A lista do módulo da página abre sozinha ao entrar nele (e a do módulo anterior recolhe), e em **Intimações** os tribunais com dois sistemas já vêm expandidos. No painel recolhido (rail) não há onde mostrar a lista: clicar no item expande o painel e abre a lista com ele. Por faixa de janela: a partir de **expanded (≥ 840 px)** fica fixa ao lado do conteúdo; em **medium (600–839 px)** recolhe para **Navigation Rail** (só os ícones, pílula de 56×32 no item ativo) e o menu a abre por cima do conteúdo; em **compact (< 600 px)** fica fechada e abre como drawer modal. Em **Intimações** não há o item "Todas" nem lista com todos os tribunais juntos: o próprio item não abre página, só expande e recolhe os tribunais, com os sistemas de cada um (TJPR › Projudi e Eproc). A lista traz **só os tribunais com acesso cadastrado** (usuário e senha guardados): a relação vem em `/api/estado-inicial` e é refeita na hora quando as Configurações mostram outro estado. Sem nenhum acesso cadastrado, o único item é "Cadastrar acesso", que leva a Configurações › Tribunais. Configurações não tem lista no menu. O **clique direito** (ou a tecla de menu / Shift+F10) abre o menu de contexto com as opções de cada item: em todos (menos Intimações, que não tem página), abrir, abrir em nova aba e copiar o link; no Chat, nova conversa e todas as conversas; numa conversa, renomear e apagar; em Intimações, configurar o acesso aos tribunais; em cada tribunal e sistema, atualizar a lista (só a dele), configurar o acesso e abrir o portal; em Aprendizado, nova regra e exportar; em Configurações, as seções; e, no fim, recolher ou expandir o painel. Shift + clique direito mostra o menu do navegador. |
| Conteúdo e barra de status | As páginas ficam centralizadas com a largura da coluna do chat (768 px); a lista de intimações e a página do processo, também centralizadas, vão até 1200 px. A margem do painel segue a spec: 16 px em compact e 24 px a partir de medium. A partir de medium, o conteúdo é um painel de canto grande sobre o fundo da navegação. Os títulos de página usam `headline-small`. A barra inferior mostra a versão e o fuso. |
| Acesso | Cartão centralizado com o monograma da marca, com a lista de portais do Projudi e do eproc ao lado. No celular, a lista fica abaixo do formulário. |
| Buttons | As cinco variantes da spec, de canto cheio e rótulo em `label-large`: **Filled** (`.btn.primario`), **Filled tonal** (`.btn.acao-principal`, `.btn.tonal`), **Outlined** (`.btn`), **Text** (`.btn.fantasma`) e **Elevated** (`.btn.elevado`); `.perigo` troca o papel `primary` por `error`. **Icon buttons** nas quatro variantes (`.btn-icone`, `.preenchido`, `.tonal`, `.contorno`), com caixa de 40 px e alvo de 48. **FAB**, **Extended FAB** e os tamanhos pequeno e grande estão em `.fab` (ainda sem uso nas telas). |
| Text fields | O padrão é o campo **Filled**: container `surface-container-highest`, cantos de cima de 4 px, indicador de 1 px embaixo que vira 2 px em `primary` no foco, **rótulo flutuante** e texto de apoio/erro embaixo. `.campo.contorno` é a variante **Outlined**. Onde o campo tem placeholder, o rótulo fica em repouso no meio e o placeholder só aparece depois de ele subir, como na spec. Dentro de tabela (planilha de cálculo), o campo é o compacto de 36 px, sem rótulo flutuante — a coluna já é o rótulo. |
| Seleção | Checkbox de 18 px, rádio de 20 px e **Switch** (trilho 52×32, alavanca de 16 px que vira 24 px ao ligar), todos com alvo de 48 px e anel de foco de 3 px. **Slider** segue o trilho de 4 px e a alça de 20 px. |
| Chips e abas | Os filtros de status são **Filter chips** (32 px, canto de 8 px, selecionado em `secondary-container`); `.chip.assistente`, `.sugestao` e `.entrada` cobrem as outras três variantes. Os filtros de situação são o **Segmented button** da spec: botões colados com contorno e extremos de canto cheio. As abas são **Primary tabs**: divisor embaixo e indicador de 3 px em `primary` na aba ativa. |
| Superfícies | **Cards** nas três variantes: Elevated (padrão: `surface-container-low` com elevação 1), `.cartao.contorno` (Outlined) e `.cartao.preenchido` (Filled), de canto 12 px. **Menus** em `surface-container` com canto de 4 px e elevação 2. **Dialogs** em `surface-container-high`, canto de 28 px, elevação 3 e véu (scrim) a 32%. **Bottom sheet** em `.folha-inferior`. Os **Snackbars** (avisos temporários) ficam no canto inferior direito em `inverse-surface`, empilhados (os anteriores se abrem com o ponteiro em cima, o que pausa a contagem), com descrição e ação em `inverse-primary` e o X para fechar. Os **Tooltips** usam `inverse-surface` com texto `body-small` (a setinha é um extra do app, que a spec não tem). Apagar e renomear conversas usam a janela de confirmação do app, no lugar das caixas do navegador. A elevação é sempre tonal (as superfícies `surface-container-*`) mais as sombras oficiais dos níveis 0 a 5. |
| Listas e filtros | A tabela de dados tem cabeçalho de 40 px em `surface-container`, linhas de 36 px com divisor em `outline-variant`, destaque ao passar o ponteiro pela camada de estado e seleção em `secondary-container`. As situações são badges tonais: `primary-container` para nova e em andamento, `success-container` para concluída, `warning-container` para atenção e `error-container` para erro. Na tabela, o texto que excede a coluna fica disponível ao passar o ponteiro e na página do processo. Abaixo de 1200 px, os registros viram cartões. |
| Tipografia e ícones | **Roboto Flex** (variável, licença OFL em `web/fontes/roboto-flex-OFL.txt`) com a escala do M3: `body-medium` (14/20) no corpo, `body-small` (12/16) nas legendas, `label-large` nos controles, `title-*` nos cabeçalhos de bloco e `headline-small` (24/32) nos títulos de página. Os ícones são os **Material Symbols Outlined** (licença Apache 2.0 em `web/material-symbols-LICENSE.txt`), num sprite em `web/icones.svg` gerado por `dev/icones_m3.py`; 20 px dentro de controles e 24 px soltos. A fonte e os ícones são servidos pelo próprio aplicativo, sem CDN. |
| Página do processo | Cabeçalho com número, partes, situação, prazos e o próximo passo; abas Análise, Peça, Intimações e Autos. Em telas largas, o conteúdo ocupa duas colunas e a peça em PDF fica ao lado do ajuste; abaixo de 840 px, uma coluna. |
| Visualizador da peça | Barra de ferramentas sobre a área `surface-container-high` onde ficam as folhas. A folha do PDF é branca nos dois temas, porque ali é papel, não superfície do app. A peça abre em 100% (tamanho real); o zoom vai de 50% a 300% e mantém no lugar a linha do alto. As páginas são desenhadas pelo [PDF.js](https://mozilla.github.io/pdf.js/) (Mozilla, licença Apache 2.0), que acompanha o aplicativo em `web/pdfjs/` e só é carregado quando a peça aparece. |
| Movimento e estados | Todo alvo tocável tem a **camada de estado** da spec: a cor do próprio conteúdo sobre o container, a 8% com o ponteiro em cima, 10% no foco e 10% ao pressionar, e o **ripple** nasce no ponto do toque (`componentes.js` marca `--toque-x/--toque-y`; o resto é CSS). Desabilitado é 38% no conteúdo e 12% no container. As durações e as curvas são as do M3 (`standard`, `emphasized`, e as variantes accelerate/decelerate). A barra fina no topo é o **Linear progress indicator**, e o ícone girando (`progress_activity`) é o **circular**; as listas de conversas, regras e equipe mostram o esqueleto enquanto carregam. As consultas periódicas à fila e ao estado do Codex são silenciosas. Os indicadores ficam estáticos quando a preferência por movimento reduzido está ativa — e o ripple nem anima. |
| Janelas (window size classes) | As faixas da spec, usadas no CSS e no JS: **compact** < 600 px, **medium** 600–839, **expanded** 840–1199, **large** 1200–1599 e **extra-large** ≥ 1600. A navegação, as margens, a tabela (que vira cartões) e as colunas da página do processo mudam de forma em cada faixa, e não só de tamanho. |

**Componentes da spec ainda sem uso nas telas**, prontos em `web/app.css` para quando forem precisos: FAB, Extended FAB e FAB pequeno/grande (`.fab`), Bottom sheet (`.folha-inferior`), Navigation Bar (`.nav-barra` + `.no-nav-barra`), Navigation Rail solta (`.nav-rail`), Slider (`input[type=range]`), Switch (`input[type=checkbox][role=switch]`), Badge (`.badge`, com a variante ponto), Lists (`.lista-m3` + `.item-lista`), Dividers (`.divisor`) e Secondary tabs (`.abas.secundarias`).

**Desvios da especificação, e por quê:** a paleta inteira tem croma zero (inclusive primário, secundário e terciário), em vez das cores que o M3 deriva da semente, porque o app é de trabalho e o pedido é um tema cinza, com a cor reservada aos avisos; a densidade é um degrau abaixo da oficial (acima); a navegação é Drawer/Rail em todas as faixas, sem Navigation Bar no celular, porque os tribunais com contador, os submenus e o menu do clique direito não cabem numa barra de cinco ícones; `--md-sys-color-success` e `--md-sys-color-warning` ficam fora da paleta cinza, com croma própria, e nenhuma das duas é harmonizada com a semente (num tema monocromático não há matiz da marca para puxá-las); os campos padrão são Filled, e não Outlined, porque o entalhe do contorno exigiria mudar o HTML de todos os formulários; o tooltip mantém a setinha do app; o tema segue o sistema, sem controle manual; a especificação de cor usada é a de 2021, e não a de 2025 que a biblioteca traz por padrão, porque a de 2025 clareia o texto sobre as superfícies e troca o vermelho de erro por um salmão forte; e a seta do item com submenu faz parte do próprio item, em vez de ser um botão de expandir à parte, para a linha inteira ser um alvo só.

Os menus funcionam por clique, toque e teclado. As setas percorrem as opções, Esc fecha e devolve o foco ao acionador. As janelas de cadastro (como **Novo usuário**) mostram o erro dentro da própria janela, sem perder o que foi digitado. No celular, o perfil continua na barra de endereço, e a lista reúne as datas, a situação e as ações de cada processo em um cartão.

Na mesa, **Peça pronta** identifica as peças concluídas que aguardam a próxima providência. **A conferir** inclui protocolos e renúncias com resultado pendente de conferência. Petições e renúncias confirmadas saem da mesa; o protocolo fica no histórico da página do processo. O eproc permite peticionar e manter prazos em aberto. Na prévia do envio, confira o total de PDFs e de prazos marcados em cada processo. A pesquisa na mesa aceita palavras com ou sem acento.

## Cálculo judicial

- **Legal (padrão):** juros de mora pela Selic até 29/08/2024, sem correção monetária cumulada no mesmo período (a Selic já a engloba, Tema 1.368/STJ); a partir de 30/08/2024, correção pelo índice + juros pela taxa legal. Antes de 11/01/2003, juros de 0,5% ao mês (CC/1916).
- **Título judicial:** juros fixos da sentença (ex.: 1% ao mês) até 29/08/2024 e taxa legal depois.
- **Contratual:** juros convencionados em todo o período. **Somente correção:** sem juros.
- Juros simples, sem capitalização, pro rata die. Correção pro rata die (ou mês a mês, se configurado).
- Pagamentos: imputação primeiro nos juros e depois no capital (art. 354 do CC).
- Multa e honorários de 10% (art. 523, § 1º, do CPC) quando marcados.
- **Taxa legal:** usa a série oficial do Banco Central (SGS 29543). Se o mês ainda não foi divulgado, aplica a fórmula da Res. CMN 5.171/2024, com o mesmo resultado.
- **IPCA-15 × IPCA:** o art. 389, parágrafo único, do Código Civil fala em IPCA. O IPCA-15 é o padrão do escritório, mas dá para escolher IPCA (ou INPC) no cálculo e em Configurações. O demonstrativo cita o art. 389 só quando o índice for o IPCA.
- O IPCA-15 de cada mês sai por volta do dia 25. Antes disso, o cálculo vai até o último índice publicado, e o demonstrativo informa isso.

A tela **Cálculos** faz cálculos avulsos e gera o demonstrativo em PDF e DOCX, sem o cabeçalho e o rodapé do timbrado.

## Manutenção

- **Ver o que está acontecendo:** `journalctl -u viajud -f` (HTTPS e acessos: `journalctl -u caddy -f`)
- **Reiniciar:** `systemctl restart viajud`
- **Atualizar o app:** gere o zip novo (`construir\empacotar_vps.ps1`), envie-o como na instalação e rode:
  ```
  unzip -o "Viajud VPS.zip" -d /root && cd /root/viajud-web
  sudo bash atualizar.sh
  ```
  O serviço para, o código e as dependências são trocados e ele volta. O domínio é o da instalação. Os dados são preservados; em `motor/`, as instruções e referências acrescentadas no servidor não são apagadas.
- **Reparar a instalação** (algum componente sumiu ou o serviço não sobe): `sudo bash /opt/viajud/app/instalar.sh`. Só o assinador do TJPR: `sudo bash /opt/viajud/app/assinador/instalar.sh`.
- **Backup:** `sudo bash /opt/viajud/app/backup.sh` grava em `/var/backups/viajud/` o banco (cópia consistente, mesmo com o app rodando), a `chave.key`, as peças e a conta do Codex. `--completo` inclui os autos baixados e as sessões dos tribunais. Leve o arquivo para fora da VPS (`scp`). O banco e a chave só servem juntos. Para agendar todo dia às 3h: `echo '0 3 * * * root bash /opt/viajud/app/backup.sh >/dev/null' > /etc/cron.d/viajud-backup`.
- **Onde ficam os dados:** `/var/lib/viajud` (banco `viajud.db` e `chave.key`, peças em `saida/`, pacotes em `trabalho/`, sessões do navegador em `perfis/`, conta do Codex em `codex/`, Claude Code em `.local/`). Em `trabalho/<processo>/`, `exportacao/` guarda o PDF exportado pelo tribunal e `documentos/` guarda cada documento separado (PDF e texto). Processos grandes podem passar de 80 MB. Os mesmos arquivos servem na versão desktop (`%LOCALAPPDATA%\Viajud`): dá para levar os dados de um para o outro copiando a pasta.
- **Testes na VPS** (opcional): `sudo bash /opt/viajud/app/testes/rodar.sh` roda a bateria com o usuário e os componentes do serviço, numa cópia do código e com dados temporários (o banco do escritório não é tocado). Para só alguns: `... rodar.sh test_calculo test_navegacao`.
- **Instruções do escritório:** ficam em `/opt/viajud/app/motor/instrucoes` (as mesmas do projeto Assistente Jurídico). Para atualizá-las, troque os arquivos e reinicie o serviço. Peças de referência de estilo podem ir em `motor/referencias/`.
- **Exportar as regras aprendidas** (tela Aprendizado › Exportar) para levar ao arquivo 07 do projeto.

## Primeiro uso: o que conferir

O login automático e a leitura das listas foram testados com uma cópia do fluxo (login + 2FA). Nos sistemas reais, as telas podem ter diferenças. No primeiro uso:

1. Clique em **Testar login** em cada sistema e confira a captura ("Última tela registrada").
2. Atualize a lista e compare com a lista do sistema no seu navegador.
3. Gere uma peça de um processo conhecido e confira o resultado.

Se algo não bater, anote a mensagem e a captura de tela: elas mostram exatamente onde ajustar.
