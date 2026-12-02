import SwiftUI

@main
struct ViajudApp: App {
    @State private var modelo = AppModel()

    var body: some Scene {
        WindowGroup {
            RaizView()
                .environment(modelo)
        }
    }
}

struct RaizView: View {
    @Environment(AppModel.self) private var modelo

    var body: some View {
        Group {
            switch modelo.fase {
            case .carregando:
                ProgressView("Conectando…")
                    .task { await modelo.iniciar() }
            case .servidor:
                ServidorView()
            case .login:
                LoginView()
            case .conectado:
                PrincipalView()
            }
        }
        .animation(.default, value: modelo.fase)
    }
}

struct PrincipalView: View {
    var body: some View {
        TabView {
            NavigationStack {
                ChatView()
            }
            .tabItem { Label("Chat", systemImage: "bubble.left.and.bubble.right") }

            NavigationStack {
                FilaView()
            }
            .tabItem { Label("Intimações", systemImage: "tray.full") }

            NavigationStack {
                PerfilView()
            }
            .tabItem { Label("Perfil", systemImage: "person.crop.circle") }
        }
    }
}
