# Viajud para iOS

Aplicativo nativo (SwiftUI, iOS 17 ou mais novo, iPhone e iPad) que se conecta ao servidor Viajud do escritório, o mesmo usado no navegador. Ele não tem servidor próprio: usa a API do servidor (`app/main.py`) com o login da equipe.

## O que o app faz

- **Conectar:** informe o endereço do servidor (ex.: `srv123456.hstgr.cloud`) e entre com usuário e senha. A sessão dura 30 dias, como na versão web.
- **Intimações:** a lista do Projudi e do eproc (todas juntas ou por sistema), com pesquisa sem acento, os filtros da versão web (Novas, Em andamento, Peça pronta, Sem peça, A conferir, Com erro, Comigo) e a situação de cada processo. Puxe para recarregar ou use ↻ para ler a lista no tribunal. A tela se atualiza sozinha enquanto há processos em andamento.
- **Ações:** gerar a peça, só baixar os autos, ficar com o processo ou liberá-lo (cadeado), pela linha (deslize ou toque longo), pela página do processo ou em lote (**Selecionar**).
- **Página do processo:** abas Análise (providência, prazo estimado, ficha, riscos, mensagem para o cliente com copiar e enviar, orientação para a IA), Peça (PDF na tela, arquivos, versões e **Ajustar a peça**), Intimações (com protocolos e renúncias) e Autos (documentos baixados).
- **Protocolo e renúncia** dependem do certificado e da conferência dos documentos. Por isso ficam na versão web: o botão **Assinar e protocolar** abre o processo no navegador. O mesmo vale para Configurações (tribunais, IA, equipe).

O servidor precisa estar com HTTPS válido (o instalador já configura o Let's Encrypt quando há domínio). Pelo IP, com certificado próprio, o iOS recusa a conexão.

## Estrutura

```
ios/
  project.yml            projeto do Xcode (XcodeGen): gere com `xcodegen generate`
  Viajud/                código do app
    Nucleo/              API, modelos, situações (as mesmas regras de web/app.js) e estado do app
    Telas/               telas em SwiftUI
  ViajudTests/           testes de unidade (com respostas reais do servidor em Fixtures/)
  ViajudUITests/         testes de interface de ponta a ponta no simulador
  ci/servidor_demo.py    servidor Viajud real com dados de exemplo, usado pelos testes de interface
  ci/simulador.py        escolhe o simulador de iPhone no GitHub Actions
```

## Rodar no Mac

```
brew install xcodegen
cd ios && xcodegen generate && open Viajud.xcodeproj
```

Para usar o app no simulador sem o servidor do escritório, suba o servidor de demonstração na raiz do repositório (`python3 ios/ci/servidor_demo.py`) e conecte em `http://127.0.0.1:8765` com usuário `demo` e senha `demo1234`.

## GitHub Actions

### Testes no simulador (`.github/workflows/ios.yml`)

Roda em todo push ou pull request que mexe em `ios/`, `app/` ou no próprio workflow:

1. sobe o servidor Viajud real (`ios/ci/servidor_demo.py`) com dados de demonstração;
2. gera o projeto com o XcodeGen e liga um simulador de iPhone com o iOS mais novo do Xcode instalado;
3. roda os testes de unidade e os de interface (login, lista, filtros, página do processo, PDF da peça, cadeado e saída) contra esse servidor;
4. publica nos artefatos as capturas de tela de cada etapa, o vídeo do simulador e o `.xcresult`; o resumo aparece na página da execução.

### Envio ao TestFlight (`.github/workflows/ios-testflight.yml`)

Uma vez só:

1. **Conta Apple Developer** (paga) do escritório.
2. **App Store Connect › Apps › +  › Novo app**: plataforma iOS, nome "Viajud", idioma português (Brasil), bundle ID `com.viniciusluconi.viajud` (registre em developer.apple.com › Identifiers se não aparecer na lista). Para usar outro, crie a variável `IOS_BUNDLE_ID` no repositório.
3. **App Store Connect › Usuários e acesso › Integrações › Chaves da API da App Store Connect**: gere uma chave com a função **Admin** (necessária para o certificado de distribuição ser criado automaticamente) e baixe o `AuthKey_XXXX.p8`.
4. No GitHub, **Settings › Secrets and variables › Actions › New repository secret**:

   | Segredo | Valor |
   | --- | --- |
   | `APP_STORE_CONNECT_KEY_ID` | o Key ID da chave |
   | `APP_STORE_CONNECT_ISSUER_ID` | o Issuer ID, no alto da página das chaves |
   | `APP_STORE_CONNECT_KEY` | o conteúdo inteiro do `.p8` |
   | `APPLE_TEAM_ID` | o Team ID (developer.apple.com › Membership) |

Para enviar: **Actions › iOS · enviar ao TestFlight › Run workflow** (pode informar a versão, ex.: `1.0.1`), ou crie uma tag `ios-v1.0.1`. O número do build é gerado sozinho e sempre cresce. Depois do processamento da Apple, o build aparece em **TestFlight**; adicione os testadores internos ali.

O app declara que só usa criptografia isenta (HTTPS), então o TestFlight não pede a documentação de exportação. O manifesto de privacidade (`PrivacyInfo.xcprivacy`) informa que o app não coleta dados nem rastreia.
