import Foundation
import Observation

/// Estado do aplicativo: servidor do escritório, sessão e usuário conectado.
@MainActor
@Observable
final class AppModel {
    enum Fase: Equatable {
        case carregando
        case servidor
        case login
        case conectado
    }

    private static let chaveServidor = "servidor"

    var fase: Fase = .carregando
    var servidor: URL?
    var usuario: Usuario?
    var versaoServidor: String?
    var temUsuario = true
    var aviso: String?
    private(set) var api: APIClient?

    private let padroes: UserDefaults

    init(padroes: UserDefaults = .standard) {
        self.padroes = padroes
        let argumentos = ProcessInfo.processInfo.arguments
        if argumentos.contains("-resetar") {
            padroes.removeObject(forKey: Self.chaveServidor)
            HTTPCookieStorage.shared.cookies?.forEach(HTTPCookieStorage.shared.deleteCookie)
        }
        if let salvo = padroes.string(forKey: Self.chaveServidor), let url = Servidor.normalizar(salvo) {
            configurar(url)
        }
    }

    /// Endereço sugerido na primeira tela (usado pelos testes de interface).
    var servidorSugerido: String {
        servidor?.absoluteString ?? ProcessInfo.processInfo.environment["VIAJUD_SERVIDOR"] ?? ""
    }

    func iniciar() async {
        guard let api else {
            fase = .servidor
            return
        }
        do {
            let estado = try await api.estadoInicial()
            aplicar(estado)
        } catch {
            // Sem conexão: vai para o login, que mostra o erro e permite trocar o servidor.
            aviso = error.localizedDescription
            fase = .login
        }
    }

    func definirServidor(_ texto: String) async throws {
        guard let url = Servidor.normalizar(texto) else {
            throw ErroAPI(status: 0, mensagem: "Informe o endereço do servidor, como viajud.seuescritorio.com.br.")
        }
        let cliente = APIClient(base: url)
        let estado = try await cliente.estadoInicial()
        configurar(url)
        padroes.set(url.absoluteString, forKey: Self.chaveServidor)
        aplicar(estado)
    }

    func entrar(login: String, senha: String) async throws {
        guard let api else { throw ErroAPI(status: 0, mensagem: "Informe o servidor.") }
        let l = login.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !l.isEmpty, !senha.isEmpty else {
            throw ErroAPI(status: 0, mensagem: "Informe o usuário e a senha.")
        }
        try await api.entrar(login: l, senha: senha)
        let estado = try await api.estadoInicial()
        guard estado.usuario != nil else {
            throw ErroAPI(status: 0, mensagem: "O servidor não manteve a sessão. Confira se o endereço usa HTTPS.")
        }
        aviso = nil
        aplicar(estado)
    }

    func sair() async {
        try? await api?.sair()
        usuario = nil
        fase = .login
    }

    func trocarServidor() {
        Task { try? await api?.sair() }
        padroes.removeObject(forKey: Self.chaveServidor)
        usuario = nil
        api = nil
        fase = .servidor
    }

    func sessaoExpirou() {
        guard fase == .conectado else { return }
        usuario = nil
        aviso = "Sua sessão terminou. Entre de novo."
        fase = .login
    }

    private func configurar(_ url: URL) {
        servidor = url
        let cliente = APIClient(base: url)
        cliente.aoExpirar = { [weak self] in
            Task { @MainActor in self?.sessaoExpirou() }
        }
        api = cliente
    }

    private func aplicar(_ estado: EstadoInicial) {
        versaoServidor = estado.versao
        temUsuario = estado.temUsuario
        usuario = estado.usuario
        fase = estado.usuario == nil ? .login : .conectado
    }
}
