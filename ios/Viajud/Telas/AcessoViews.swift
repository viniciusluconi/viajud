import SwiftUI

struct Monograma: View {
    var body: some View {
        Text("VJ")
            .font(.system(size: 30, weight: .semibold))
            .foregroundStyle(.white)
            .frame(width: 72, height: 72)
            .background(Color.accentColor, in: RoundedRectangle(cornerRadius: 18, style: .continuous))
            .accessibilityHidden(true)
    }
}

/// Primeira tela: o endereço do servidor do escritório (a VPS onde o Viajud está instalado).
struct ServidorView: View {
    @Environment(AppModel.self) private var modelo
    @State private var endereco = ""
    @State private var erro: String?
    @State private var conectando = false

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    VStack(spacing: 12) {
                        Monograma()
                        Text("Viajud").font(.title.weight(.semibold))
                        Text("Informe o endereço do servidor do escritório, o mesmo usado no navegador.")
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                            .multilineTextAlignment(.center)
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 8)
                    .listRowBackground(Color.clear)
                }
                Section {
                    TextField("viajud.seuescritorio.com.br", text: $endereco)
                        .keyboardType(.URL)
                        .textContentType(.URL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .submitLabel(.continue)
                        .onSubmit(continuar)
                        .accessibilityIdentifier("campoServidor")
                } header: {
                    Text("Servidor")
                } footer: {
                    if let erro {
                        Text(erro).foregroundStyle(.red).accessibilityIdentifier("erroServidor")
                    } else {
                        Text("Exemplo: srv123456.hstgr.cloud. A conexão usa HTTPS.")
                    }
                }
                Section {
                    Button(action: continuar) {
                        HStack {
                            Spacer()
                            if conectando { ProgressView() } else { Text("Continuar").bold() }
                            Spacer()
                        }
                    }
                    .disabled(conectando || endereco.trimmingCharacters(in: .whitespaces).isEmpty)
                    .accessibilityIdentifier("botaoContinuar")
                }
            }
            .navigationTitle("Conectar")
            .navigationBarTitleDisplayMode(.inline)
            .onAppear { if endereco.isEmpty { endereco = modelo.servidorSugerido } }
        }
    }

    private func continuar() {
        guard !conectando else { return }
        conectando = true
        erro = nil
        Task {
            do {
                try await modelo.definirServidor(endereco)
            } catch {
                erro = error.localizedDescription
            }
            conectando = false
        }
    }
}

struct LoginView: View {
    @Environment(AppModel.self) private var modelo
    @State private var login = ""
    @State private var senha = ""
    @State private var erro: String?
    @State private var entrando = false
    @FocusState private var foco: Campo?

    enum Campo { case login, senha }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    VStack(spacing: 12) {
                        Monograma()
                        Text("Entrar no Viajud").font(.title2.weight(.semibold))
                        if let servidor = modelo.servidor {
                            Text(servidor.host() ?? servidor.absoluteString)
                                .font(.footnote.monospaced())
                                .foregroundStyle(.secondary)
                        }
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 8)
                    .listRowBackground(Color.clear)
                }
                if !modelo.temUsuario {
                    Section {
                        Text("Este servidor ainda não tem usuários. Crie o primeiro (o administrador) pela versão web e volte aqui.")
                        if let servidor = modelo.servidor {
                            Link("Abrir a versão web", destination: Servidor.web(servidor))
                        }
                    }
                }
                Section {
                    TextField("Usuário", text: $login)
                        .textContentType(.username)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .focused($foco, equals: .login)
                        .submitLabel(.next)
                        .onSubmit { foco = .senha }
                        .accessibilityIdentifier("campoUsuario")
                    SecureField("Senha", text: $senha)
                        .textContentType(.password)
                        .focused($foco, equals: .senha)
                        .submitLabel(.go)
                        .onSubmit(entrar)
                        .accessibilityIdentifier("campoSenha")
                } footer: {
                    if let mensagem = erro ?? modelo.aviso {
                        Text(mensagem).foregroundStyle(.red).accessibilityIdentifier("erroLogin")
                    }
                }
                Section {
                    Button(action: entrar) {
                        HStack {
                            Spacer()
                            if entrando { ProgressView() } else { Text("Entrar").bold() }
                            Spacer()
                        }
                    }
                    .disabled(entrando || login.isEmpty || senha.isEmpty)
                    .accessibilityIdentifier("botaoEntrar")
                }
                Section {
                    Button("Trocar de servidor", role: .destructive) { modelo.trocarServidor() }
                        .accessibilityIdentifier("botaoTrocarServidor")
                }
            }
            .navigationTitle("Login")
            .navigationBarTitleDisplayMode(.inline)
        }
    }

    private func entrar() {
        guard !entrando, !login.isEmpty, !senha.isEmpty else { return }
        entrando = true
        erro = nil
        Task {
            do {
                try await modelo.entrar(login: login, senha: senha)
                senha = ""
            } catch {
                erro = error.localizedDescription
            }
            entrando = false
        }
    }
}
