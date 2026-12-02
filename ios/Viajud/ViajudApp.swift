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

// PrincipalView (o chat com o painel lateral) fica em Telas/PainelLateral.swift.
