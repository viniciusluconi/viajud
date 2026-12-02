import PhotosUI
import SwiftUI
import UniformTypeIdentifiers
import VisionKit

// MARK: - Modelos

/// Conversas gerais do usuário (sem processo), para a lista.
@MainActor
@Observable
final class ChatListaModelo {
    var conversas: [ConversaResumo] = []
    var carregou = false
    var erro: String?
    var aviso: String?

    func carregar(_ api: APIClient) async {
        do {
            conversas = try await api.conversasChat().conversas
            erro = nil
        } catch {
            if !Task.isCancelled { erro = error.localizedDescription }
        }
        carregou = true
    }

    func visiveis(busca: String) -> [ConversaResumo] {
        let termo = Busca.normalizar(busca)
        guard !termo.isEmpty else { return conversas }
        return conversas.filter { Busca.normalizar($0.titulo).contains(termo) }
    }

    func renomear(_ api: APIClient, _ id: Int, titulo: String) async -> Bool {
        let t = titulo.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else { return false }
        do {
            try await api.renomearConversa(id, titulo: t)
            if let i = conversas.firstIndex(where: { $0.id == id }) { conversas[i].titulo = t }
            return true
        } catch {
            aviso = error.localizedDescription
            return false
        }
    }

    func apagar(_ api: APIClient, _ id: Int) async -> Bool {
        do {
            try await api.apagarConversa(id)
            conversas.removeAll { $0.id == id }
            return true
        } catch {
            aviso = error.localizedDescription
            return false
        }
    }
}

/// Uma conversa: mensagens, anexos pendentes, menções escolhidas e a resposta em tempo real.
@MainActor
@Observable
final class ConversaModelo {
    private static let idProvisorio = -1
    static let limiteAnexo = 25 * 1024 * 1024
    static let maximoAnexos = 10

    var id: Int?
    var titulo = "Nova conversa"
    var mensagens: [MensagemChat] = []
    var pendentes: [AnexoChat] = []
    var emAndamento = false
    var carregando = false
    var enviando = false
    var enviandoAnexos = 0
    var aviso: String?
    var disponivel = true
    var motivoIndisponivel = ""
    var resumo: ResumoDia?
    var rascunho = ""
    var mencoes: [MencaoChat] = []
    var sugestoesMencao: [ItemMencao] = []
    /// Muda a cada alteração das mensagens, para a tela acompanhar o fim da conversa.
    var mudancas = 0

    /// Chamado quando a conversa é criada, muda de título ou termina uma resposta (para atualizar a lista).
    @ObservationIgnored var aoMudar: (() -> Void)?
    @ObservationIgnored private var fluxo: Task<Void, Never>?

    init(id: Int? = nil) {
        self.id = id
        carregando = id != nil
    }

    var podeEnviar: Bool {
        disponivel && !emAndamento && !enviando && enviandoAnexos == 0
            && (!rascunho.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || !pendentes.isEmpty)
    }

    var termoMencao: String? { TextoChat.termoMencao(rascunho) }

    // MARK: carga

    /// Ao abrir (ou voltar para) a tela: disponibilidade do chat e a conversa, ou o resumo do dia numa conversa nova.
    func iniciar(_ api: APIClient) async {
        if let d = try? await api.chatDisponivel() {
            disponivel = d.ok
            motivoIndisponivel = d.motivo
        }
        if id != nil {
            await recarregar(api)
        } else if resumo == nil {
            resumo = try? await api.resumoChat()
        }
    }

    func recarregar(_ api: APIClient) async {
        guard let id else { return }
        do {
            let d = try await api.conversaChat(id)
            aplicar(d)
            if d.emAndamento {
                // A resposta em andamento é refeita do começo do fluxo.
                mensagens.append(MensagemChat(id: Self.idProvisorio, papel: "assistente"))
                acompanhar(api, desde: 0)
            }
        } catch {
            if !Task.isCancelled { aviso = error.localizedDescription }
        }
        carregando = false
    }

    private func aplicar(_ d: ConversaDetalhe) {
        id = d.id
        if !d.titulo.isEmpty { titulo = d.titulo }
        mensagens = d.mensagens
        pendentes = d.pendentes
        emAndamento = d.emAndamento
        mudancas += 1
    }

    /// Para de acompanhar a resposta (a tela saiu). Ela continua no servidor e é retomada ao voltar.
    func pausar() {
        fluxo?.cancel()
        fluxo = nil
    }

    private func garantirConversa(_ api: APIClient) async throws -> Int {
        if let id { return id }
        let d = try await api.criarConversa()
        id = d.id
        if !d.titulo.isEmpty { titulo = d.titulo }
        pendentes = d.pendentes
        aoMudar?()
        return d.id
    }

    // MARK: anexos

    func anexar(_ api: APIClient, nome: String, dados: Data, tipo: String) async {
        guard dados.count <= Self.limiteAnexo else {
            aviso = "\(nome) passa de 25 MB."
            return
        }
        guard pendentes.count + enviandoAnexos < Self.maximoAnexos else {
            aviso = "Envie no máximo \(Self.maximoAnexos) arquivos por mensagem."
            return
        }
        enviandoAnexos += 1
        defer { enviandoAnexos -= 1 }
        do {
            let cid = try await garantirConversa(api)
            let anexo = try await api.anexarChat(conversa: cid, nome: nome, dados: dados, tipo: tipo)
            pendentes.append(anexo)
        } catch {
            aviso = "Não foi possível enviar \(nome): \(error.localizedDescription)"
        }
    }

    func removerPendente(_ api: APIClient, _ anexo: AnexoChat) async {
        guard let id else { return }
        pendentes.removeAll { $0.id == anexo.id }
        do {
            try await api.removerAnexoChat(conversa: id, anexo: anexo.id)
        } catch {
            aviso = error.localizedDescription
            pendentes.append(anexo)
        }
    }

    // MARK: menções

    func buscarMencoes(_ api: APIClient, termo: String?) async {
        guard let termo else {
            sugestoesMencao = []
            return
        }
        try? await Task.sleep(for: .milliseconds(250))
        guard !Task.isCancelled else { return }
        let itens = (try? await api.mencoesChat(termo).itens) ?? []
        guard !Task.isCancelled else { return }
        sugestoesMencao = itens
    }

    func escolherMencao(_ item: ItemMencao) {
        guard let arroba = rascunho.lastIndex(of: "@") else { return }
        rascunho = String(rascunho[..<arroba]) + "@" + item.rotulo + " "
        if !mencoes.contains(where: { $0.tipo == item.tipo && $0.id == item.id }) {
            mencoes.append(MencaoChat(tipo: item.tipo, id: item.id, rotulo: item.rotulo))
        }
        sugestoesMencao = []
    }

    // MARK: envio e resposta

    func enviar(_ api: APIClient) async {
        guard podeEnviar else { return }
        let texto = rascunho.trimmingCharacters(in: .whitespacesAndNewlines)
        let usadas = mencoes.filter { texto.contains("@" + $0.rotulo) }
        enviando = true
        defer { enviando = false }
        do {
            let cid = try await garantirConversa(api)
            let r = try await api.enviarMensagemChat(conversa: cid, texto: texto, anexos: pendentes.map(\.id), mencoes: usadas)
            rascunho = ""
            mencoes = []
            sugestoesMencao = []
            pendentes = []
            if let m = r.mensagem { mensagens.append(m) }
            if let t = r.titulo, !t.isEmpty { titulo = t }
            emAndamento = true
            mensagens.append(MensagemChat(id: Self.idProvisorio, papel: "assistente"))
            mudancas += 1
            aoMudar?()
            acompanhar(api, desde: 0)
        } catch let erro as ErroAPI where erro.status == 409 {
            aviso = erro.mensagem
            await recarregar(api)
        } catch {
            aviso = error.localizedDescription
        }
    }

    func parar(_ api: APIClient) async {
        guard let id else { return }
        do {
            try await api.pararChat(id)
        } catch {
            aviso = error.localizedDescription
        }
    }

    private func acompanhar(_ api: APIClient, desde: Int) {
        fluxo?.cancel()
        fluxo = Task { [weak self] in
            await self?.lerEventos(api, desde: desde)
        }
    }

    private func lerEventos(_ api: APIClient, desde: Int) async {
        guard let cid = id else { return }
        var recebidos = desde
        var falhas = 0
        while !Task.isCancelled {
            do {
                for try await r in api.eventosChat(conversa: cid, desde: recebidos) {
                    recebidos = r.numero ?? (recebidos + 1)
                    falhas = 0
                    if r.evento.tipo == "fim" {
                        await terminar(api, mensagem: r.evento.mensagem)
                        return
                    }
                    aplicarEvento(r.evento)
                }
            } catch {
                if Task.isCancelled { return }
                if let e = error as? ErroAPI, [401, 403, 404].contains(e.status) {
                    emAndamento = false
                    removerProvisoria()
                    aviso = e.mensagem
                    return
                }
            }
            // O fluxo caiu antes do fim: retoma de onde parou.
            falhas += 1
            if falhas > 5 {
                emAndamento = false
                aviso = "A conexão com o servidor caiu durante a resposta. Abra a conversa de novo para ver o resultado."
                return
            }
            try? await Task.sleep(for: .seconds(Double(min(falhas, 4))))
        }
    }

    private func aplicarEvento(_ e: EventoChat) {
        switch e.tipo {
        case "texto":
            guard let t = e.texto, !t.isEmpty else { return }
            let i = indiceProvisoria()
            if let ultima = mensagens[i].partes.indices.last, mensagens[i].partes[ultima].tipo == "texto" {
                mensagens[i].partes[ultima].texto = (mensagens[i].partes[ultima].texto ?? "") + t
            } else {
                mensagens[i].partes.append(ParteChat(tipo: "texto", texto: t))
            }
        default:
            guard let p = e.parte else { return }
            let i = indiceProvisoria()
            if p.tipo == "peca", let pid = p.id, let j = mensagens[i].partes.firstIndex(where: { $0.tipo == "peca" && $0.id == pid }) {
                mensagens[i].partes[j] = p
            } else {
                mensagens[i].partes.append(p)
            }
        }
        mudancas += 1
    }

    private func terminar(_ api: APIClient, mensagem: MensagemChat?) async {
        if let m = mensagem {
            if let i = mensagens.lastIndex(where: { $0.id == Self.idProvisorio }) {
                mensagens[i] = m
            } else if !mensagens.contains(where: { $0.id == m.id }) {
                mensagens.append(m)
            }
            emAndamento = false
            mudancas += 1
        } else {
            // Sem a mensagem no evento (ex.: a resposta terminou enquanto o fluxo estava desligado): relê a conversa.
            await recarregar(api)
            emAndamento = false
        }
        aoMudar?()
    }

    private func indiceProvisoria() -> Int {
        if let i = mensagens.lastIndex(where: { $0.id == Self.idProvisorio }) { return i }
        mensagens.append(MensagemChat(id: Self.idProvisorio, papel: "assistente"))
        return mensagens.count - 1
    }

    private func removerProvisoria() {
        if let i = mensagens.lastIndex(where: { $0.id == Self.idProvisorio }), mensagens[i].partes.isEmpty {
            mensagens.remove(at: i)
        }
    }
}

// MARK: - Aba Chat

/// Aba Chat: a conversa aberta (uma nova, ao entrar) e a lista de conversas numa folha, como no app do Claude.
struct ChatView: View {
    @Environment(AppModel.self) private var app
    @State private var conversa = ConversaModelo()
    @State private var lista = ChatListaModelo()
    @State private var mostrandoLista = false

    var body: some View {
        ConversaView(modelo: conversa)
            .id(ObjectIdentifier(conversa))
            .navigationTitle(conversa.id == nil ? "Chat" : conversa.titulo)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button {
                        mostrandoLista = true
                    } label: {
                        Label("Conversas", systemImage: "list.bullet")
                    }
                    .accessibilityIdentifier("botaoConversas")
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button {
                        abrir(nil)
                    } label: {
                        Label("Nova conversa", systemImage: "square.and.pencil")
                    }
                    .disabled(conversa.id == nil)
                    .accessibilityIdentifier("botaoNovaConversa")
                }
            }
            .onAppear { configurar() }
            .sheet(isPresented: $mostrandoLista) {
                NavigationStack {
                    ListaConversasView(modelo: lista, atual: conversa.id, escolher: { id in
                        mostrandoLista = false
                        abrir(id)
                    }, aoRenomear: { id, titulo in
                        if conversa.id == id { conversa.titulo = titulo }
                    }, aoApagar: { id in
                        if conversa.id == id { abrir(nil) }
                    })
                }
                .environment(app)
            }
    }

    private func configurar() {
        conversa.aoMudar = { [lista, app] in
            Task { @MainActor in
                if let api = app.api { await lista.carregar(api) }
            }
        }
    }

    private func abrir(_ id: Int?) {
        if let id, id == conversa.id { return }
        conversa.pausar()
        conversa = ConversaModelo(id: id)
        configurar()
    }
}

// MARK: - Conversa

struct ConversaView: View {
    @Environment(AppModel.self) private var app
    @Bindable var modelo: ConversaModelo

    @State private var ditado = Ditado()
    @State private var escolhendoFotos = false
    @State private var fotos: [PhotosPickerItem] = []
    @State private var importando = false
    @State private var escaneando = false
    @FocusState private var focado: Bool

    private struct Sugestao: Hashable {
        let rotulo: String
        let texto: String
    }

    private static let sugestoes = [
        Sugestao(rotulo: "Intimações de hoje", texto: "Quais intimações chegaram hoje e o que cada uma pede?"),
        Sugestao(rotulo: "Prazos próximos", texto: "Quais prazos vencem nos próximos dias?"),
        Sugestao(rotulo: "Peças para conferir", texto: "Quais peças estão prontas para eu conferir?"),
        Sugestao(rotulo: "Falar de um processo", texto: "@"),
    ]

    var body: some View {
        comAnexos(conversa)
            .alert("Viajud", isPresented: Binding(get: { modelo.aviso != nil }, set: { if !$0 { modelo.aviso = nil } })) {
                Button("OK", role: .cancel) {}
            } message: {
                Text(modelo.aviso ?? "")
            }
    }

    private var conversa: some View {
        ScrollViewReader { leitor in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 18) {
                    if modelo.mensagens.isEmpty {
                        if modelo.carregando {
                            ProgressView().frame(maxWidth: .infinity).padding(.top, 40)
                        } else {
                            estadoVazio
                        }
                    }
                    ForEach(modelo.mensagens) { m in
                        if m.ehUsuario {
                            MensagemUsuarioView(mensagem: m, conversa: modelo.id)
                        } else {
                            MensagemAssistenteView(mensagem: m, respondendo: modelo.emAndamento && m.id < 0,
                                                   conversa: modelo.id)
                        }
                    }
                    Color.clear.frame(height: 1).id("fimDaConversa")
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 12)
            }
            .scrollDismissesKeyboard(.interactively)
            .defaultScrollAnchor(.bottom)
            .onChange(of: modelo.mudancas) { _, _ in
                leitor.scrollTo("fimDaConversa", anchor: .bottom)
            }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) { compositor }
        .task {
            if let api = app.api { await modelo.iniciar(api) }
        }
        .task(id: modelo.termoMencao) {
            if let api = app.api { await modelo.buscarMencoes(api, termo: modelo.termoMencao) }
        }
        .onDisappear {
            modelo.pausar()
            ditado.cancelar()
        }
        .onChange(of: ditado.erro) { _, novo in
            if let novo {
                modelo.aviso = novo
                ditado.erro = nil
            }
        }
    }

    /// Fotos, arquivos e escaneamento de documentos (botão "+").
    private func comAnexos(_ conteudo: some View) -> some View {
        conteudo
            .photosPicker(isPresented: $escolhendoFotos, selection: $fotos, maxSelectionCount: ConversaModelo.maximoAnexos,
                          matching: .images)
            .onChange(of: fotos) { _, itens in
                guard !itens.isEmpty else { return }
                fotos = []
                Task { await enviarFotos(itens) }
            }
            .fileImporter(isPresented: $importando, allowedContentTypes: Self.tiposAceitos, allowsMultipleSelection: true) { resultado in
                receberArquivos(resultado)
            }
            .fullScreenCover(isPresented: $escaneando) {
                ScannerDocumentos { paginas in
                    escaneando = false
                    Task { await enviarEscaneado(paginas) }
                } cancelar: {
                    escaneando = false
                }
                .ignoresSafeArea()
            }
    }

    // MARK: estado vazio

    private var estadoVazio: some View {
        VStack(alignment: .leading, spacing: 18) {
            VStack(alignment: .leading, spacing: 4) {
                Text(saudacao).font(.title2.weight(.semibold))
                Text("Pergunte sobre as intimações, os prazos e os processos do escritório. Use @ para citar um processo.")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
            }
            .padding(.top, 8)
            if let resumo = modelo.resumo {
                ResumoDiaView(resumo: resumo)
            }
            VStack(alignment: .leading, spacing: 8) {
                ForEach(Self.sugestoes, id: \.self) { s in
                    Button {
                        modelo.rascunho = s.texto
                        focado = true
                    } label: {
                        Text(s.rotulo)
                            .font(.subheadline)
                            .padding(.horizontal, 12)
                            .padding(.vertical, 7)
                            .background(Color(.secondarySystemFill), in: Capsule())
                    }
                    .buttonStyle(.plain)
                    .disabled(!modelo.disponivel)
                }
            }
            Text("Só você vê esta conversa. A IA pode errar: confira nos autos.")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
        .accessibilityIdentifier("chatVazio")
    }

    private var saudacao: String {
        let nome = app.usuario?.nome.split(separator: " ").first.map(String.init) ?? ""
        return nome.isEmpty ? "Olá!" : "Olá, \(nome)!"
    }

    // MARK: compositor

    private var compositor: some View {
        VStack(spacing: 8) {
            if !modelo.disponivel {
                Label(modelo.motivoIndisponivel.isEmpty ? "O chat está indisponível no servidor." : modelo.motivoIndisponivel,
                      systemImage: "exclamationmark.triangle.fill")
                    .font(.footnote)
                    .foregroundStyle(.orange)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            if !modelo.sugestoesMencao.isEmpty {
                ListaMencoesView(itens: Array(modelo.sugestoesMencao.prefix(6))) { item in
                    modelo.escolherMencao(item)
                }
            }
            if ditado.gravando {
                Label("Ouvindo… o áudio é transcrito no próprio iPhone. Toque no microfone para parar.", systemImage: "waveform")
                    .font(.caption)
                    .foregroundStyle(.red)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .accessibilityIdentifier("ditadoAtivo")
            }
            VStack(alignment: .leading, spacing: 6) {
                if !modelo.pendentes.isEmpty || modelo.enviandoAnexos > 0 {
                    pendentes
                }
                HStack(alignment: .bottom, spacing: 6) {
                    menuAnexos
                    TextField("Mensagem para a IA", text: $modelo.rascunho, axis: .vertical)
                        .lineLimit(1...6)
                        .focused($focado)
                        .padding(.vertical, 8)
                        .accessibilityIdentifier("campoMensagem")
                    Button {
                        Task { await ditado.alternar(textoAtual: modelo.rascunho) { texto in modelo.rascunho = texto } }
                    } label: {
                        Image(systemName: ditado.gravando ? "mic.fill" : "mic")
                            .font(.title3)
                            .foregroundStyle(ditado.gravando ? Color.red : Color.secondary)
                            .frame(width: 34, height: 36)
                    }
                    .accessibilityLabel(ditado.gravando ? "Parar o ditado" : "Ditar a mensagem")
                    .accessibilityIdentifier("botaoMicrofone")
                    if modelo.emAndamento {
                        Button {
                            Task { if let api = app.api { await modelo.parar(api) } }
                        } label: {
                            Image(systemName: "stop.circle.fill").font(.title).frame(height: 36)
                        }
                        .accessibilityLabel("Parar a resposta")
                        .accessibilityIdentifier("botaoParar")
                    } else {
                        Button {
                            ditado.parar()
                            Task { if let api = app.api { await modelo.enviar(api) } }
                        } label: {
                            Image(systemName: "arrow.up.circle.fill").font(.title).frame(height: 36)
                        }
                        .disabled(!modelo.podeEnviar)
                        .accessibilityLabel("Enviar")
                        .accessibilityIdentifier("botaoEnviar")
                    }
                }
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 4)
            .background(Color(.secondarySystemBackground), in: RoundedRectangle(cornerRadius: 22, style: .continuous))
        }
        .padding(.horizontal, 12)
        .padding(.top, 6)
        .padding(.bottom, 8)
        .background(.bar)
    }

    private var menuAnexos: some View {
        Menu {
            Button {
                escolhendoFotos = true
            } label: {
                Label("Fotos", systemImage: "photo.on.rectangle")
            }
            Button {
                importando = true
            } label: {
                Label("Arquivos", systemImage: "folder")
            }
            if VNDocumentCameraViewController.isSupported {
                Button {
                    escaneando = true
                } label: {
                    Label("Escanear documento", systemImage: "doc.viewfinder")
                }
            }
        } label: {
            Image(systemName: "plus")
                .font(.title3.weight(.medium))
                .frame(width: 34, height: 36)
        }
        .disabled(!modelo.disponivel || modelo.pendentes.count >= ConversaModelo.maximoAnexos)
        .accessibilityLabel("Anexar")
        .accessibilityIdentifier("botaoAnexar")
    }

    private var pendentes: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach(modelo.pendentes) { a in
                    HStack(spacing: 4) {
                        Image(systemName: AnexoChat.icone(a.tipo))
                        Text(a.nome).lineLimit(1).frame(maxWidth: 160)
                        Button {
                            Task { if let api = app.api { await modelo.removerPendente(api, a) } }
                        } label: {
                            Image(systemName: "xmark.circle.fill").foregroundStyle(.secondary)
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel("Remover \(a.nome)")
                    }
                    .font(.caption)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 5)
                    .background(Color(.tertiarySystemFill), in: Capsule())
                    .accessibilityIdentifier("anexoPendente")
                }
                if modelo.enviandoAnexos > 0 {
                    HStack(spacing: 4) {
                        ProgressView().controlSize(.mini)
                        Text("Enviando…")
                    }
                    .font(.caption)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 5)
                }
            }
            .padding(.horizontal, 4)
            .padding(.top, 6)
        }
    }

    // MARK: anexos

    private static let tiposAceitos: [UTType] = {
        var tipos: [UTType] = [.pdf, .image, .plainText, .text, .rtf, .commaSeparatedText]
        for ext in ["docx", "doc", "odt", "md"] {
            if let t = UTType(filenameExtension: ext) { tipos.append(t) }
        }
        return tipos
    }()

    private static func tipoMime(_ nome: String) -> String {
        let ext = (nome as NSString).pathExtension
        return UTType(filenameExtension: ext)?.preferredMIMEType ?? "application/octet-stream"
    }

    private static func agora() -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "pt_BR")
        f.dateFormat = "yyyy-MM-dd HH.mm.ss"
        return f.string(from: Date())
    }

    private func enviarFotos(_ itens: [PhotosPickerItem]) async {
        guard let api = app.api else { return }
        let carimbo = Self.agora()
        for (i, item) in itens.enumerated() {
            guard let dados = try? await item.loadTransferable(type: Data.self) else {
                modelo.aviso = "Não foi possível ler uma das fotos."
                continue
            }
            guard let jpeg = await Task.detached(operation: { ImagensChat.jpeg(dados) }).value else {
                modelo.aviso = "Não foi possível converter uma das fotos."
                continue
            }
            let nome = itens.count == 1 ? "Foto \(carimbo).jpg" : "Foto \(carimbo) (\(i + 1)).jpg"
            await modelo.anexar(api, nome: nome, dados: jpeg, tipo: "image/jpeg")
        }
    }

    private func receberArquivos(_ resultado: Result<[URL], Error>) {
        switch resultado {
        case let .failure(erro):
            modelo.aviso = erro.localizedDescription
        case let .success(urls):
            var lidos: [(nome: String, dados: Data)] = []
            for url in urls {
                let acesso = url.startAccessingSecurityScopedResource()
                defer { if acesso { url.stopAccessingSecurityScopedResource() } }
                do {
                    let dados = try Data(contentsOf: url)
                    lidos.append((nome: url.lastPathComponent, dados: dados))
                } catch {
                    modelo.aviso = "Não foi possível ler \(url.lastPathComponent)."
                }
            }
            guard let api = app.api, !lidos.isEmpty else { return }
            Task {
                for a in lidos {
                    await modelo.anexar(api, nome: a.nome, dados: a.dados, tipo: Self.tipoMime(a.nome))
                }
            }
        }
    }

    private func enviarEscaneado(_ paginas: [UIImage]) async {
        guard let api = app.api, !paginas.isEmpty else { return }
        let pdf = await Task.detached(operation: { ImagensChat.pdf(paginas) }).value
        await modelo.anexar(api, nome: "Documento escaneado.pdf", dados: pdf, tipo: "application/pdf")
    }
}

// MARK: - Lista de conversas

struct ListaConversasView: View {
    @Environment(AppModel.self) private var app
    @Environment(\.dismiss) private var fechar
    let modelo: ChatListaModelo
    let atual: Int?
    let escolher: (Int?) -> Void
    let aoRenomear: (Int, String) -> Void
    let aoApagar: (Int) -> Void

    @State private var busca = ""
    @State private var alvoRenomear: ConversaResumo?
    @State private var mostrandoRenomear = false
    @State private var novoTitulo = ""
    @State private var alvoApagar: ConversaResumo?
    @State private var mostrandoApagar = false

    var body: some View {
        let lista = modelo.visiveis(busca: busca)
        List {
            if let erro = modelo.erro {
                Label(erro, systemImage: "wifi.exclamationmark")
                    .font(.footnote)
                    .foregroundStyle(.red)
            }
            ForEach(lista) { c in
                Button {
                    escolher(c.id)
                } label: {
                    HStack(spacing: 10) {
                        VStack(alignment: .leading, spacing: 3) {
                            Text(c.titulo.isEmpty ? "Conversa sem título" : c.titulo)
                                .font(.body.weight(c.id == atual ? .semibold : .regular))
                                .lineLimit(2)
                            if let quando = Datas.instante(c.atualizadoEm ?? c.criadoEm) {
                                Text(quando).font(.caption).foregroundStyle(.secondary)
                            }
                        }
                        Spacer(minLength: 0)
                        if c.emAndamento {
                            ProgressView().controlSize(.small)
                        } else if c.id == atual {
                            Image(systemName: "checkmark").foregroundStyle(Color.accentColor)
                        }
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("conversa-\(c.id)")
                .swipeActions(edge: .trailing) {
                    Button(role: .destructive) {
                        pedirApagar(c)
                    } label: {
                        Label("Apagar", systemImage: "trash")
                    }
                    Button {
                        pedirRenomear(c)
                    } label: {
                        Label("Renomear", systemImage: "pencil")
                    }
                    .tint(.blue)
                }
                .contextMenu {
                    Button {
                        pedirRenomear(c)
                    } label: {
                        Label("Renomear", systemImage: "pencil")
                    }
                    Button(role: .destructive) {
                        pedirApagar(c)
                    } label: {
                        Label("Apagar", systemImage: "trash")
                    }
                }
            }
        }
        .listStyle(.plain)
        .overlay {
            if modelo.carregou && lista.isEmpty && modelo.erro == nil {
                ContentUnavailableView(
                    busca.isEmpty ? "Nenhuma conversa" : "Nada encontrado",
                    systemImage: busca.isEmpty ? "bubble.left.and.bubble.right" : "magnifyingglass",
                    description: Text(busca.isEmpty ? "As conversas com a IA aparecem aqui." : "Nenhum título tem esse texto.")
                )
            } else if !modelo.carregou {
                ProgressView()
            }
        }
        .searchable(text: $busca, placement: .navigationBarDrawer(displayMode: .always), prompt: "Buscar pelo título")
        .navigationTitle("Conversas")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .cancellationAction) {
                Button("Fechar") { fechar() }
            }
            ToolbarItem(placement: .primaryAction) {
                Button {
                    escolher(nil)
                } label: {
                    Label("Nova conversa", systemImage: "square.and.pencil")
                }
            }
        }
        .refreshable { if let api = app.api { await modelo.carregar(api) } }
        .task { if let api = app.api { await modelo.carregar(api) } }
        .alert("Renomear conversa", isPresented: $mostrandoRenomear) {
            TextField("Título", text: $novoTitulo)
            Button("Cancelar", role: .cancel) {}
            Button("Salvar") {
                guard let c = alvoRenomear, let api = app.api else { return }
                let titulo = novoTitulo
                Task {
                    if await modelo.renomear(api, c.id, titulo: titulo) {
                        aoRenomear(c.id, titulo.trimmingCharacters(in: .whitespacesAndNewlines))
                    }
                }
            }
        }
        .confirmationDialog("Apagar a conversa?", isPresented: $mostrandoApagar, titleVisibility: .visible) {
            Button("Apagar", role: .destructive) {
                guard let c = alvoApagar, let api = app.api else { return }
                Task {
                    if await modelo.apagar(api, c.id) { aoApagar(c.id) }
                }
            }
        } message: {
            Text("As mensagens e os anexos desta conversa serão apagados.")
        }
        .alert("Viajud", isPresented: Binding(get: { modelo.aviso != nil }, set: { if !$0 { modelo.aviso = nil } })) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(modelo.aviso ?? "")
        }
    }

    private func pedirRenomear(_ c: ConversaResumo) {
        alvoRenomear = c
        novoTitulo = c.titulo
        mostrandoRenomear = true
    }

    private func pedirApagar(_ c: ConversaResumo) {
        alvoApagar = c
        mostrandoApagar = true
    }
}
