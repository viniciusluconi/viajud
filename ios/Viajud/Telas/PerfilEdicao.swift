import SwiftUI

// Perfil editável, como em "Meu perfil" na web: nome e usuário, troca de senha e saída dos outros aparelhos.

extension APIClient {
    func alterarPerfil(nome: String, login: String) async throws -> Perfil {
        try await enviar("PATCH", "/api/perfil", corpo: ["nome": nome, "login": login])
    }

    func trocarSenha(atual: String, nova: String) async throws {
        let _: RespostaLivre = try await enviar("POST", "/api/senha", corpo: ["atual": atual, "nova": nova])
    }

    func encerrarOutrasSessoes() async throws {
        let _: RespostaLivre = try await enviar("POST", "/api/perfil/sessoes/encerrar", corpo: [:])
    }
}

/// Seções editáveis do perfil, na lista da tela Perfil.
struct PerfilEdicaoSecoes: View {
    @Environment(AppModel.self) private var app
    /// Chamado depois de uma alteração, para a tela recarregar o perfil (sessões, último acesso).
    let atualizado: () -> Void

    @State private var nome = ""
    @State private var login = ""
    @State private var senhaAtual = ""
    @State private var senhaNova = ""
    @State private var ocupado = false
    @State private var aviso: String?
    @State private var confirmarEncerrar = false

    var body: some View {
        Group {
            Section {
                TextField("Nome", text: $nome)
                    .textContentType(.name)
                    .accessibilityIdentifier("perfilNome")
                TextField("Usuário", text: $login)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .textContentType(.username)
                    .accessibilityIdentifier("perfilLogin")
                Button("Salvar dados") { Task { await salvarDados() } }
                    .disabled(ocupado || nome.trimmingCharacters(in: .whitespaces).isEmpty
                              || login.trimmingCharacters(in: .whitespaces).isEmpty)
            } header: {
                Text("Dados pessoais")
            } footer: {
                Text("O nome aparece no menu, na coluna Responsável e no histórico das peças. O usuário é usado para entrar no sistema (uma palavra só, sem espaços).")
            }
            Section {
                SecureField("Senha atual", text: $senhaAtual).textContentType(.password)
                SecureField("Nova senha", text: $senhaNova).textContentType(.newPassword)
                Button("Trocar senha") { Task { await trocarSenha() } }
                    .disabled(ocupado || senhaAtual.isEmpty || senhaNova.count < 6)
            } header: {
                Text("Senha")
            } footer: {
                Text("Mínimo de 6 caracteres. Ao trocar a senha, as sessões dos outros aparelhos são encerradas.")
            }
            Section {
                Button("Sair dos outros aparelhos", role: .destructive) { confirmarEncerrar = true }
                    .disabled(ocupado)
            } footer: {
                Text("Entrou num computador e não clicou em Sair? Encerre as outras sessões; esta continua aberta.")
            }
        }
        .onAppear {
            if nome.isEmpty, let u = app.usuario {
                nome = u.nome
                login = u.login
            }
        }
        .confirmationDialog("Encerrar as sessões dos outros aparelhos?", isPresented: $confirmarEncerrar, titleVisibility: .visible) {
            Button("Encerrar", role: .destructive) { Task { await encerrar() } }
        }
        .alert("Viajud", isPresented: Binding(get: { aviso != nil }, set: { if !$0 { aviso = nil } })) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(aviso ?? "")
        }
    }

    private func salvarDados() async {
        guard let api = app.api else { return }
        ocupado = true
        defer { ocupado = false }
        do {
            let p = try await api.alterarPerfil(nome: nome.trimmingCharacters(in: .whitespaces),
                                                login: login.trimmingCharacters(in: .whitespaces))
            app.usuario = Usuario(id: p.id, nome: p.nome, login: p.login, admin: p.admin)
            aviso = "Dados salvos."
            atualizado()
        } catch {
            aviso = error.localizedDescription
        }
    }

    private func trocarSenha() async {
        guard let api = app.api else { return }
        ocupado = true
        defer { ocupado = false }
        do {
            try await api.trocarSenha(atual: senhaAtual, nova: senhaNova)
            senhaAtual = ""
            senhaNova = ""
            aviso = "Senha trocada. As sessões dos outros aparelhos foram encerradas."
            atualizado()
        } catch {
            aviso = error.localizedDescription
        }
    }

    private func encerrar() async {
        guard let api = app.api else { return }
        ocupado = true
        defer { ocupado = false }
        do {
            try await api.encerrarOutrasSessoes()
            aviso = "As outras sessões foram encerradas."
            atualizado()
        } catch {
            aviso = error.localizedDescription
        }
    }
}
