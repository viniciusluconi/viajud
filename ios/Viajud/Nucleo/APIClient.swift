import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

struct ErroAPI: LocalizedError, Equatable {
    let status: Int
    let mensagem: String

    var errorDescription: String? { mensagem }

    static let sessaoExpirada = 401
}

enum Servidor {
    /// Endereço digitado ("srv123.hstgr.cloud", "https://viajud.exemplo.com.br/") como URL base do servidor.
    /// Sem esquema, usa HTTPS. A barra final, a consulta e o fragmento (`#intimacoes`) são descartados.
    static func normalizar(_ texto: String) -> URL? {
        var t = texto.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty, !t.contains(" ") else { return nil }
        if t.contains("://") {
            guard t.lowercased().hasPrefix("http://") || t.lowercased().hasPrefix("https://") else { return nil }
        } else {
            t = "https://" + t
        }
        guard var c = URLComponents(string: t), let host = c.host, !host.isEmpty,
              let esquema = c.scheme?.lowercased(), ["http", "https"].contains(esquema) else { return nil }
        c.scheme = esquema
        c.host = host.lowercased()
        c.query = nil
        c.fragment = nil
        c.user = nil
        c.password = nil
        while c.path.hasSuffix("/") { c.path.removeLast() }
        return c.url
    }

    /// Endereço da versão web numa página do app (ex.: o processo, para protocolar).
    static func web(_ base: URL, fragmento: String? = nil) -> URL {
        guard var c = URLComponents(url: base, resolvingAgainstBaseURL: false) else { return base }
        c.path = c.path.isEmpty ? "/" : c.path + "/"
        c.fragment = fragmento
        return c.url ?? base
    }
}

/// Cliente da API do servidor Viajud. A sessão é o cookie `viajud_sessao`, guardado pelo URLSession.
/// Todo pedido que altera dados leva o cabeçalho `X-Viajud: 1`, exigido pelo servidor (app/main.py, _seguranca).
final class APIClient: @unchecked Sendable {
    let base: URL
    let sessao: URLSession
    /// Chamado quando o servidor responde 401 (sessão expirada ou encerrada em outro aparelho).
    var aoExpirar: (@Sendable () -> Void)?

    static let decodificador: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        return d
    }()

    init(base: URL, sessao: URLSession = .shared) {
        self.base = base
        self.sessao = sessao
    }

    // MARK: acesso

    func estadoInicial() async throws -> EstadoInicial {
        try await get("/api/estado-inicial")
    }

    func entrar(login: String, senha: String) async throws {
        let _: RespostaOK = try await enviar("POST", "/api/login", corpo: ["login": login, "senha": senha], avisarExpirada: false)
    }

    func sair() async throws {
        let _: RespostaOK = try await enviar("POST", "/api/logout", corpo: [:], avisarExpirada: false)
    }

    func perfil() async throws -> Perfil {
        try await get("/api/perfil")
    }

    // MARK: intimações

    func fila(sistema: String) async throws -> RespostaFila {
        try await get("/api/fila", consulta: [URLQueryItem(name: "sistema", value: sistema)])
    }

    /// Relê a lista no tribunal. Sem sistemas, todos os configurados.
    func atualizarFila(sistemas: [String]?) async throws {
        var corpo: [String: Any] = [:]
        if let sistemas { corpo["sistemas"] = sistemas }
        let _: RespostaOK = try await enviar("POST", "/api/fila/atualizar", corpo: corpo)
    }

    /// Pedido de leitura feito pela própria tela ao abrir: o servidor só lê o que não acabou de ser lido.
    func atualizarFilaAutomatica() async throws {
        let _: RespostaOK = try await enviar("POST", "/api/fila/atualizar", corpo: ["automatico": true])
    }

    /// `modo`: "gerar" (baixa os autos e gera a peça) ou "coletar" (só baixa os autos).
    func processar(ids: [Int], modo: String, orientacao: String? = nil) async throws -> ResultadoProcessar {
        var corpo: [String: Any] = ["ids": ids, "modo": modo]
        if let orientacao { corpo["orientacao"] = orientacao }
        return try await enviar("POST", "/api/processar", corpo: corpo)
    }

    // MARK: processo

    func processo(_ id: Int) async throws -> DetalheProcesso {
        try await get("/api/processos/\(id)")
    }

    func assumir(_ id: Int, responsavelEsperado: Int?) async throws {
        let _: RespostaOK = try await enviar("POST", "/api/processos/\(id)/assumir",
                                             corpo: ["responsavel_esperado": responsavelEsperado.map { $0 as Any } ?? NSNull()])
    }

    func liberar(_ id: Int, responsavelEsperado: Int?) async throws {
        let _: RespostaOK = try await enviar("POST", "/api/processos/\(id)/liberar",
                                             corpo: ["responsavel_esperado": responsavelEsperado.map { $0 as Any } ?? NSNull()])
    }

    func cancelar(_ id: Int) async throws {
        let _: RespostaOK = try await enviar("POST", "/api/processos/\(id)/cancelar", corpo: [:])
    }

    func salvarOrientacao(_ id: Int, texto: String) async throws {
        let _: RespostaOK = try await enviar("POST", "/api/processos/\(id)/orientacao", corpo: ["texto": texto])
    }

    func ajustar(_ id: Int, adendo: String, salvarRegra: Bool) async throws -> ResultadoProcessar {
        try await enviar("POST", "/api/processos/\(id)/ajustar", corpo: ["adendo": adendo, "salvar_regra": salvarRegra])
    }

    // MARK: protocolo (Projudi)

    func previaProtocoloProjudi(_ id: Int) async throws -> PreviaProjudi {
        try await enviar("POST", "/api/fila/projudi/protocolos/previa", corpo: ["ids": [id]])
    }

    /// Lê o catálogo de movimentos no Projudi (o servidor abre o tribunal: até 90 s).
    func catalogoProjudi(_ id: Int) async throws -> CatalogoProjudi {
        try await enviar("POST", "/api/fila/projudi/protocolos/catalogo", corpo: ["id": id], tempoLimite: 150)
    }

    /// Põe o protocolo na fila do servidor, que assina os PDFs com o certificado da equipe e cumpre a intimação.
    /// `anexos`: os PDFs do aparelho já enviados (token) com a descrição; vão ao Projudi com o tipo «Outros».
    func protocolarProjudi(id: Int, versao: Int, assinatura: String, tipo: String, catalogoToken: String,
                           urgente: Bool, digital: String,
                           anexos: [(token: String, descricao: String)] = []) async throws -> ResultadoProtocoloProjudi {
        let item: [String: Any] = ["id": id, "versao": versao, "assinatura": assinatura, "tipo": tipo,
                                   "catalogo_token": catalogoToken, "urgente": urgente,
                                   "anexos": anexos.map { ["token": $0.token, "descricao": $0.descricao] }]
        return try await enviar("POST", "/api/fila/projudi/protocolos", corpo: ["itens": [item], "digital": digital])
    }

    /// Sobe um PDF do aparelho para o protocolo do Projudi e devolve o token usado no pedido.
    func enviarAnexoProjudi(_ id: Int, nome: String, dados: Data) async throws -> AnexoEnviado {
        try await enviarFormulario("/api/processos/\(id)/protocolo/anexos", campos: [],
                                   arquivos: [(campo: "arquivo", nome: nome, dados: dados)])
    }

    // MARK: protocolo (eproc)

    func previaProtocoloEproc(_ id: Int) async throws -> PreviaEproc {
        try await enviar("POST", "/api/fila/eproc/protocolos/previa", corpo: ["ids": [id]])
    }

    /// Consulta no eproc os prazos, os tipos de documento e os sigilos do evento (o servidor espera até 300 s).
    func opcoesEproc(_ id: Int, versao: Int, assinatura: String, evento: String) async throws -> OpcoesEproc {
        try await enviar("POST", "/api/processos/\(id)/eproc/opcoes",
                         corpo: ["versao": versao, "assinatura": assinatura, "evento": evento], tempoLimite: 330)
    }

    /// `pedido`: o JSON de `app/eproc.py` (Pedido). `anexos`: os PDFs escolhidos no aparelho, na ordem do pedido.
    func protocolarEproc(_ id: Int, pedido: [String: Any], anexos: [(nome: String, dados: Data)]) async throws {
        let json = String(decoding: try JSONSerialization.data(withJSONObject: pedido), as: UTF8.self)
        let _: RespostaOK = try await enviarFormulario("/api/processos/\(id)/eproc/protocolar", campos: [("pedido", json)],
                                                       arquivos: anexos.map { (campo: "anexos", nome: $0.nome, dados: $0.dados) })
    }

    // MARK: arquivos

    /// Arquivo gerado (peça, demonstrativo, relatório, pacote), em `/api/arquivos/<caminho>?ver=1`.
    func urlArquivo(_ caminho: String) -> URL {
        url(caminhoCodificado: "/api/arquivos/" + caminho.split(separator: "/").map { codificar(String($0)) }
            .joined(separator: "/"), consulta: [URLQueryItem(name: "ver", value: "1")])
    }

    /// Documento separado dos autos.
    func urlDocumento(processo: Int, nome: String) -> URL {
        url(caminhoCodificado: "/api/processos/\(processo)/documentos/" + codificar(nome), consulta: [])
    }

    func baixar(_ endereco: URL) async throws -> Data {
        var pedido = URLRequest(url: endereco)
        pedido.setValue("1", forHTTPHeaderField: "X-Viajud")
        return try await executar(pedido, avisarExpirada: true)
    }

    // MARK: base

    func get<T: Decodable>(_ caminho: String, consulta: [URLQueryItem] = []) async throws -> T {
        var pedido = URLRequest(url: url(caminhoCodificado: caminho, consulta: consulta))
        pedido.setValue("application/json", forHTTPHeaderField: "Accept")
        return try decodificar(try await executar(pedido, avisarExpirada: true))
    }

    /// `tempoLimite`: as consultas que abrem o tribunal no servidor (catálogo do Projudi, opções do eproc) demoram mais.
    func enviar<T: Decodable>(_ metodo: String, _ caminho: String, corpo: [String: Any],
                              avisarExpirada: Bool = true, tempoLimite: TimeInterval = 60) async throws -> T {
        var pedido = URLRequest(url: url(caminhoCodificado: caminho, consulta: []))
        pedido.httpMethod = metodo
        pedido.setValue("1", forHTTPHeaderField: "X-Viajud")
        pedido.setValue("application/json", forHTTPHeaderField: "Content-Type")
        pedido.setValue("application/json", forHTTPHeaderField: "Accept")
        pedido.httpBody = try JSONSerialization.data(withJSONObject: corpo)
        pedido.timeoutInterval = tempoLimite
        return try decodificar(try await executar(pedido, avisarExpirada: avisarExpirada))
    }

    /// Formulário multipart (`multipart/form-data`): campos de texto e arquivos.
    func enviarFormulario<T: Decodable>(_ caminho: String, campos: [(String, String)],
                                        arquivos: [(campo: String, nome: String, dados: Data)],
                                        tempoLimite: TimeInterval = 120) async throws -> T {
        let fronteira = "ViajudFronteira" + UUID().uuidString.replacingOccurrences(of: "-", with: "")
        var corpo = Data()
        func linha(_ texto: String) { corpo.append(Data((texto + "\r\n").utf8)) }
        func aspas(_ texto: String) -> String {
            texto.replacingOccurrences(of: "\"", with: "%22")
                .replacingOccurrences(of: "\r", with: "").replacingOccurrences(of: "\n", with: "")
        }
        for (nome, valor) in campos {
            linha("--" + fronteira)
            linha("Content-Disposition: form-data; name=\"\(aspas(nome))\"")
            linha("Content-Type: text/plain; charset=utf-8")
            linha("")
            linha(valor)
        }
        for a in arquivos {
            linha("--" + fronteira)
            linha("Content-Disposition: form-data; name=\"\(aspas(a.campo))\"; filename=\"\(aspas(a.nome))\"")
            linha("Content-Type: application/pdf")
            linha("")
            corpo.append(a.dados)
            linha("")
        }
        linha("--" + fronteira + "--")
        var pedido = URLRequest(url: url(caminhoCodificado: caminho, consulta: []))
        pedido.httpMethod = "POST"
        pedido.setValue("1", forHTTPHeaderField: "X-Viajud")
        pedido.setValue("multipart/form-data; boundary=" + fronteira, forHTTPHeaderField: "Content-Type")
        pedido.setValue("application/json", forHTTPHeaderField: "Accept")
        pedido.httpBody = corpo
        pedido.timeoutInterval = tempoLimite
        return try decodificar(try await executar(pedido, avisarExpirada: true))
    }

    private func decodificar<T: Decodable>(_ dados: Data) throws -> T {
        do {
            return try Self.decodificador.decode(T.self, from: dados)
        } catch {
            throw ErroAPI(status: 0, mensagem: "O servidor respondeu num formato inesperado. Confira se o endereço é o do Viajud.")
        }
    }

    private func executar(_ pedido: URLRequest, avisarExpirada: Bool) async throws -> Data {
        let dados: Data
        let resposta: URLResponse
        do {
            (dados, resposta) = try await sessao.data(for: pedido)
        } catch let erro as URLError where erro.code == .networkConnectionLost {
            // Conexão reaproveitada que o servidor já tinha fechado: o pedido não chegou a ser lido. Tenta uma vez.
            do {
                (dados, resposta) = try await sessao.data(for: pedido)
            } catch let erro as URLError {
                throw ErroAPI(status: 0, mensagem: Self.mensagem(erro))
            }
        } catch let erro as URLError {
            throw ErroAPI(status: 0, mensagem: Self.mensagem(erro))
        }
        guard let http = resposta as? HTTPURLResponse else {
            throw ErroAPI(status: 0, mensagem: "Resposta inválida do servidor.")
        }
        guard (200..<300).contains(http.statusCode) else {
            if http.statusCode == ErroAPI.sessaoExpirada && avisarExpirada { aoExpirar?() }
            throw ErroAPI(status: http.statusCode, mensagem: Self.detalhe(dados, status: http.statusCode))
        }
        return dados
    }

    /// Mensagem de erro do FastAPI (`{"detail": "..."}`) ou uma descrição pelo código HTTP.
    static func detalhe(_ dados: Data, status: Int) -> String {
        if let json = try? JSONSerialization.jsonObject(with: dados) as? [String: Any] {
            if let d = json["detail"] as? String, !d.isEmpty { return d }
            if let lista = json["detail"] as? [[String: Any]],
               let msg = lista.compactMap({ $0["msg"] as? String }).first { return msg }
        }
        switch status {
        case 401: return "Faça login para continuar."
        case 403: return "Acesso recusado pelo servidor."
        case 404: return "Não encontrado no servidor."
        case 429: return "Muitas tentativas. Aguarde alguns minutos."
        case 500...599: return "O servidor do Viajud está indisponível (erro \(status)). Tente de novo em instantes."
        default: return "Erro \(status) no servidor."
        }
    }

    static func mensagem(_ erro: URLError) -> String {
        switch erro.code {
        case .notConnectedToInternet:
            return "Sem conexão com a internet."
        case .networkConnectionLost:
            return "A conexão com o servidor caiu. Tente de novo."
        case .timedOut:
            return "O servidor demorou demais para responder."
        case .cannotFindHost, .dnsLookupFailed:
            return "Endereço do servidor não encontrado. Confira o domínio."
        case .cannotConnectToHost:
            return "Não foi possível conectar ao servidor. Confira o endereço e se o Viajud está no ar."
        case .appTransportSecurityRequiresSecureConnection:
            return "O servidor precisa usar HTTPS."
        case .serverCertificateUntrusted, .serverCertificateHasBadDate, .serverCertificateHasUnknownRoot,
             .serverCertificateNotYetValid, .secureConnectionFailed:
            return "O certificado HTTPS do servidor não é confiável. Use um domínio com certificado válido (o instalador gera um pelo Let's Encrypt)."
        case .cancelled:
            return "Cancelado."
        default:
            return erro.localizedDescription
        }
    }

    private func url(caminhoCodificado: String, consulta: [URLQueryItem]) -> URL {
        var c = URLComponents(url: base, resolvingAgainstBaseURL: false)!
        let prefixo = c.percentEncodedPath.hasSuffix("/") ? String(c.percentEncodedPath.dropLast()) : c.percentEncodedPath
        c.percentEncodedPath = prefixo + caminhoCodificado
        c.queryItems = consulta.isEmpty ? nil : consulta
        return c.url!
    }

    private func codificar(_ segmento: String) -> String {
        var permitidos = CharacterSet.urlPathAllowed
        permitidos.remove(charactersIn: "/;?#")
        return segmento.addingPercentEncoding(withAllowedCharacters: permitidos) ?? segmento
    }
}
