import SwiftUI

struct PerfilView: View {
    @Environment(AppModel.self) private var app
    @State private var perfil: Perfil?
    @State private var confirmarSaida = false

    private var versaoApp: String {
        let info = Bundle.main.infoDictionary
        let v = info?["CFBundleShortVersionString"] as? String ?? "?"
        let b = info?["CFBundleVersion"] as? String ?? "?"
        return "\(v) (\(b))"
    }

    var body: some View {
        List {
            if let u = app.usuario {
                Section {
                    HStack(spacing: 14) {
                        Text(iniciais(u.nome))
                            .font(.headline)
                            .foregroundStyle(.white)
                            .frame(width: 48, height: 48)
                            .background(Color.accentColor, in: Circle())
                        VStack(alignment: .leading) {
                            Text(u.nome).font(.headline).accessibilityIdentifier("nomeUsuario")
                            Text(u.admin ? "Administrador" : "Usuário da equipe").font(.subheadline).foregroundStyle(.secondary)
                        }
                    }
                    .padding(.vertical, 4)
                    LabeledContent("Usuário", value: u.login)
                    if let acesso = Datas.instante(perfil?.ultimoAcesso) {
                        LabeledContent("Último acesso", value: acesso)
                    }
                    if let n = perfil?.sessoes {
                        LabeledContent("Aparelhos conectados", value: String(n))
                    }
                }
            }
            PerfilEdicaoSecoes { Task { perfil = try? await app.api?.perfil() } }
            Section("Servidor") {
                if let s = app.servidor {
                    LabeledContent("Endereço", value: s.host() ?? s.absoluteString)
                    Link(destination: Servidor.web(s)) {
                        Label("Abrir a versão web", systemImage: "safari")
                    }
                }
                if let v = app.versaoServidor { LabeledContent("Versão do servidor", value: v) }
                LabeledContent("Versão do app", value: versaoApp)
            }
            Section {
                Text("As configurações do escritório (tribunais, IA, geração, equipe e certificado) ficam no menu › Configurações.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
            Section {
                Button("Sair", role: .destructive) { confirmarSaida = true }
                    .accessibilityIdentifier("botaoSair")
                Button("Trocar de servidor") { app.trocarServidor() }
            }
        }
        .navigationTitle("Perfil")
        .task { perfil = try? await app.api?.perfil() }
        .confirmationDialog("Sair do Viajud neste aparelho?", isPresented: $confirmarSaida, titleVisibility: .visible) {
            Button("Sair", role: .destructive) { Task { await app.sair() } }
                .accessibilityIdentifier("confirmarSair")
        }
    }

    private func iniciais(_ nome: String) -> String {
        let palavras = nome.split(separator: " ")
        let primeira = palavras.first.map { String($0.prefix(1)) } ?? ""
        let ultima = palavras.count > 1 ? palavras.last.map { String($0.prefix(1)) } ?? "" : ""
        return (primeira + ultima).uppercased()
    }
}
