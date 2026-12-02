import XCTest

/// Testes de ponta a ponta no simulador, contra o servidor Viajud real com dados de demonstração
/// (ios/ci/servidor_demo.py). Endereço: variável VIAJUD_SERVIDOR (padrão http://127.0.0.1:8765).
final class FluxoUITests: XCTestCase {
    private let servidor = ProcessInfo.processInfo.environment["VIAJUD_SERVIDOR"] ?? "http://127.0.0.1:8765"
    private let numeroPronto = "0001234-56.2024.8.16.0021"
    private var app: XCUIApplication!

    override func setUp() {
        super.setUp()
        continueAfterFailure = false
        app = XCUIApplication()
        app.launchArguments = ["-resetar"]
        app.launchEnvironment["VIAJUD_SERVIDOR"] = servidor
        app.launch()
    }

    private func foto(_ nome: String) {
        let anexo = XCTAttachment(screenshot: app.screenshot())
        anexo.name = nome
        anexo.lifetime = .keepAlways
        add(anexo)
    }

    private func conectar() {
        let campo = app.textFields["campoServidor"]
        XCTAssertTrue(campo.waitForExistence(timeout: 15))
        if (campo.value as? String) != servidor {
            campo.tap()
            campo.typeText(servidor)
        }
        foto("01-servidor")
        app.buttons["botaoContinuar"].tap()
        XCTAssertTrue(app.textFields["campoUsuario"].waitForExistence(timeout: 20), "não chegou ao login")
    }

    private func entrar(senha: String = "demo1234") {
        let usuario = app.textFields["campoUsuario"]
        usuario.tap()
        usuario.typeText("demo")
        let campoSenha = app.secureTextFields["campoSenha"]
        campoSenha.tap()
        campoSenha.typeText(senha)
        foto("02-login")
        app.buttons["botaoEntrar"].tap()
    }

    /// Depois do login o app abre no Chat; as outras telas ficam no painel lateral, aberto pelo botão do menu.
    private func abrirNoPainel(_ item: String) {
        let menu = app.buttons.matching(NSPredicate(format: "identifier IN %@", ["botaoConversas", "botaoPainel"])).firstMatch
        XCTAssertTrue(menu.waitForExistence(timeout: 20), "o botão do menu não apareceu depois do login")
        menu.tap()
        let opcao = app.buttons[item]
        XCTAssertTrue(opcao.waitForExistence(timeout: 5), "o painel lateral não abriu")
        opcao.tap()
    }

    private func abrirIntimacoes() {
        abrirNoPainel("painel-intimacoes")
    }

    func testEntrarVerIntimacoesEAbrirAPeca() throws {
        conectar()
        entrar()
        abrirIntimacoes()

        let linha = app.buttons["processo-\(numeroPronto)"].firstMatch
        XCTAssertTrue(linha.waitForExistence(timeout: 20), "a lista de intimações não carregou")
        XCTAssertTrue(app.staticTexts["Peticionar requerendo a pesquisa de endereço pelo SISBAJUD."].exists)
        foto("03-intimacoes")

        app.buttons["filtro-prontas"].tap()
        XCTAssertTrue(linha.waitForExistence(timeout: 5))
        XCTAssertFalse(app.buttons["processo-0007654-32.2025.8.16.0001"].exists, "o filtro Peça pronta deveria esconder a nova")
        app.buttons["filtro-todas"].tap()

        linha.tap()
        XCTAssertTrue(app.staticTexts["providencia"].waitForExistence(timeout: 15), "a análise não apareceu")
        foto("04-analise")
        app.swipeUp()
        XCTAssertTrue(app.staticTexts["mensagemCliente"].waitForExistence(timeout: 5), "a mensagem para o cliente não apareceu")
        foto("04b-mensagem-cliente")
        app.swipeDown()

        app.buttons["Peça"].tap()
        let abrir = app.buttons["abrirPeca"]
        XCTAssertTrue(abrir.waitForExistence(timeout: 10))
        abrir.tap()
        XCTAssertTrue(app.descendants(matching: .any)["visualizadorPDF"].waitForExistence(timeout: 30), "o PDF da peça não abriu")
        foto("05-peca")
        app.navigationBars.buttons.element(boundBy: 0).tap()

        // A aba do processo, no controle segmentado: app.buttons["Intimações"] achava antes o botão Voltar, que leva
        // o título da lista ("Intimações").
        app.segmentedControls.buttons["Intimações"].firstMatch.tap()
        XCTAssertTrue(app.staticTexts["Despacho - intimar a parte autora para dar andamento"].waitForExistence(timeout: 5))
        foto("06-intimacoes-do-processo")
    }

    func testFicarComOProcessoELiberar() throws {
        conectar()
        entrar()
        abrirIntimacoes()
        let linha = app.buttons["processo-0007654-32.2025.8.16.0001"].firstMatch
        XCTAssertTrue(linha.waitForExistence(timeout: 20))
        linha.tap()

        let assumir = app.buttons["botaoAssumir"]
        XCTAssertTrue(assumir.waitForExistence(timeout: 15))
        assumir.tap()
        let liberar = app.buttons["botaoLiberar"]
        XCTAssertTrue(liberar.waitForExistence(timeout: 10), "o processo não ficou com o usuário")
        XCTAssertTrue(app.staticTexts["Com você"].exists)
        foto("07-processo-reservado")
        liberar.tap()
        XCTAssertTrue(app.buttons["botaoAssumir"].waitForExistence(timeout: 10), "o processo não voltou para a equipe")
    }

    func testSenhaErradaMostraMensagemDoServidor() throws {
        conectar()
        entrar(senha: "errada")
        let erro = app.staticTexts["erroLogin"]
        XCTAssertTrue(erro.waitForExistence(timeout: 15))
        XCTAssertEqual(erro.label, "Usuário ou senha incorretos.")
        foto("08-senha-errada")
    }

    func testEnderecoInvalido() throws {
        let campo = app.textFields["campoServidor"]
        XCTAssertTrue(campo.waitForExistence(timeout: 15))
        campo.tap()
        if let atual = campo.value as? String, !atual.isEmpty {
            campo.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: atual.count))
        }
        campo.typeText("ftp://exemplo")
        app.buttons["botaoContinuar"].tap()
        XCTAssertTrue(app.staticTexts["erroServidor"].waitForExistence(timeout: 10))
    }

    func testSairVoltaAoLogin() throws {
        conectar()
        entrar()
        abrirIntimacoes()
        XCTAssertTrue(app.buttons["processo-\(numeroPronto)"].firstMatch.waitForExistence(timeout: 20))
        abrirNoPainel("painel-perfil")
        XCTAssertTrue(app.staticTexts["nomeUsuario"].waitForExistence(timeout: 10))
        foto("09-perfil")
        // O perfil ficou mais longo (dados, senha e sessões editáveis): o Sair fica mais abaixo na lista.
        let sair = app.buttons["botaoSair"]
        var tentativas = 0
        while !(sair.exists && sair.isHittable) && tentativas < 6 {
            app.swipeUp()
            tentativas += 1
        }
        sair.tap()
        let confirmar = app.buttons["confirmarSair"].firstMatch
        if confirmar.waitForExistence(timeout: 5) {
            confirmar.tap()
        } else {
            let opcoes = app.buttons.matching(NSPredicate(format: "label == 'Sair' AND identifier != 'botaoSair'"))
            opcoes.element(boundBy: opcoes.count - 1).tap()
        }
        XCTAssertTrue(app.textFields["campoUsuario"].waitForExistence(timeout: 10))
    }

    /// Chat de IA: a aba abre primeiro, a mensagem vai ao servidor e a resposta chega em tempo real (SSE), escrita pelo
    /// `claude` falso que o servidor de demonstração usa (testes/claude_falso.py).
    func testConversarComAIANoChat() throws {
        conectar()
        entrar()
        let campo = app.descendants(matching: .any)["campoMensagem"].firstMatch
        XCTAssertTrue(campo.waitForExistence(timeout: 20), "a aba Chat não abriu depois do login")
        let resumo = app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH %@", "Resumo d")).firstMatch
        XCTAssertTrue(resumo.waitForExistence(timeout: 15), "o resumo do dia não apareceu na conversa nova")
        foto("10-chat-inicio")

        campo.tap()
        campo.typeText("Pode me ajudar com os prazos de hoje?")
        let enviar = app.buttons["botaoEnviar"]
        XCTAssertTrue(enviar.waitForExistence(timeout: 5))
        enviar.tap()

        let pergunta = app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "prazos de hoje")).firstMatch
        XCTAssertTrue(pergunta.waitForExistence(timeout: 15), "a mensagem enviada não apareceu na conversa")
        let resposta = app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "Resposta de teste do chat")).firstMatch
        XCTAssertTrue(resposta.waitForExistence(timeout: 90), "a resposta do assistente não apareceu")
        XCTAssertTrue(app.buttons["botaoEnviar"].waitForExistence(timeout: 30), "a resposta não terminou (o botão Parar continua)")
        foto("11-chat-resposta")

        app.buttons["botaoConversas"].tap()
        let conversa = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "conversa-")).firstMatch
        XCTAssertTrue(conversa.waitForExistence(timeout: 15), "a conversa não apareceu na lista de conversas")
        foto("12-chat-conversas")
    }
}
