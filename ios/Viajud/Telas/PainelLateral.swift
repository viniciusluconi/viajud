import SwiftUI
import UIKit

// Navegação do app como no Claude: a conversa ocupa a tela e o resto (nova conversa, conversas, intimações, perfil e
// configurações) fica num painel lateral, aberto pelo botão no alto da tela. Sem a barra de abas embaixo, nada some
// quando o teclado do chat abre.

/// Estado compartilhado da navegação: o painel, a tela escolhida e a conversa aberta no chat (com a lista do painel).
@MainActor
@Observable
final class Navegacao {
    enum Destino: Hashable {
        case chat, intimacoes, calculos, aprendizado, configuracoes, perfil
    }

    var destino: Destino = .chat
    var painelAberto = false
    let lista = ChatListaModelo()
    var conversa = ConversaModelo()

    func abrirPainel() {
        // Fecha o teclado do chat, se estiver aberto: o painel ocupa a lateral da tela.
        UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
        withAnimation(.snappy(duration: 0.28)) { painelAberto = true }
    }

    func fecharPainel() {
        withAnimation(.snappy(duration: 0.28)) { painelAberto = false }
    }

    func ir(_ destino: Destino) {
        self.destino = destino
        fecharPainel()
    }

    /// Abre uma conversa no chat (nil: conversa nova).
    func abrirConversa(_ id: Int?, app: AppModel) {
        destino = .chat
        fecharPainel()
        if id == conversa.id { return }
        conversa.pausar()
        conversa = ConversaModelo(id: id)
        ligar(app)
    }

    /// A lista do painel se atualiza quando a conversa é criada, muda de título ou termina uma resposta.
    func ligar(_ app: AppModel) {
        conversa.aoMudar = { [lista, app] in
            Task { @MainActor in
                if let api = app.api { await lista.carregar(api) }
            }
        }
    }
}

/// Tela principal depois do login: o conteúdo escolhido e o painel lateral por cima, que abre pelo botão do menu.
struct PrincipalView: View {
    @Environment(AppModel.self) private var app
    @State private var nav = Navegacao()
    @State private var arrasto: CGFloat = 0

    var body: some View {
        GeometryReader { geo in
            let largura = min(geo.size.width * 0.84, 340)
            let aberto = nav.painelAberto
            let deslocamento = max(0, min(largura, (aberto ? largura : 0) + arrasto))
            ZStack(alignment: .leading) {
                conteudo
                    .offset(x: deslocamento)
                    .accessibilityHidden(aberto)
                    .overlay {
                        Color.black
                            .opacity(0.3 * deslocamento / largura)
                            .ignoresSafeArea()
                            .allowsHitTesting(aberto)
                            .onTapGesture { nav.fecharPainel() }
                            .accessibilityHidden(true)
                    }
                // Fechado, o painel sai da tela e da árvore de acessibilidade: deslocado para fora, os itens dele
                // continuavam visíveis ao VoiceOver e aos testes de interface (o "Intimações" do painel no lugar do
                // da página do processo).
                if aberto {
                    PainelLateralView(nav: nav)
                        .frame(width: largura)
                        .offset(x: deslocamento - largura)
                        .transition(.move(edge: .leading))
                }
            }
            .simultaneousGesture(
                DragGesture(minimumDistance: 15)
                    .onChanged { valor in
                        if nav.painelAberto { arrasto = min(0, valor.translation.width) }
                    }
                    .onEnded { valor in
                        if nav.painelAberto && valor.translation.width < -largura * 0.3 { nav.fecharPainel() }
                        withAnimation(.snappy(duration: 0.2)) { arrasto = 0 }
                    }
            )
        }
        .environment(nav)
        .onAppear { nav.ligar(app) }
    }

    @ViewBuilder
    private var conteudo: some View {
        switch nav.destino {
        case .chat:
            NavigationStack { ChatView() }
        case .intimacoes:
            NavigationStack {
                FilaView().toolbar { botaoPainel }
            }
        case .calculos:
            NavigationStack {
                CalculosView().toolbar { botaoPainel }
            }
        case .aprendizado:
            NavigationStack {
                AprendizadoView().toolbar { botaoPainel }
            }
        case .configuracoes:
            NavigationStack {
                ConfiguracoesView().toolbar { botaoPainel }
            }
        case .perfil:
            NavigationStack {
                PerfilView().toolbar { botaoPainel }
            }
        }
    }

    @ToolbarContentBuilder
    private var botaoPainel: some ToolbarContent {
        ToolbarItem(placement: .topBarLeading) {
            BotaoPainel()
        }
    }
}

/// Botão do menu (abre o painel lateral), no alto de cada tela.
struct BotaoPainel: View {
    @Environment(Navegacao.self) private var nav
    var identificador = "botaoPainel"

    var body: some View {
        Button {
            nav.abrirPainel()
        } label: {
            Label("Menu", systemImage: "line.3.horizontal")
        }
        .accessibilityIdentifier(identificador)
    }
}

/// O painel: nova conversa, as telas do app, a busca e a lista de conversas, e o usuário no rodapé.
struct PainelLateralView: View {
    @Environment(AppModel.self) private var app
    @Environment(\.openURL) private var abrirURL
    let nav: Navegacao

    @State private var busca = ""
    @State private var alvoRenomear: ConversaResumo?
    @State private var mostrandoRenomear = false
    @State private var novoTitulo = ""
    @State private var alvoApagar: ConversaResumo?
    @State private var mostrandoApagar = false

    var body: some View {
        let conversas = nav.lista.visiveis(busca: busca)
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                Text("Viajud").font(.title3.weight(.semibold))
                Spacer()
                Button {
                    nav.abrirConversa(nil, app: app)
                } label: {
                    Image(systemName: "square.and.pencil").font(.title3)
                }
                .accessibilityLabel("Nova conversa")
                .accessibilityIdentifier("painelNovaConversa")
            }
            .padding(.horizontal, 16)
            .padding(.top, 10)
            .padding(.bottom, 8)

            VStack(spacing: 2) {
                item("Chat", icone: "bubble.left.and.bubble.right", destino: .chat, id: "painel-chat")
                    .contextMenu {
                        Button { nav.abrirConversa(nil, app: app) } label: { Label("Nova conversa", systemImage: "square.and.pencil") }
                        Button { nav.ir(.chat) } label: { Label("Abrir o chat", systemImage: "arrow.right") }
                    }
                item("Intimações", icone: "tray.full", destino: .intimacoes, id: "painel-intimacoes")
                    .contextMenu {
                        Button { nav.ir(.intimacoes) } label: { Label("Abrir as intimações", systemImage: "arrow.right") }
                        Button {
                            Task {
                                do { try await app.api?.atualizarFila(sistemas: nil); nav.lista.aviso = "Atualizando as listas dos tribunais…" }
                                catch { nav.lista.aviso = error.localizedDescription }
                            }
                        } label: { Label("Atualizar todas as listas", systemImage: "arrow.clockwise") }
                        Button { nav.ir(.configuracoes) } label: { Label("Configurar acesso aos tribunais", systemImage: "gearshape") }
                    }
                item("Cálculos", icone: "function", destino: .calculos, id: "painel-calculos")
                item("Aprendizado", icone: "book", destino: .aprendizado, id: "painel-aprendizado")
                item("Configurações", icone: "gearshape", destino: .configuracoes, id: "painel-configuracoes")
                    .contextMenu {
                        Button { nav.ir(.configuracoes) } label: { Label("Abrir as configurações", systemImage: "arrow.right") }
                        if let servidor = app.servidor {
                            Button { abrirURL(Servidor.web(servidor, fragmento: "configuracoes")) } label: {
                                Label("Abrir na versão web", systemImage: "safari")
                            }
                        }
                    }
                item("Perfil", icone: "person.crop.circle", destino: .perfil, id: "painel-perfil")
            }
            .padding(.horizontal, 8)

            Divider().padding(.vertical, 8)

            HStack(spacing: 6) {
                Image(systemName: "magnifyingglass").foregroundStyle(.secondary)
                TextField("Buscar conversas", text: $busca)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
            }
            .font(.subheadline)
            .padding(.horizontal, 10)
            .padding(.vertical, 7)
            .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
            .padding(.horizontal, 12)

            Text("Conversas")
                .font(.caption.weight(.semibold))
                .foregroundStyle(.secondary)
                .padding(.horizontal, 16)
                .padding(.top, 12)
                .padding(.bottom, 4)

            ScrollView {
                LazyVStack(alignment: .leading, spacing: 0) {
                    if let erro = nav.lista.erro {
                        Label(erro, systemImage: "wifi.exclamationmark")
                            .font(.footnote)
                            .foregroundStyle(.red)
                            .padding(10)
                    }
                    ForEach(conversas) { c in
                        linha(c)
                    }
                    if nav.lista.carregou && conversas.isEmpty && nav.lista.erro == nil {
                        Text(busca.isEmpty ? "As conversas com a IA aparecem aqui." : "Nenhum título tem esse texto.")
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                            .padding(10)
                    }
                }
                .padding(.horizontal, 8)
            }
            .scrollDismissesKeyboard(.immediately)

            Divider()
            Button {
                nav.ir(.perfil)
            } label: {
                HStack(spacing: 10) {
                    Text(iniciais(app.usuario?.nome ?? ""))
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(.white)
                        .frame(width: 30, height: 30)
                        .background(Color.accentColor, in: Circle())
                    Text(app.usuario?.nome ?? "Perfil").font(.subheadline).lineLimit(1)
                    Spacer()
                    Image(systemName: "gearshape").foregroundStyle(.secondary)
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 10)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("painelUsuario")
        }
        .frame(maxHeight: .infinity, alignment: .top)
        .background(Color(.systemBackground).ignoresSafeArea())
        .overlay(alignment: .trailing) {
            Rectangle().fill(Color(.separator)).frame(width: 0.5).ignoresSafeArea()
        }
        // O painel só existe aberto: a lista se atualiza a cada abertura.
        .task { if let api = app.api { await nav.lista.carregar(api) } }
        .alert("Renomear conversa", isPresented: $mostrandoRenomear) {
            TextField("Título", text: $novoTitulo)
            Button("Cancelar", role: .cancel) {}
            Button("Salvar") {
                guard let c = alvoRenomear, let api = app.api else { return }
                let titulo = novoTitulo
                Task {
                    if await nav.lista.renomear(api, c.id, titulo: titulo), nav.conversa.id == c.id {
                        nav.conversa.titulo = titulo.trimmingCharacters(in: .whitespacesAndNewlines)
                    }
                }
            }
        }
        .confirmationDialog("Apagar a conversa?", isPresented: $mostrandoApagar, titleVisibility: .visible) {
            Button("Apagar", role: .destructive) {
                guard let c = alvoApagar, let api = app.api else { return }
                Task {
                    if await nav.lista.apagar(api, c.id), nav.conversa.id == c.id {
                        nav.abrirConversa(nil, app: app)
                    }
                }
            }
        } message: {
            Text("As mensagens e os anexos desta conversa serão apagados.")
        }
        .alert("Viajud", isPresented: Binding(get: { nav.lista.aviso != nil }, set: { if !$0 { nav.lista.aviso = nil } })) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(nav.lista.aviso ?? "")
        }
    }

    private func item(_ titulo: String, icone: String, destino: Navegacao.Destino, id: String) -> some View {
        let atual = nav.destino == destino
        return Button {
            nav.ir(destino)
        } label: {
            Label(titulo, systemImage: icone)
                .font(.body.weight(atual ? .semibold : .regular))
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 10)
                .padding(.vertical, 9)
                .background(atual ? Color(.secondarySystemFill) : Color.clear,
                            in: RoundedRectangle(cornerRadius: 9, style: .continuous))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier(id)
    }

    private func linha(_ c: ConversaResumo) -> some View {
        let atual = nav.destino == .chat && c.id == nav.conversa.id
        return Button {
            nav.abrirConversa(c.id, app: app)
        } label: {
            HStack(spacing: 8) {
                Text(c.titulo.isEmpty ? "Conversa sem título" : c.titulo)
                    .font(.subheadline.weight(atual ? .semibold : .regular))
                    .lineLimit(1)
                Spacer(minLength: 4)
                if c.emAndamento {
                    ProgressView().controlSize(.mini)
                }
            }
            .padding(.horizontal, 10)
            .padding(.vertical, 9)
            .background(atual ? Color(.secondarySystemFill) : Color.clear,
                        in: RoundedRectangle(cornerRadius: 9, style: .continuous))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("conversa-\(c.id)")
        .contextMenu {
            Button {
                nav.abrirConversa(c.id, app: app)
            } label: {
                Label("Abrir", systemImage: "arrow.right")
            }
            if let servidor = app.servidor {
                Button {
                    UIPasteboard.general.string = Servidor.web(servidor, fragmento: "chat/\(c.id)").absoluteString
                    nav.lista.aviso = "Link da conversa copiado."
                } label: {
                    Label("Copiar link", systemImage: "link")
                }
            }
            Divider()
            Button {
                alvoRenomear = c
                novoTitulo = c.titulo
                mostrandoRenomear = true
            } label: {
                Label("Renomear", systemImage: "pencil")
            }
            Button(role: .destructive) {
                alvoApagar = c
                mostrandoApagar = true
            } label: {
                Label("Apagar", systemImage: "trash")
            }
        }
    }

    private func iniciais(_ nome: String) -> String {
        let letras = nome.split(separator: " ").prefix(2).compactMap { $0.first.map(String.init) }
        return letras.joined().uppercased()
    }
}
