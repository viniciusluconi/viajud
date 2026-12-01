import XCTest
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif
@testable import Viajud

/// Servidor simulado: responde cada pedido pelo `responder` e guarda o último pedido recebido.
final class ServidorSimulado: URLProtocol {
    nonisolated(unsafe) static var responder: ((URLRequest) -> (Int, Data))?
    nonisolated(unsafe) static var pedidos: [URLRequest] = []

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        var pedido = request
        if pedido.httpBody == nil, let fluxo = request.httpBodyStream {
            fluxo.open()
            var dados = Data()
            var buffer = [UInt8](repeating: 0, count: 4096)
            while fluxo.hasBytesAvailable {
                let n = fluxo.read(&buffer, maxLength: buffer.count)
                if n <= 0 { break }
                dados.append(buffer, count: n)
            }
            fluxo.close()
            pedido.httpBody = dados
        }
        Self.pedidos.append(pedido)
        let (status, corpo) = Self.responder?(pedido) ?? (200, Data("{}".utf8))
        let resposta = HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: "HTTP/1.1",
                                       headerFields: ["Content-Type": "application/json"])!
        client?.urlProtocol(self, didReceive: resposta, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: corpo)
        client?.urlProtocolDidFinishLoading(self)
    }

    override func stopLoading() {}
}

final class APIClientTests: XCTestCase {
    private var api: APIClient!

    override func setUp() {
        super.setUp()
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [ServidorSimulado.self]
        ServidorSimulado.pedidos = []
        ServidorSimulado.responder = nil
        api = APIClient(base: URL(string: "https://viajud.exemplo.com.br")!, sessao: URLSession(configuration: config))
    }

    private func corpo(_ pedido: URLRequest) -> [String: Any] {
        (try? JSONSerialization.jsonObject(with: pedido.httpBody ?? Data())) as? [String: Any] ?? [:]
    }

    func testLoginEnviaCabecalhoExigidoPeloServidor() async throws {
        ServidorSimulado.responder = { _ in (200, Data(#"{"ok": true}"#.utf8)) }
        try await api.entrar(login: "vini", senha: "123456")
        let p = try XCTUnwrap(ServidorSimulado.pedidos.last)
        XCTAssertEqual(p.httpMethod, "POST")
        XCTAssertEqual(p.url?.path, "/api/login")
        XCTAssertEqual(p.value(forHTTPHeaderField: "X-Viajud"), "1")
        XCTAssertEqual(corpo(p)["login"] as? String, "vini")
    }

    func testErroMostraDetalheDoFastAPI() async {
        ServidorSimulado.responder = { _ in (401, Data(#"{"detail": "Usuário ou senha incorretos."}"#.utf8)) }
        do {
            try await api.entrar(login: "x", senha: "y")
            XCTFail("deveria falhar")
        } catch let erro as ErroAPI {
            XCTAssertEqual(erro.status, 401)
            XCTAssertEqual(erro.mensagem, "Usuário ou senha incorretos.")
        } catch {
            XCTFail("erro inesperado: \(error)")
        }
    }

    func testSessaoExpiradaAvisaOApp() async {
        let expirou = expectation(description: "aoExpirar")
        api.aoExpirar = { expirou.fulfill() }
        ServidorSimulado.responder = { _ in (401, Data(#"{"detail": "Faça login para continuar."}"#.utf8)) }
        _ = try? await api.fila(sistema: "todas")
        await fulfillment(of: [expirou], timeout: 2)
    }

    func testLoginRecusadoNaoContaComoSessaoExpirada() async {
        let expirou = expectation(description: "aoExpirar")
        expirou.isInverted = true
        api.aoExpirar = { expirou.fulfill() }
        ServidorSimulado.responder = { _ in (401, Data(#"{"detail": "Usuário ou senha incorretos."}"#.utf8)) }
        _ = try? await api.entrar(login: "x", senha: "y")
        await fulfillment(of: [expirou], timeout: 0.5)
    }

    func testFilaUsaOSistemaNaConsulta() async throws {
        ServidorSimulado.responder = { _ in (200, Data(#"{"itens": [], "listas": {}, "eu": null}"#.utf8)) }
        _ = try await api.fila(sistema: "eproc_tjsc")
        let url = try XCTUnwrap(ServidorSimulado.pedidos.last?.url)
        XCTAssertEqual(url.path, "/api/fila")
        XCTAssertEqual(URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems?.first?.value, "eproc_tjsc")
        XCTAssertNil(ServidorSimulado.pedidos.last?.value(forHTTPHeaderField: "X-Viajud"), "GET não precisa do cabeçalho")
    }

    func testProcessarResumeRecusas() async throws {
        ServidorSimulado.responder = { _ in
            (200, Data(#"{"enfileirados": [], "bloqueados": [{"numero": "1", "por": "Érico"}], "ignorados": []}"#.utf8))
        }
        let r = try await api.processar(ids: [1, 2], modo: "gerar")
        XCTAssertEqual(corpo(ServidorSimulado.pedidos.last!)["modo"] as? String, "gerar")
        XCTAssertEqual(corpo(ServidorSimulado.pedidos.last!)["ids"] as? [Int], [1, 2])
        XCTAssertEqual(r.resumo, "1 está com Érico.")
    }

    func testAssumirEnviaResponsavelEsperado() async throws {
        ServidorSimulado.responder = { _ in (200, Data(#"{"ok": true}"#.utf8)) }
        try await api.assumir(9, responsavelEsperado: nil)
        let p = try XCTUnwrap(ServidorSimulado.pedidos.last)
        XCTAssertEqual(p.url?.path, "/api/processos/9/assumir")
        XCTAssertTrue(corpo(p)["responsavel_esperado"] is NSNull)
    }

    func testRespostaQueNaoEDoViajud() async {
        ServidorSimulado.responder = { _ in (200, Data("<html>outro site</html>".utf8)) }
        do {
            _ = try await api.estadoInicial()
            XCTFail("deveria falhar")
        } catch {
            XCTAssertTrue(error.localizedDescription.contains("formato inesperado"))
        }
    }

    func testEnderecoDosArquivosComAcentosEEspacos() {
        let url = api.urlArquivo("Peças/Petição 0001234-56.2024.8.16.0021.pdf")
        XCTAssertEqual(url.absoluteString,
                       "https://viajud.exemplo.com.br/api/arquivos/Pe%C3%A7as/Peti%C3%A7%C3%A3o%200001234-56.2024.8.16.0021.pdf?ver=1")
        let doc = api.urlDocumento(processo: 3, nome: "mov 12.3; sentença.pdf")
        XCTAssertEqual(doc.absoluteString,
                       "https://viajud.exemplo.com.br/api/processos/3/documentos/mov%2012.3%3B%20senten%C3%A7a.pdf")
    }

    func testServidorComPrefixoDeCaminho() {
        let comPrefixo = APIClient(base: URL(string: "https://exemplo.com/viajud")!)
        XCTAssertEqual(comPrefixo.urlArquivo("a.pdf").absoluteString, "https://exemplo.com/viajud/api/arquivos/a.pdf?ver=1")
    }

    func testMensagensDeRede() {
        XCTAssertEqual(APIClient.mensagem(URLError(.cannotFindHost)), "Endereço do servidor não encontrado. Confira o domínio.")
        XCTAssertTrue(APIClient.mensagem(URLError(.serverCertificateUntrusted)).contains("certificado"))
        XCTAssertEqual(APIClient.detalhe(Data(), status: 502), "O servidor do Viajud está indisponível (erro 502). Tente de novo em instantes.")
        XCTAssertEqual(APIClient.detalhe(Data(#"{"detail": [{"msg": "campo obrigatório"}]}"#.utf8), status: 422), "campo obrigatório")
    }
}

final class ServidorTests: XCTestCase {
    func testNormalizacaoDoEndereco() {
        XCTAssertEqual(Servidor.normalizar("srv123456.hstgr.cloud")?.absoluteString, "https://srv123456.hstgr.cloud")
        XCTAssertEqual(Servidor.normalizar("  HTTPS://Viajud.Exemplo.com.br/#intimacoes ")?.absoluteString, "https://viajud.exemplo.com.br")
        XCTAssertEqual(Servidor.normalizar("https://exemplo.com/viajud/")?.absoluteString, "https://exemplo.com/viajud")
        XCTAssertEqual(Servidor.normalizar("http://127.0.0.1:8765")?.absoluteString, "http://127.0.0.1:8765")
        XCTAssertNil(Servidor.normalizar(""))
        XCTAssertNil(Servidor.normalizar("ftp://exemplo.com"))
        XCTAssertNil(Servidor.normalizar("dois nomes"))
    }

    func testEnderecoDaVersaoWeb() {
        let base = URL(string: "https://viajud.exemplo.com.br")!
        XCTAssertEqual(Servidor.web(base).absoluteString, "https://viajud.exemplo.com.br/")
        XCTAssertEqual(Servidor.web(base, fragmento: "processo/12").absoluteString, "https://viajud.exemplo.com.br/#processo/12")
    }
}
