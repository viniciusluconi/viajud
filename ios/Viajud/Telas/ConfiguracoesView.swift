import SwiftUI
import UniformTypeIdentifiers

// Configurações do escritório, como na versão web (web/app.js: paginaConfig, AREAS_CONFIG; web/ia.js).
// Os dados e a senha de cada pessoa ficam em Perfil. As áreas de administrador só aparecem para quem é administrador;
// para os demais, os campos ficam só para leitura, como na web.

// MARK: - Estado compartilhado

/// GET /api/config, lido uma vez e relido depois de cada alteração; as subtelas leem daqui.
@MainActor
@Observable
final class ConfigEstado {
    var dados: ConfigDados?
    var erro: String?
    var carregando = false

    func carregar(_ api: APIClient?) async {
        guard let api else { return }
        carregando = true
        do {
            dados = try await api.configuracoes()
            erro = nil
        } catch {
            if !Task.isCancelled { erro = error.localizedDescription }
        }
        carregando = false
    }
}

// MARK: - Tela principal

struct ConfiguracoesView: View {
    @Environment(AppModel.self) private var app
    @State private var estado = ConfigEstado()

    var body: some View {
        List {
            Section {
                NavigationLink {
                    ConfigTribunaisView(estado: estado)
                } label: {
                    ConfigItemArea(titulo: "Tribunais", detalhe: "Acesso aos tribunais, certificado do Projudi e atualização automática.",
                                   icone: "building.columns")
                }
                .accessibilityIdentifier("config-tribunais")

                NavigationLink {
                    ConfigIAView(estado: estado)
                } label: {
                    ConfigItemArea(titulo: "Inteligência artificial", detalhe: "Provedor de análise e conexões.", icone: "sparkles")
                }
                .accessibilityIdentifier("config-ia")

                NavigationLink {
                    ConfigGeracaoView(estado: estado)
                } label: {
                    ConfigItemArea(titulo: "Geração e cálculo", detalhe: "Peças, demonstrativo, índices e leitura dos autos.",
                                   icone: "doc.badge.gearshape")
                }
                .accessibilityIdentifier("config-geracao")

                if app.usuario?.admin == true {
                    NavigationLink {
                        ConfigEquipeView()
                    } label: {
                        ConfigItemArea(titulo: "Equipe", detalhe: "Usuários, funções e acessos.", icone: "person.3")
                    }
                    .accessibilityIdentifier("config-equipe")
                }
            } footer: {
                Text("Os seus dados e a sua senha ficam em Perfil.")
            }

            if let erro = estado.erro, estado.dados == nil {
                Section {
                    Label(erro, systemImage: "wifi.exclamationmark")
                        .foregroundStyle(.red)
                    Button("Tentar de novo") { Task { await estado.carregar(app.api) } }
                }
            }
        }
        .navigationTitle("Configurações")
        .task {
            if estado.dados == nil { await estado.carregar(app.api) }
        }
        .refreshable { await estado.carregar(app.api) }
    }
}

// MARK: - Componentes

private struct ConfigItemArea: View {
    let titulo: String
    let detalhe: String
    let icone: String

    var body: some View {
        Label {
            VStack(alignment: .leading, spacing: 2) {
                Text(titulo)
                Text(detalhe).font(.caption).foregroundStyle(.secondary)
            }
        } icon: {
            Image(systemName: icone)
        }
    }
}

fileprivate extension ConfigPonto {
    var cor: Color {
        switch self {
        case .ok: return .green
        case .erro: return .red
        case .atencao: return .orange
        }
    }
}

private struct ConfigPontoView: View {
    let ponto: ConfigPonto

    var body: some View {
        Circle()
            .fill(ponto.cor)
            .frame(width: 8, height: 8)
            .accessibilityHidden(true)
    }
}

/// Ponto colorido e texto da situação.
private struct ConfigSituacao: View {
    let ponto: ConfigPonto
    let texto: String

    var body: some View {
        HStack(spacing: 8) {
            ConfigPontoView(ponto: ponto)
            Text(texto)
        }
        .accessibilityElement(children: .combine)
    }
}

/// Rótulo pequeno acima do campo, como nos formulários da web.
private struct ConfigCampo<Campo: View>: View {
    let rotulo: String
    @ViewBuilder let campo: () -> Campo

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(rotulo).font(.caption).foregroundStyle(.secondary)
            campo()
        }
    }
}

/// Texto do botão com o indicador de andamento.
private struct ConfigRotuloOcupado: View {
    let texto: String
    let ocupado: Bool

    var body: some View {
        HStack {
            Text(texto)
            if ocupado {
                Spacer()
                ProgressView()
            }
        }
    }
}

/// Retorno das ações de IA, na linha abaixo dos botões (web/ia.js: data-ia-retorno).
private struct ConfigRetorno: Equatable {
    var texto: String
    var erro = false
}

private struct ConfigOpcao: Hashable {
    let valor: String
    let rotulo: String

    init(_ valor: String, _ rotulo: String) {
        self.valor = valor
        self.rotulo = rotulo
    }
}

/// Seletor de um valor de configuração; um valor salvo fora da lista continua visível.
private struct ConfigSeletor: View {
    let rotulo: String
    @Binding var valor: String
    let opcoes: [ConfigOpcao]

    var body: some View {
        Picker(rotulo, selection: $valor) {
            ForEach(todas, id: \.valor) { o in
                Text(o.rotulo).tag(o.valor)
            }
        }
    }

    private var todas: [ConfigOpcao] {
        opcoes.contains(where: { $0.valor == valor }) ? opcoes : opcoes + [ConfigOpcao(valor, valor)]
    }
}

/// Número inteiro com faixa, como os campos numéricos da web.
private struct ConfigNumero: View {
    let rotulo: String
    var ajuda: String?
    @Binding var valor: Int
    let faixa: ClosedRange<Int>
    var passo = 1

    var body: some View {
        Stepper(value: $valor, in: faixa, step: passo) {
            VStack(alignment: .leading, spacing: 2) {
                Text(rotulo)
                Text(valor.formatted()).font(.callout.monospacedDigit()).foregroundStyle(.secondary)
                if let ajuda {
                    Text(ajuda).font(.caption).foregroundStyle(.secondary)
                }
            }
        }
    }
}

/// Mostra o conteúdo quando /api/config já foi lido; senão, o carregamento ou o erro.
private struct ConfigCarregado<Conteudo: View>: View {
    @Environment(AppModel.self) private var app
    let estado: ConfigEstado
    @ViewBuilder let conteudo: (ConfigDados) -> Conteudo

    var body: some View {
        if let d = estado.dados {
            conteudo(d)
        } else if let erro = estado.erro {
            ContentUnavailableView {
                Label("Não foi possível exibir as configurações", systemImage: "exclamationmark.triangle")
            } description: {
                Text(erro)
            } actions: {
                Button("Tentar de novo") { Task { await estado.carregar(app.api) } }
            }
        } else {
            ProgressView("Carregando as configurações…")
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .task { await estado.carregar(app.api) }
        }
    }
}

/// Parte que ficou só na versão web.
private struct ConfigAbrirWeb: View {
    @Environment(AppModel.self) private var app
    @Environment(\.openURL) private var abrirURL
    let fragmento: String
    let texto: String

    var body: some View {
        if let servidor = app.servidor {
            Section {
                Button {
                    abrirURL(Servidor.web(servidor, fragmento: fragmento))
                } label: {
                    Label("Abrir na versão web", systemImage: "safari")
                }
            } footer: {
                Text(texto)
            }
        }
    }
}

fileprivate extension View {
    func configAviso(_ aviso: Binding<String?>) -> some View {
        alert("Viajud", isPresented: Binding(get: { aviso.wrappedValue != nil }, set: { if !$0 { aviso.wrappedValue = nil } })) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(aviso.wrappedValue ?? "")
        }
    }
}

// MARK: - Tribunais

private struct ConfigTribunaisView: View {
    @Environment(AppModel.self) private var app
    let estado: ConfigEstado

    var body: some View {
        ConfigCarregado(estado: estado) { d in
            List {
                Section {
                    ForEach(d.ordemSistemas, id: \.self) { s in
                        NavigationLink {
                            ConfigTribunalView(estado: estado, sistema: s)
                        } label: {
                            VStack(alignment: .leading, spacing: 3) {
                                Text(ConfigTribunal.rotulo(s))
                                HStack(spacing: 6) {
                                    ConfigPontoView(ponto: d.estadoAcesso(s).ponto)
                                    Text(d.resumoAcesso(s)).font(.caption).foregroundStyle(.secondary)
                                }
                            }
                            .accessibilityElement(children: .combine)
                        }
                        .accessibilityIdentifier("config-tribunal-\(s)")
                    }
                } header: {
                    Text("Acesso aos tribunais")
                }

                Section {
                    if d.admin {
                        NavigationLink {
                            ConfigAtualizacaoView(estado: estado)
                        } label: {
                            rotuloAtualizacao(d)
                        }
                        .accessibilityIdentifier("config-atualizacao")
                    } else {
                        rotuloAtualizacao(d)
                    }
                } header: {
                    Text("Intimações")
                } footer: {
                    if !d.admin { Text("Só o administrador altera.") }
                }
            }
            .refreshable { await estado.carregar(app.api) }
        }
        .navigationTitle("Tribunais")
    }

    private func rotuloAtualizacao(_ d: ConfigDados) -> some View {
        Label {
            VStack(alignment: .leading, spacing: 2) {
                Text("Atualização automática")
                Text(d.resumoAtualizacao).font(.caption).foregroundStyle(.secondary)
            }
        } icon: {
            Image(systemName: "arrow.clockwise.circle")
        }
    }
}

private struct ConfigTribunalView: View {
    let estado: ConfigEstado
    let sistema: String

    var body: some View {
        ConfigCarregado(estado: estado) { d in
            ConfigTribunalForm(estado: estado, sistema: sistema, dados: d)
        }
        .navigationTitle(ConfigTribunal.rotulo(sistema))
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// O .pfx escolhido no aparelho, antes do envio.
private struct ConfigArquivoPFX {
    let nome: String
    let dados: Data
}

/// Acesso a um tribunal (web/app.js: cartaoSistema) e, no Projudi, o certificado digital da equipe.
private struct ConfigTribunalForm: View {
    @Environment(AppModel.self) private var app
    @Environment(\.openURL) private var abrirURL
    let estado: ConfigEstado
    let sistema: String
    let dados: ConfigDados

    @State private var usuario = ""
    @State private var senha = ""
    @State private var totp = ""
    @State private var url: String
    @State private var sociedade: Bool
    @State private var salvando = false
    @State private var testando = false
    @State private var confirmarRemocao = false
    @State private var aviso: String?

    // Certificado (só no Projudi)
    @State private var importando = false
    @State private var pfx: ConfigArquivoPFX?
    @State private var senhaCertificado = ""
    @State private var enviandoCertificado = false
    @State private var confirmarRemoverCertificado = false

    private static let tiposPFX: [UTType] = {
        let tipos = [UTType(filenameExtension: "pfx"), UTType(filenameExtension: "p12"), UTType("com.rsa.pkcs-12")]
            .compactMap { $0 }
        return tipos.isEmpty ? [UTType.data] : tipos
    }()

    init(estado: ConfigEstado, sistema: String, dados: ConfigDados) {
        self.estado = estado
        self.sistema = sistema
        self.dados = dados
        _url = State(initialValue: dados.valor("\(sistema)_url_login"))
        _sociedade = State(initialValue: dados.valor("projudi_sociedade") == "1")
    }

    private var e: ConfigSistema? { dados.sistemas[sistema] }
    private var adm: Bool { dados.admin }
    private var ocupado: Bool { salvando || testando }

    private func salvo(_ campo: String) -> Bool { dados.segredos["\(sistema)_\(campo)"] == true }

    private func dica(_ campo: String, _ padrao: String) -> String {
        salvo(campo) ? "Salvo. Deixe em branco para manter." : padrao
    }

    var body: some View {
        Form {
            situacao

            Section {
                ConfigCampo(rotulo: "Usuário (CPF)") {
                    TextField("Usuário (CPF)", text: $usuario, prompt: Text(dica("usuario", "CPF ou usuário")))
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .accessibilityIdentifier("config-usuario-tribunal")
                }
                ConfigCampo(rotulo: "Senha") {
                    SecureField("Senha", text: $senha, prompt: Text(dica("senha", "Senha do tribunal")))
                        .accessibilityIdentifier("config-senha-tribunal")
                }
                ConfigCampo(rotulo: "Chave do autenticador (2FA)") {
                    SecureField("Chave do autenticador (2FA)", text: $totp,
                                prompt: Text(dica("totp", "Código em texto do autenticador")))
                        .accessibilityIdentifier("config-totp-tribunal")
                }
                if sistema == "projudi" {
                    Toggle("Trazer também as intimações enviadas à sociedade de advogados", isOn: $sociedade)
                }
            } header: {
                Text("Acesso ao \(ConfigTribunal.rotulo(sistema))")
            } footer: {
                Text("A chave do autenticador é o código em texto que o tribunal mostra junto do QR code ao ativar a verificação em duas etapas. Com ela, o sistema gera sozinho o código de 6 dígitos.")
            }
            .disabled(!adm)

            if adm {
                Section {
                    TextField("Endereço de login", text: $url,
                              prompt: Text(ConfigTribunal.urlPadrao[sistema] ?? "Endereço padrão do tribunal"))
                        .keyboardType(.URL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                } header: {
                    Text("Endereço de login diferente do padrão")
                } footer: {
                    Text("Em branco, vale o endereço padrão do tribunal.")
                }
            }

            Section {
                if adm {
                    Button {
                        Task { await salvar() }
                    } label: {
                        ConfigRotuloOcupado(texto: "Salvar", ocupado: salvando)
                    }
                    .disabled(ocupado)
                    .accessibilityIdentifier("config-salvar-acesso")
                }
                Button {
                    Task { await testar() }
                } label: {
                    ConfigRotuloOcupado(texto: testando ? "Testando…" : "Testar login", ocupado: testando)
                }
                .disabled(ocupado)
                .accessibilityIdentifier("config-testar-login")
                if let servidor = app.servidor {
                    Button {
                        abrirURL(Servidor.web(servidor, fragmento: "configuracoes/\(sistema)"))
                    } label: {
                        Label("Ver a tela do tribunal", systemImage: "safari")
                    }
                    .accessibilityIdentifier("config-ver-tela")
                }
            } footer: {
                Text("Se o tribunal pedir CAPTCHA ou a liberação do dispositivo, conclua o login em “Ver a tela do tribunal”, que abre a versão web.")
            }

            if adm && e?.configurado == true {
                Section {
                    Button("Remover acesso", role: .destructive) { confirmarRemocao = true }
                        .disabled(ocupado)
                        .accessibilityIdentifier("config-remover-acesso")
                        .confirmationDialog("Remover acesso", isPresented: $confirmarRemocao, titleVisibility: .visible) {
                            Button("Remover acesso", role: .destructive) { Task { await remover() } }
                        } message: {
                            Text("Remover o usuário, a senha e a chave do autenticador do \(ConfigTribunal.nomeFrase(sistema))? O sistema deixa de acessar o tribunal até um novo cadastro.")
                        }
                }
            }

            if sistema == "projudi" {
                certificado
            }
        }
        .fileImporter(isPresented: $importando, allowedContentTypes: Self.tiposPFX) { resultado in
            switch resultado {
            case let .success(endereco): lerPFX(endereco)
            case let .failure(erro): aviso = erro.localizedDescription
            }
        }
        .configAviso($aviso)
    }

    // MARK: situação

    @ViewBuilder private var situacao: some View {
        let acesso = dados.estadoAcesso(sistema)
        Section {
            ConfigSituacao(ponto: acesso.ponto, texto: acesso.texto)
            if let susp = e?.suspenso {
                Text(susp.mensagem + " " + proximoPasso(susp))
                    .font(.callout)
                    .foregroundStyle(.red)
            } else if let mensagem = e?.mensagem {
                Text(mensagem).font(.callout).foregroundStyle(.secondary)
            }
            if let desvio = e?.desvioRelogio, desvio != 0 {
                Text("O relógio deste servidor está \(abs(desvio)) segundos \(desvio > 0 ? "atrasado" : "adiantado") em relação ao do tribunal; o código do autenticador é ajustado automaticamente.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
        } header: {
            Text("Situação")
        }
    }

    private func proximoPasso(_ s: ConfigSuspensao) -> String {
        s.manual
            ? "O login automático fica parado até o cadastro ser corrigido e o “Testar login” funcionar (ou até o acesso ser concluído em “Ver a tela do tribunal”)."
            : "O sistema tenta de novo sozinho \(ConfigDatas.proxima(s.retomarEm))."
    }

    // MARK: certificado

    @ViewBuilder private var certificado: some View {
        Section {
            if let cert = dados.certificado {
                VStack(alignment: .leading, spacing: 2) {
                    Text(cert.titular).font(.headline)
                    if let validade = Datas.dia(cert.validade) {
                        Text("Válido até \(validade)").font(.subheadline).foregroundStyle(.secondary)
                    }
                }
                .accessibilityElement(children: .combine)
            } else {
                Text("Nenhum certificado cadastrado.").foregroundStyle(.secondary)
            }
            if adm {
                Button {
                    importando = true
                } label: {
                    Label(pfx?.nome ?? "Escolher o certificado A1 (.pfx)", systemImage: "doc.badge.plus")
                }
                .disabled(enviandoCertificado)
                .accessibilityIdentifier("config-escolher-pfx")
                SecureField("Senha do certificado", text: $senhaCertificado)
                    .accessibilityIdentifier("config-senha-certificado")
                Button {
                    Task { await salvarCertificado() }
                } label: {
                    ConfigRotuloOcupado(texto: dados.certificado == nil ? "Salvar certificado" : "Substituir certificado",
                                        ocupado: enviandoCertificado)
                }
                .disabled(pfx == nil || senhaCertificado.isEmpty || enviandoCertificado)
                .accessibilityIdentifier("config-salvar-certificado")
                if dados.certificado != nil {
                    Button("Remover certificado", role: .destructive) { confirmarRemoverCertificado = true }
                        .disabled(enviandoCertificado)
                        .accessibilityIdentifier("config-remover-certificado")
                        .confirmationDialog("Remover certificado", isPresented: $confirmarRemoverCertificado,
                                            titleVisibility: .visible) {
                            Button("Remover certificado", role: .destructive) { Task { await removerCertificado() } }
                        } message: {
                            Text("Remover o certificado compartilhado e a senha do servidor?")
                        }
                }
            }
        } header: {
            Text("Certificado digital do Projudi")
        } footer: {
            Text("O certificado é usado pela equipe para assinar a petição e o cálculo no protocolo. O arquivo e a senha ficam guardados com criptografia.")
        }
    }

    // MARK: ações

    /// Corpo de POST /api/config/segredos: os campos em branco são ignorados pelo servidor.
    private func corpoAcesso() -> [String: Any] {
        var corpo: [String: Any] = ["\(sistema)_usuario": usuario, "\(sistema)_senha": senha, "\(sistema)_totp": totp]
        if adm { corpo["\(sistema)_url_login"] = url.trimmingCharacters(in: .whitespacesAndNewlines) }
        return corpo
    }

    private func limparSegredos() {
        usuario = ""
        senha = ""
        totp = ""
    }

    private func salvar() async {
        guard let api = app.api else { return }
        salvando = true
        defer { salvando = false }
        do {
            try await api.salvarSegredosConfig(corpoAcesso())
            if sistema == "projudi" {
                try await api.salvarConfiguracoes(["projudi_sociedade": sociedade ? "1" : "0"])
            }
            limparSegredos()
            await estado.carregar(api)
            aviso = "Acesso salvo."
        } catch {
            aviso = error.localizedDescription
        }
    }

    /// Como na web: o administrador que digitou algo salva antes de testar.
    private func testar() async {
        guard let api = app.api else { return }
        testando = true
        defer { testando = false }
        if adm {
            let mudouEndereco = url.trimmingCharacters(in: .whitespacesAndNewlines) != dados.valor("\(sistema)_url_login")
            if !usuario.isEmpty || !senha.isEmpty || !totp.isEmpty || mudouEndereco {
                do {
                    try await api.salvarSegredosConfig(corpoAcesso())
                    limparSegredos()
                } catch {
                    aviso = error.localizedDescription
                    return
                }
            }
        }
        do {
            try await api.testarLoginSistema(sistema)
            aviso = "Login no \(ConfigTribunal.nomeFrase(sistema)) concluído."
        } catch {
            aviso = error.localizedDescription
        }
        await estado.carregar(api)
    }

    private func remover() async {
        guard let api = app.api else { return }
        salvando = true
        defer { salvando = false }
        do {
            try await api.salvarSegredosConfig(["limpar": ["\(sistema)_usuario", "\(sistema)_senha", "\(sistema)_totp"]])
            limparSegredos()
            await estado.carregar(api)
            aviso = "Acesso removido."
        } catch {
            aviso = error.localizedDescription
        }
    }

    private func lerPFX(_ endereco: URL) {
        let acesso = endereco.startAccessingSecurityScopedResource()
        let lido = try? Data(contentsOf: endereco)
        if acesso { endereco.stopAccessingSecurityScopedResource() }
        guard let conteudo = lido else {
            aviso = "Não foi possível ler o .pfx."
            return
        }
        guard !conteudo.isEmpty, conteudo.count <= 1024 * 1024 else {
            aviso = "O .pfx deve ter até 1 MB e conter um certificado."
            return
        }
        // O servidor exige o nome terminado em .pfx; o .p12 é o mesmo formato (PKCS#12).
        let extensao = endereco.pathExtension.lowercased()
        var nome = endereco.lastPathComponent
        if extensao != "pfx" {
            guard extensao == "p12" else {
                aviso = "Selecione um arquivo .pfx."
                return
            }
            nome = endereco.deletingPathExtension().lastPathComponent + ".pfx"
        }
        pfx = ConfigArquivoPFX(nome: nome, dados: conteudo)
    }

    private func salvarCertificado() async {
        guard let api = app.api, let arquivo = pfx, !senhaCertificado.isEmpty else {
            aviso = "Selecione um .pfx e informe a senha do certificado."
            return
        }
        enviandoCertificado = true
        defer {
            enviandoCertificado = false
            senhaCertificado = ""
        }
        do {
            try await api.salvarCertificadoEquipe(nome: arquivo.nome, arquivo: arquivo.dados.base64EncodedString(),
                                                  senha: senhaCertificado)
            pfx = nil
            await estado.carregar(api)
            aviso = "Certificado da equipe salvo."
        } catch {
            aviso = error.localizedDescription
        }
    }

    private func removerCertificado() async {
        guard let api = app.api else { return }
        enviandoCertificado = true
        defer { enviandoCertificado = false }
        do {
            try await api.removerCertificadoEquipe()
            await estado.carregar(api)
            aviso = "Certificado removido."
        } catch {
            aviso = error.localizedDescription
        }
    }
}

// MARK: - Atualização automática

private struct ConfigAtualizacaoView: View {
    let estado: ConfigEstado

    var body: some View {
        ConfigCarregado(estado: estado) { d in
            ConfigAtualizacaoForm(estado: estado, dados: d)
        }
        .navigationTitle("Atualização automática")
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// Horário "HH:MM" do servidor no seletor de hora do aparelho.
private enum ConfigHorario {
    static func data(_ texto: String) -> Date {
        let partes = texto.split(separator: ":").compactMap { Int($0) }
        var c = Calendar.current.dateComponents([.year, .month, .day], from: Date())
        c.hour = partes.count > 0 ? partes[0] : 0
        c.minute = partes.count > 1 ? partes[1] : 0
        return Calendar.current.date(from: c) ?? Date()
    }

    static func texto(_ data: Date) -> String {
        let c = Calendar.current.dateComponents([.hour, .minute], from: data)
        let h = c.hour ?? 0
        let m = c.minute ?? 0
        return (h < 10 ? "0" : "") + String(h) + ":" + (m < 10 ? "0" : "") + String(m)
    }
}

/// Atualização automática das intimações (web/app.js: editarAtualizacao).
private struct ConfigAtualizacaoForm: View {
    @Environment(AppModel.self) private var app
    let estado: ConfigEstado
    let dados: ConfigDados

    @State private var minutos: Int
    @State private var inicio: Date
    @State private var fim: Date
    @State private var salvando = false
    @State private var aviso: String?

    init(estado: ConfigEstado, dados: ConfigDados) {
        self.estado = estado
        self.dados = dados
        _minutos = State(initialValue: Int(dados.valor("lista_auto_min")) ?? 0)
        let textoInicio = dados.valor("lista_auto_inicio")
        let textoFim = dados.valor("lista_auto_fim")
        _inicio = State(initialValue: ConfigHorario.data(textoInicio.isEmpty ? "07:00" : textoInicio))
        _fim = State(initialValue: ConfigHorario.data(textoFim.isEmpty ? "07:00" : textoFim))
    }

    private var opcoes: [Int] {
        var o = [0, 10, 15, 20, 30, 45, 60, 90, 120, 180, 240]
        if !o.contains(minutos) {
            o.append(minutos)
            o.sort()
        }
        return o
    }

    var body: some View {
        Form {
            Section {
                Picker("A cada", selection: $minutos) {
                    ForEach(opcoes, id: \.self) { n in
                        Text(n == 0 ? "Desligada" : "\(n) minutos").tag(n)
                    }
                }
                .accessibilityIdentifier("config-intervalo")
            } footer: {
                Text("De 10 a 240 minutos. Escolha “Desligada” para desligar.")
            }

            Section {
                DatePicker("A partir de", selection: $inicio, displayedComponents: .hourAndMinute)
                DatePicker("Até", selection: $fim, displayedComponents: .hourAndMinute)
            } footer: {
                Text("Com os dois horários iguais, vale o dia todo.")
            }
            .disabled(minutos == 0)

            Section {
                Button {
                    Task { await salvar() }
                } label: {
                    ConfigRotuloOcupado(texto: "Salvar", ocupado: salvando)
                }
                .disabled(salvando)
                .accessibilityIdentifier("config-salvar-atualizacao")
            } footer: {
                Text("O sistema relê sozinho as listas dos tribunais conectados nesse intervalo, e também quando alguém abre ou volta para o Viajud. Depois de uma falha do tribunal, tenta de novo em 2, 5, 10 e 20 minutos; com o login recusado, não tenta sozinho, para não bloquear a conta.")
            }
        }
        .configAviso($aviso)
    }

    private func salvar() async {
        guard let api = app.api else { return }
        salvando = true
        defer { salvando = false }
        do {
            try await api.salvarConfiguracoes(["lista_auto_min": String(minutos),
                                               "lista_auto_inicio": ConfigHorario.texto(inicio),
                                               "lista_auto_fim": ConfigHorario.texto(fim)])
            await estado.carregar(api)
            aviso = minutos == 0 ? "Atualização automática desligada." : "Atualização automática salva."
        } catch {
            aviso = error.localizedDescription
        }
    }
}

// MARK: - Geração e cálculo

private struct ConfigGeracaoView: View {
    let estado: ConfigEstado

    var body: some View {
        ConfigCarregado(estado: estado) { d in
            ConfigGeracaoForm(estado: estado, dados: d)
        }
        .navigationTitle("Geração e cálculo")
    }
}

/// Peças e cálculos (web/app.js: renderConfig, painel "geracao").
private struct ConfigGeracaoForm: View {
    @Environment(AppModel.self) private var app
    let estado: ConfigEstado
    let dados: ConfigDados

    @State private var demonstrativo: String
    @State private var pesquisa: String
    @State private var indice: String
    @State private var correcao: String
    @State private var ocr: Bool
    @State private var coleta: String
    @State private var maxDocs: Int
    @State private var maxChars: Int
    @State private var ocrPaginas: Int
    @State private var tempoAnalise: Int
    @State private var simultaneas: Int
    @State private var tentativas: Int
    @State private var salvando = false
    @State private var aviso: String?

    init(estado: ConfigEstado, dados: ConfigDados) {
        self.estado = estado
        self.dados = dados
        _demonstrativo = State(initialValue: Self.texto(dados, "demonstrativo_modo", "ambos"))
        _pesquisa = State(initialValue: Self.texto(dados, "pesquisa_web", "0"))
        _indice = State(initialValue: Self.texto(dados, "indice_padrao", "ipca15"))
        _correcao = State(initialValue: Self.texto(dados, "metodo_correcao", "pro_rata"))
        _ocr = State(initialValue: dados.valor("ocr_ativo") == "1")
        _coleta = State(initialValue: Self.texto(dados, "coleta_modo", "exportacao"))
        _maxDocs = State(initialValue: Self.numero(dados, "max_docs", 20))
        _maxChars = State(initialValue: Self.numero(dados, "max_chars_pacote", 200_000))
        _ocrPaginas = State(initialValue: Self.numero(dados, "ocr_max_paginas", 300))
        _tempoAnalise = State(initialValue: Self.numero(dados, "claude_timeout_min", 25))
        _simultaneas = State(initialValue: Self.numero(dados, "analises_simultaneas", 2))
        _tentativas = State(initialValue: Self.numero(dados, "tentativas_gerador", 2))
    }

    private static func texto(_ dados: ConfigDados, _ chave: String, _ padrao: String) -> String {
        let v = dados.valor(chave)
        return v.isEmpty ? padrao : v
    }

    private static func numero(_ dados: ConfigDados, _ chave: String, _ padrao: Int) -> Int {
        Int(dados.valor(chave)) ?? padrao
    }

    var body: some View {
        Form {
            if !dados.soffice {
                Section {
                    Label("O servidor não está conseguindo gerar PDF (LibreOffice ausente). As peças sairão só em Word (DOCX).",
                          systemImage: "exclamationmark.triangle.fill")
                        .foregroundStyle(.red)
                }
            }

            Section {
                ConfigSeletor(rotulo: "Demonstrativo de cálculo", valor: $demonstrativo, opcoes: [
                    ConfigOpcao("ambos", "No fim da peça e em arquivo próprio"),
                    ConfigOpcao("anexo", "Só no fim da peça"),
                    ConfigOpcao("separado", "Só em arquivo próprio"),
                ])
                ConfigSeletor(rotulo: "Pesquisa na internet durante a análise", valor: $pesquisa, opcoes: [
                    ConfigOpcao("0", "Desligada"),
                    ConfigOpcao("1", "Ligada (somente fontes oficiais)"),
                ])
                ConfigSeletor(rotulo: "Índice de correção padrão", valor: $indice, opcoes: [
                    ConfigOpcao("ipca15", "IPCA-15 (IBGE)"),
                    ConfigOpcao("ipca", "IPCA (IBGE)"),
                    ConfigOpcao("inpc", "INPC (IBGE)"),
                ])
                ConfigSeletor(rotulo: "Correção monetária", valor: $correcao, opcoes: [
                    ConfigOpcao("pro_rata", "Pro rata die"),
                    ConfigOpcao("mensal", "Mês a mês"),
                ])
                Toggle("Ler documentos escaneados (ARs, procurações, pesquisas em imagem)", isOn: $ocr)
            } header: {
                Text("Peças e cálculos")
            }
            .disabled(!dados.admin)

            Section {
                ConfigSeletor(rotulo: "Como baixar os autos", valor: $coleta, opcoes: [
                    ConfigOpcao("exportacao", "Processo completo, gerado pelo tribunal (recomendado)"),
                    ConfigOpcao("documentos", "Documento a documento"),
                ])
                ConfigNumero(rotulo: "Documentos enviados por inteiro à IA", ajuda: "Os mais relevantes de cada processo.",
                             valor: $maxDocs, faixa: 5...40)
                ConfigNumero(rotulo: "Limite de texto enviado por inteiro à IA (caracteres)",
                             ajuda: "Os documentos que passarem do limite continuam disponíveis para consulta da IA.",
                             valor: $maxChars, faixa: 20_000...400_000, passo: 10_000)
                ConfigNumero(rotulo: "Páginas escaneadas lidas por processo",
                             ajuda: "Cerca de 1 segundo por página. As mais recentes são lidas primeiro.",
                             valor: $ocrPaginas, faixa: 0...2_000, passo: 10)
                ConfigNumero(rotulo: "Tempo máximo de cada análise (minutos)", valor: $tempoAnalise, faixa: 5...90)
                ConfigNumero(rotulo: "Análises ao mesmo tempo", ajuda: "Vale depois que o sistema for reiniciado.",
                             valor: $simultaneas, faixa: 1...6)
                ConfigNumero(rotulo: "Novas tentativas quando a peça vem com erro", valor: $tentativas, faixa: 0...4)
            } header: {
                Text("Opções avançadas")
            } footer: {
                Text("Se o tribunal não entregar o processo completo, o sistema lê os documentos um a um.")
            }
            .disabled(!dados.admin)

            if dados.admin {
                Section {
                    Button {
                        Task { await salvar() }
                    } label: {
                        ConfigRotuloOcupado(texto: "Salvar", ocupado: salvando)
                    }
                    .disabled(salvando)
                    .accessibilityIdentifier("config-salvar-geracao")
                }
            } else {
                Section {
                    Text("Só o administrador altera estas opções.").font(.footnote).foregroundStyle(.secondary)
                }
            }
        }
        .configAviso($aviso)
    }

    private func salvar() async {
        guard let api = app.api else { return }
        salvando = true
        defer { salvando = false }
        let valores: [String: String] = [
            "demonstrativo_modo": demonstrativo, "pesquisa_web": pesquisa, "indice_padrao": indice,
            "metodo_correcao": correcao, "ocr_ativo": ocr ? "1" : "0", "coleta_modo": coleta,
            "max_docs": String(maxDocs), "max_chars_pacote": String(maxChars), "ocr_max_paginas": String(ocrPaginas),
            "claude_timeout_min": String(tempoAnalise), "analises_simultaneas": String(simultaneas),
            "tentativas_gerador": String(tentativas),
        ]
        do {
            try await api.salvarConfiguracoes(valores)
            await estado.carregar(api)
            aviso = "Configurações salvas."
        } catch {
            aviso = error.localizedDescription
        }
    }
}

// MARK: - Inteligência artificial

private struct ConfigIAView: View {
    @Environment(AppModel.self) private var app
    let estado: ConfigEstado

    var body: some View {
        ConfigCarregado(estado: estado) { d in
            List {
                Section {
                    LabeledContent("Em uso", value: ConfigIA.nome(d.valor("provedor_ia")))
                        .accessibilityIdentifier("config-ia-em-uso")
                } header: {
                    Text("Provedor de análise")
                } footer: {
                    Text("Os documentos dos processos selecionados são enviados ao provedor em uso.")
                }

                Section {
                    ForEach(ConfigIA.provedores, id: \.self) { p in
                        NavigationLink {
                            ConfigProvedorView(estado: estado, provedor: p)
                        } label: {
                            VStack(alignment: .leading, spacing: 3) {
                                HStack {
                                    Text(ConfigIA.nome(p))
                                    if d.valor("provedor_ia") == p {
                                        Text("Em uso")
                                            .font(.caption2.weight(.semibold))
                                            .padding(.horizontal, 6)
                                            .padding(.vertical, 2)
                                            .foregroundStyle(.green)
                                            .background(Color.green.opacity(0.12), in: Capsule())
                                    }
                                }
                                HStack(spacing: 6) {
                                    ConfigPontoView(ponto: d.statusIA(p).ponto)
                                    Text(d.statusIA(p).texto).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                                }
                            }
                            .accessibilityElement(children: .combine)
                        }
                        .accessibilityIdentifier("config-ia-\(p)")
                    }
                } header: {
                    Text("Provedores")
                }
            }
            .refreshable { await estado.carregar(app.api) }
        }
        .navigationTitle("Inteligência artificial")
    }
}

private struct ConfigProvedorView: View {
    let estado: ConfigEstado
    let provedor: String

    var body: some View {
        ConfigCarregado(estado: estado) { d in
            switch provedor {
            case "claude": ConfigClaudeForm(estado: estado, dados: d)
            case "codex": ConfigCodexForm(estado: estado, dados: d)
            default: ConfigOpenAIForm(estado: estado, dados: d)
            }
        }
        .navigationTitle(ConfigIA.nome(provedor))
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// Modelo e inteligência (esforço de raciocínio), com o catálogo do servidor (web/ia.js: escolhaModelo).
/// Só para o administrador (GET /api/ia/modelos é restrito).
private struct ConfigEscolhaModelo: View {
    @Environment(AppModel.self) private var app
    let provedor: String
    let salvoModelo: String
    @Binding var modelo: String
    @Binding var esforco: String
    /// Muda quando a conta ou a chave muda, para reler o catálogo.
    var recarga = 0

    @State private var lista: [ConfigModeloIA] = []
    @State private var fonte = ""
    @State private var carregando = false

    private var padrao: String? { ConfigIA.padraoModelo[provedor] }

    private var opcoes: [ConfigModeloIA] {
        var r = lista
        for v in [salvoModelo, modelo] where !v.isEmpty && !r.contains(where: { $0.id == v }) {
            r.append(ConfigModeloIA(desconhecido: v))
        }
        return r
    }

    private var atual: ConfigModeloIA? { opcoes.first(where: { $0.id == modelo }) }

    private var niveis: [String] {
        if let m = atual, m.conhecido { return m.esforcos }
        return ConfigIA.esforcosLivres
    }

    private var ajustavel: Bool { !(atual?.conhecido == true && niveis.isEmpty) }

    private var rotuloPadraoEsforco: String {
        if let p = atual?.esforcoPadrao, !p.isEmpty { return "Padrão do modelo (\(ConfigIA.nomeEsforco(p)))" }
        return "Padrão do modelo"
    }

    var body: some View {
        Group {
            Picker("Modelo", selection: $modelo) {
                if let padrao {
                    Text(padrao).tag("")
                } else if modelo.isEmpty {
                    Text("Escolha um modelo").tag("")
                }
                ForEach(opcoes) { m in
                    Text(m.rotulo).tag(m.id)
                }
            }
            .accessibilityIdentifier("config-modelo-\(provedor)")
            .onChange(of: modelo) { ajustarEsforco() }
            .task(id: recarga) { await carregar(atualizar: recarga > 0) }

            if ajustavel {
                Picker("Inteligência", selection: $esforco) {
                    Text(rotuloPadraoEsforco).tag("")
                    ForEach(niveis, id: \.self) { n in
                        Text(ConfigIA.nomeEsforco(n)).tag(n)
                    }
                }
                .accessibilityIdentifier("config-esforco-\(provedor)")
            } else {
                LabeledContent("Inteligência", value: "Não ajustável neste modelo")
            }

            HStack {
                Text(carregando ? "Carregando os modelos…" : fonte)
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                Spacer()
                Button("Atualizar lista") { Task { await carregar(atualizar: true) } }
                    .font(.footnote)
                    .buttonStyle(.borderless)
                    .disabled(carregando)
            }
        }
    }

    private func ajustarEsforco() {
        if !ajustavel || (!esforco.isEmpty && !niveis.contains(esforco)) { esforco = "" }
    }

    private func carregar(atualizar: Bool) async {
        guard let api = app.api else { return }
        carregando = true
        do {
            let r = try await api.modelosIAConfig(provedor, atualizar: atualizar)
            lista = r.modelos
            let n = r.modelos.count
            fonte = r.aviso.isEmpty ? "\(r.fonte): \(n) \(n == 1 ? "modelo" : "modelos")." : r.aviso
        } catch {
            if !Task.isCancelled { fonte = error.localizedDescription }
        }
        carregando = false
        ajustarEsforco()
    }
}

/// Modelo salvo, para quem não é administrador.
private struct ConfigModeloLeitura: View {
    let provedor: String
    let modelo: String
    let esforco: String

    var body: some View {
        Group {
            LabeledContent("Modelo", value: modelo.isEmpty ? (ConfigIA.padraoModelo[provedor] ?? "Não definido") : modelo)
            LabeledContent("Inteligência", value: esforco.isEmpty ? "Padrão do modelo" : ConfigIA.nomeEsforco(esforco))
        }
    }
}

/// "Usar nas análises", "Testar conexão" e a ajuda do provedor (web/ia.js: painelIA, botoes).
private struct ConfigUsoProvedor: View {
    @Environment(AppModel.self) private var app
    let estado: ConfigEstado
    let dados: ConfigDados
    let provedor: String
    let habilitado: Bool
    let pendente: Bool
    @Binding var retorno: ConfigRetorno?

    @State private var ativando = false
    @State private var testando = false

    private var emUso: Bool { dados.valor("provedor_ia") == provedor }

    private var ajuda: String? {
        guard dados.admin else { return nil }
        if !habilitado {
            return provedor == "codex" ? "Conecte a conta do ChatGPT para usar o Codex CLI." : "Salve uma chave para usar a OpenAI API."
        }
        if pendente { return "Salve as alterações para testar ou usar esta configuração." }
        return nil
    }

    var body: some View {
        if emUso || dados.admin {
            Section {
                if emUso {
                    Label("Em uso pela equipe", systemImage: "checkmark.circle.fill")
                        .foregroundStyle(.green)
                } else {
                    Button {
                        Task { await ativar() }
                    } label: {
                        ConfigRotuloOcupado(texto: "Usar nas análises", ocupado: ativando)
                    }
                    .disabled(!habilitado || pendente || ativando)
                    .accessibilityIdentifier("config-ia-usar")
                }
                if dados.admin && provedor != "claude" {
                    Button {
                        Task { await testar() }
                    } label: {
                        ConfigRotuloOcupado(texto: testando ? "Testando…" : "Testar conexão", ocupado: testando)
                    }
                    .disabled(!habilitado || pendente || testando)
                    .accessibilityIdentifier("config-ia-testar")
                }
            } header: {
                Text("Uso nas análises")
            } footer: {
                if let ajuda { Text(ajuda) }
            }
        }
    }

    private func ativar() async {
        guard let api = app.api else { return }
        ativando = true
        defer { ativando = false }
        retorno = nil
        do {
            try await api.salvarConfiguracoes(["provedor_ia": provedor])
            await estado.carregar(api)
            retorno = ConfigRetorno(texto: "As próximas análises usarão \(ConfigIA.nome(provedor)).")
        } catch {
            retorno = ConfigRetorno(texto: error.localizedDescription, erro: true)
        }
    }

    private func testar() async {
        guard let api = app.api else { return }
        testando = true
        defer { testando = false }
        retorno = ConfigRetorno(texto: "Testando a conexão com o modelo salvo…")
        do {
            let r = try await api.testarProvedorIAConfig(provedor)
            retorno = r.ok ? ConfigRetorno(texto: "Conexão verificada. O modelo respondeu ao teste.")
                : ConfigRetorno(texto: r.erro ?? "Não foi possível concluir o teste de conexão.", erro: true)
        } catch {
            retorno = ConfigRetorno(texto: error.localizedDescription, erro: true)
        }
    }
}

/// Linha com o retorno da última ação.
private struct ConfigLinhaRetorno: View {
    let retorno: ConfigRetorno?

    var body: some View {
        if let retorno {
            Section {
                Text(retorno.texto)
                    .font(.callout)
                    .foregroundStyle(retorno.erro ? Color.red : Color.secondary)
                    .textSelection(.enabled)
                    .accessibilityIdentifier("config-ia-retorno")
            }
        }
    }
}

// MARK: Claude

/// Conexão com o Claude (web/ia.js: conexaoClaude).
private struct ConfigClaudeForm: View {
    @Environment(AppModel.self) private var app
    let estado: ConfigEstado
    let dados: ConfigDados

    @State private var modo: String
    @State private var token = ""
    @State private var chaveAPI = ""
    @State private var automatico: Bool
    @State private var modelo: String
    @State private var esforco: String
    @State private var salvando = false
    @State private var testando = false
    @State private var retorno: ConfigRetorno?

    init(estado: ConfigEstado, dados: ConfigDados) {
        self.estado = estado
        self.dados = dados
        _modo = State(initialValue: dados.valor("claude_modo") == "api" ? "api" : "assinatura")
        _automatico = State(initialValue: dados.valor("claude_roteamento") != "0")
        _modelo = State(initialValue: dados.valor("claude_modelo"))
        _esforco = State(initialValue: dados.valor("claude_esforco"))
    }

    var body: some View {
        let status = dados.statusIA("claude")
        Form {
            Section {
                ConfigSituacao(ponto: status.ponto, texto: status.texto)
            } header: {
                Text("Conexão com o Claude")
            }

            Section {
                Picker("Forma de acesso", selection: $modo) {
                    Text("Assinatura do Claude").tag("assinatura")
                    Text("API Anthropic").tag("api")
                }
                ConfigCampo(rotulo: "Token da assinatura") {
                    SecureField("Token da assinatura", text: $token,
                                prompt: Text(dados.segredos["claude_token"] == true ? "Salvo no servidor" : "Token de acesso"))
                }
                ConfigCampo(rotulo: "Chave da API Anthropic") {
                    SecureField("Chave da API Anthropic", text: $chaveAPI,
                                prompt: Text(dados.segredos["claude_api_key"] == true ? "Salva no servidor" : "sk-ant-…"))
                }
            } footer: {
                Text("Gere o token com `claude setup-token`.")
            }
            .disabled(!dados.admin)

            Section {
                Toggle("Escolha automática do modelo (recomendado)", isOn: $automatico)
                    .disabled(!dados.admin)
                if !automatico {
                    if dados.admin {
                        ConfigEscolhaModelo(provedor: "claude", salvoModelo: dados.valor("claude_modelo"),
                                            modelo: $modelo, esforco: $esforco)
                    } else {
                        ConfigModeloLeitura(provedor: "claude", modelo: modelo, esforco: esforco)
                    }
                }
            } footer: {
                Text("A cada tarefa, o Viajud escolhe o modelo do Claude e o nível de raciocínio pela complexidade: o mais rápido e barato para consultas e listas, o intermediário para perguntas sobre o caso e peças comuns, o mais capaz para análises e peças complexas (contestação, recursos, autos grandes). Se a resposta falhar na conferência, a tarefa é refeita no nível de cima. A equipe não escolhe nem vê o modelo.")
            }

            Section {
                if dados.admin {
                    Button {
                        Task { await salvar() }
                    } label: {
                        ConfigRotuloOcupado(texto: "Salvar configuração", ocupado: salvando)
                    }
                    .disabled(salvando || testando)
                    .accessibilityIdentifier("config-claude-salvar")
                }
                Button {
                    Task { await testar() }
                } label: {
                    ConfigRotuloOcupado(texto: testando ? "Testando…" : "Testar conexão", ocupado: testando)
                }
                .disabled(salvando || testando)
                .accessibilityIdentifier("config-claude-testar")
            }

            ConfigLinhaRetorno(retorno: retorno)

            ConfigUsoProvedor(estado: estado, dados: dados, provedor: "claude", habilitado: true, pendente: false,
                              retorno: $retorno)

            if dados.admin {
                ConfigAbrirWeb(fragmento: "configuracoes/ia/claude",
                               texto: "Digitar o identificador de outro modelo e ver o uso dos últimos 30 dias ficam na versão web.")
            }
        }
    }

    private func salvar() async {
        guard let api = app.api else { return }
        salvando = true
        defer { salvando = false }
        retorno = nil
        do {
            var segredos: [String: Any] = [:]
            if !token.isEmpty { segredos["claude_token"] = token }
            if !chaveAPI.isEmpty { segredos["claude_api_key"] = chaveAPI }
            if !segredos.isEmpty { try await api.salvarSegredosConfig(segredos) }
            try await api.salvarConfiguracoes(["claude_modo": modo, "claude_roteamento": automatico ? "1" : "0",
                                               "claude_modelo": modelo, "claude_esforco": esforco])
            token = ""
            chaveAPI = ""
            await estado.carregar(api)
            retorno = ConfigRetorno(texto: "Configuração do Claude salva.")
        } catch {
            retorno = ConfigRetorno(texto: error.localizedDescription, erro: true)
        }
    }

    private func testar() async {
        guard let api = app.api else { return }
        testando = true
        defer { testando = false }
        retorno = ConfigRetorno(texto: "Testando…")
        do {
            let r = try await api.testarClaudeConfig()
            retorno = r.ok ? ConfigRetorno(texto: "Funcionando (\(r.versao ?? ""))")
                : ConfigRetorno(texto: "Falhou: \(r.erro ?? "sem resposta")", erro: true)
        } catch {
            retorno = ConfigRetorno(texto: error.localizedDescription, erro: true)
        }
    }
}

// MARK: Codex

/// Conexão com o ChatGPT pelo Codex CLI, com o código de dispositivo (web/ia.js: conexaoCodex, dispositivoCodex).
private struct ConfigCodexForm: View {
    @Environment(AppModel.self) private var app
    let estado: ConfigEstado
    let dados: ConfigDados

    @State private var codex: ConfigCodex
    @State private var modelo: String
    @State private var esforco: String
    @State private var salvando = false
    @State private var agindo = false
    @State private var retorno: ConfigRetorno?
    /// Reinicia o acompanhamento da autorização depois de cada ação.
    @State private var ciclo = 0
    /// Relê o catálogo de modelos quando a conta muda.
    @State private var recarga = 0
    @State private var confirmarDesconexao = false

    init(estado: ConfigEstado, dados: ConfigDados) {
        self.estado = estado
        self.dados = dados
        _codex = State(initialValue: ConfigCodex(instalado: dados.codexInstalado, conectado: dados.codexConectado))
        _modelo = State(initialValue: dados.valor("codex_modelo"))
        _esforco = State(initialValue: dados.valor("codex_esforco"))
    }

    private var pendente: Bool {
        modelo.trimmingCharacters(in: .whitespacesAndNewlines) != dados.valor("codex_modelo")
            || esforco != dados.valor("codex_esforco")
    }

    private var rotuloStatus: String {
        if !codex.instalado { return "CLI indisponível" }
        if codex.conectado { return "Conta conectada" }
        switch codex.fase {
        case "iniciando": return "Gerando código"
        case "aguardando": return "Aguardando autorização"
        case "ocupado": return "Autorização em andamento"
        default: return "Conta desconectada"
        }
    }

    private var mensagemFase: String? {
        switch codex.fase {
        case "expirado": return "O código expirou. Solicite outro para continuar."
        case "cancelado": return "Autorização cancelada."
        case "erro": return "A autorização não foi concluída. Confira se o login por código de dispositivo está habilitado nas configurações de segurança do ChatGPT."
        default: return nil
        }
    }

    var body: some View {
        Form {
            Section {
                ConfigSituacao(ponto: codex.conectado ? .ok : .atencao, texto: rotuloStatus)
                Text("Autorize o Codex CLI com a conta do ChatGPT que a equipe usará nas análises.")
                    .font(.callout)
                    .foregroundStyle(.secondary)
            } header: {
                Text("Conexão com o ChatGPT")
            }

            dispositivo

            Section {
                if dados.admin {
                    ConfigEscolhaModelo(provedor: "codex", salvoModelo: dados.valor("codex_modelo"),
                                        modelo: $modelo, esforco: $esforco, recarga: recarga)
                    Button {
                        Task { await salvarModelo() }
                    } label: {
                        ConfigRotuloOcupado(texto: "Salvar modelo", ocupado: salvando)
                    }
                    .disabled(salvando || !pendente)
                    .accessibilityIdentifier("config-codex-salvar")
                } else {
                    ConfigModeloLeitura(provedor: "codex", modelo: modelo, esforco: esforco)
                }
            } header: {
                Text("Modelo")
            }

            ConfigLinhaRetorno(retorno: retorno)

            ConfigUsoProvedor(estado: estado, dados: dados, provedor: "codex",
                              habilitado: codex.conectado && codex.instalado, pendente: pendente, retorno: $retorno)

            if dados.admin {
                ConfigAbrirWeb(fragmento: "configuracoes/ia/codex",
                               texto: "Digitar o identificador de outro modelo fica na versão web.")
            }
        }
        .task(id: ciclo) { await acompanhar() }
    }

    @ViewBuilder private var dispositivo: some View {
        if !codex.instalado {
            Section {
                Text("O administrador do servidor precisa instalar o Codex CLI para habilitar esta conexão.")
                    .foregroundStyle(.secondary)
            }
        } else if dados.admin {
            Section {
                if codex.conectado {
                    Button("Desconectar conta", role: .destructive) { confirmarDesconexao = true }
                        .disabled(agindo)
                        .accessibilityIdentifier("config-codex-desconectar")
                        .confirmationDialog("Desconectar conta", isPresented: $confirmarDesconexao, titleVisibility: .visible) {
                            Button("Desconectar conta", role: .destructive) { Task { await agir("desconectar") } }
                        } message: {
                            Text("Desconectar a conta do ChatGPT da equipe?"
                                 + (dados.valor("provedor_ia") == "codex" ? " As novas análises precisarão de outra conexão." : ""))
                        }
                } else if codex.fase == "ocupado" {
                    Text("Outro administrador está autorizando a conta. O estado será atualizado aqui.")
                } else if codex.fase == "iniciando" {
                    HStack(spacing: 8) {
                        ProgressView()
                        Text("Solicitando o código…")
                    }
                    Button("Cancelar") { Task { await agir("cancelar") } }
                        .disabled(agindo)
                } else if codex.fase == "aguardando" {
                    Text(codex.codigo ?? "")
                        .font(.title2.monospaced().weight(.semibold))
                        .textSelection(.enabled)
                        .accessibilityIdentifier("config-codex-codigo")
                    BotaoCopiar(texto: codex.codigo ?? "", rotulo: "Copiar código")
                    Text("Abra a página da OpenAI, entre na conta e informe este código. Esta tela se atualiza após a autorização.")
                        .font(.callout)
                        .foregroundStyle(.secondary)
                    Link(destination: URL(string: codex.endereco ?? "") ?? ConfigIA.enderecoDevice) {
                        Label("Abrir página da OpenAI", systemImage: "safari")
                    }
                    Button("Cancelar") { Task { await agir("cancelar") } }
                        .disabled(agindo)
                } else {
                    if let m = mensagemFase {
                        Text(m).font(.callout).foregroundStyle(.secondary)
                    }
                    Button {
                        Task { await agir("conectar") }
                    } label: {
                        ConfigRotuloOcupado(texto: "Gerar código de dispositivo", ocupado: agindo)
                    }
                    .disabled(agindo)
                    .accessibilityIdentifier("config-codex-conectar")
                }
            } header: {
                Text(codex.fase == "aguardando" ? "Código de dispositivo" : "Conta do ChatGPT")
            }
        }
    }

    /// Consulta o estado da autorização enquanto ela está em andamento (a cada 1,8 s; 5 s depois de uma falha).
    private func acompanhar() async {
        guard dados.admin, let api = app.api else { return }
        var primeira = true
        var falhou = false
        while !Task.isCancelled {
            if !primeira {
                guard falhou || ConfigIA.fasesPendentes.contains(codex.fase) else { return }
                try? await Task.sleep(for: .milliseconds(falhou ? 5000 : 1800))
                if Task.isCancelled { return }
            }
            primeira = false
            do {
                let d = try await api.estadoCodexConfig()
                if Task.isCancelled { return }
                await aplicar(d)
                falhou = false
            } catch {
                if Task.isCancelled { return }
                retorno = ConfigRetorno(texto: error.localizedDescription, erro: true)
                falhou = true
            }
        }
    }

    private func aplicar(_ d: ConfigCodex) async {
        let mudouConta = d.conectado != codex.conectado
        codex = d
        if mudouConta {
            recarga += 1
            await estado.carregar(app.api)
        }
    }

    private func agir(_ acao: String) async {
        guard let api = app.api else { return }
        agindo = true
        defer { agindo = false }
        retorno = nil
        do {
            let d = try await api.acaoCodexConfig(acao, tentativa: codex.tentativa)
            await aplicar(d)
            ciclo += 1
        } catch {
            retorno = ConfigRetorno(texto: error.localizedDescription, erro: true)
        }
    }

    private func salvarModelo() async {
        guard let api = app.api else { return }
        salvando = true
        defer { salvando = false }
        retorno = nil
        do {
            try await api.salvarConfiguracoes(["codex_modelo": modelo.trimmingCharacters(in: .whitespacesAndNewlines),
                                               "codex_esforco": esforco])
            await estado.carregar(api)
            retorno = ConfigRetorno(texto: "Modelo salvo.")
        } catch {
            retorno = ConfigRetorno(texto: error.localizedDescription, erro: true)
        }
    }
}

// MARK: OpenAI

/// Conexão por chave de API da OpenAI (web/ia.js: conexaoOpenai).
private struct ConfigOpenAIForm: View {
    @Environment(AppModel.self) private var app
    let estado: ConfigEstado
    let dados: ConfigDados

    @State private var chave = ""
    @State private var modelo: String
    @State private var esforco: String
    @State private var salvando = false
    @State private var retorno: ConfigRetorno?
    @State private var recarga = 0
    @State private var confirmarRemocao = false

    init(estado: ConfigEstado, dados: ConfigDados) {
        self.estado = estado
        self.dados = dados
        _modelo = State(initialValue: dados.valor("openai_modelo"))
        _esforco = State(initialValue: dados.valor("openai_esforco"))
    }

    private var salva: Bool { dados.segredos["openai_api_key"] == true }

    private var pendente: Bool {
        modelo.trimmingCharacters(in: .whitespacesAndNewlines) != dados.valor("openai_modelo")
            || esforco != dados.valor("openai_esforco") || !chave.isEmpty
    }

    var body: some View {
        let status = dados.statusIA("openai")
        Form {
            Section {
                ConfigSituacao(ponto: status.ponto, texto: status.texto)
                Text("As análises usam o modelo e os créditos do projeto da OpenAI associado à chave.")
                    .font(.callout)
                    .foregroundStyle(.secondary)
            } header: {
                Text("Conexão por chave de API")
            }

            if dados.admin {
                Section {
                    ConfigCampo(rotulo: "Chave da OpenAI API") {
                        SecureField("Chave da OpenAI API", text: $chave,
                                    prompt: Text(salva ? "Chave salva no servidor" : "sk-…"))
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .accessibilityIdentifier("config-openai-chave")
                    }
                    Link(destination: ConfigIA.chavesOpenAI) {
                        Label("Gerenciar chaves na OpenAI", systemImage: "arrow.up.right.square")
                    }
                } footer: {
                    Text("A chave fica criptografada no servidor.")
                }
            }

            Section {
                if dados.admin {
                    ConfigEscolhaModelo(provedor: "openai", salvoModelo: dados.valor("openai_modelo"),
                                        modelo: $modelo, esforco: $esforco, recarga: recarga)
                } else {
                    ConfigModeloLeitura(provedor: "openai", modelo: modelo, esforco: esforco)
                }
            } header: {
                Text("Modelo")
            }

            if dados.admin {
                Section {
                    Button {
                        Task { await salvar() }
                    } label: {
                        ConfigRotuloOcupado(texto: "Salvar conexão", ocupado: salvando)
                    }
                    .disabled(salvando || (!salva && chave.isEmpty))
                    .accessibilityIdentifier("config-openai-salvar")
                    if salva {
                        Button("Remover chave", role: .destructive) { confirmarRemocao = true }
                            .disabled(salvando)
                            .accessibilityIdentifier("config-openai-remover")
                            .confirmationDialog("Remover chave", isPresented: $confirmarRemocao, titleVisibility: .visible) {
                                Button("Remover chave", role: .destructive) { Task { await removerChave() } }
                            } message: {
                                Text("Remover a chave da OpenAI API da equipe?"
                                     + (dados.valor("provedor_ia") == "openai" ? " As novas análises precisarão de outra conexão." : ""))
                            }
                    }
                }
            }

            ConfigLinhaRetorno(retorno: retorno)

            ConfigUsoProvedor(estado: estado, dados: dados, provedor: "openai", habilitado: salva, pendente: pendente,
                              retorno: $retorno)

            if dados.admin {
                ConfigAbrirWeb(fragmento: "configuracoes/ia/openai",
                               texto: "Digitar o identificador de outro modelo fica na versão web.")
            }
        }
    }

    private func salvar() async {
        guard let api = app.api else { return }
        let m = modelo.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !m.isEmpty else {
            retorno = ConfigRetorno(texto: "Escolha o modelo da OpenAI API.", erro: true)
            return
        }
        salvando = true
        defer { salvando = false }
        retorno = nil
        let novaChave = !chave.isEmpty
        do {
            try await api.salvarOpenAIConfig(modelo: m, esforco: esforco, chave: chave)
            chave = ""
            await estado.carregar(api)
            if novaChave { recarga += 1 }
            retorno = ConfigRetorno(texto: "Conexão salva.")
        } catch {
            retorno = ConfigRetorno(texto: error.localizedDescription, erro: true)
        }
    }

    private func removerChave() async {
        guard let api = app.api else { return }
        salvando = true
        defer { salvando = false }
        retorno = nil
        do {
            try await api.salvarSegredosConfig(["limpar": ["openai_api_key"]])
            chave = ""
            await estado.carregar(api)
            recarga += 1
            retorno = ConfigRetorno(texto: "Chave removida.")
        } catch {
            retorno = ConfigRetorno(texto: error.localizedDescription, erro: true)
        }
    }
}

// MARK: - Equipe

/// Usuários da equipe (web/app.js: carregarEquipe, renderEquipe, acaoEquipe). Só para o administrador.
private struct ConfigEquipeView: View {
    @Environment(AppModel.self) private var app
    @State private var usuarios: [ConfigUsuario] = []
    @State private var carregou = false
    @State private var erro: String?
    @State private var criando = false
    @State private var avisoPendente: String?
    @State private var aviso: String?

    private var resumo: String {
        let ativos = usuarios.filter { $0.ativo }.count
        let inativos = usuarios.count - ativos
        var texto = "\(ativos) \(ativos == 1 ? "usuário ativo" : "usuários ativos")"
        if inativos > 0 { texto += " · \(inativos) \(inativos == 1 ? "desativado" : "desativados")" }
        return texto
    }

    var body: some View {
        List {
            if let erro {
                Section {
                    Label(erro, systemImage: "exclamationmark.triangle")
                        .foregroundStyle(.red)
                }
            }
            if carregou {
                Section {
                    ForEach(usuarios) { u in
                        if u.eu {
                            ConfigLinhaUsuario(usuario: u)
                                .accessibilityIdentifier("config-usuario-\(u.login)")
                        } else {
                            NavigationLink {
                                ConfigUsuarioView(usuario: u) { await carregar() }
                            } label: {
                                ConfigLinhaUsuario(usuario: u)
                            }
                            .accessibilityIdentifier("config-usuario-\(u.login)")
                        }
                    }
                } header: {
                    Text(resumo)
                } footer: {
                    Text("Na sua linha, o caminho é Perfil: os seus dados e a sua senha ficam só lá.")
                }
            }
        }
        .overlay {
            if !carregou && erro == nil {
                ProgressView("Carregando a equipe…")
            }
        }
        .navigationTitle("Equipe")
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button {
                    criando = true
                } label: {
                    Label("Novo usuário", systemImage: "plus")
                }
                .accessibilityIdentifier("config-novo-usuario")
            }
        }
        .sheet(isPresented: $criando, onDismiss: {
            if let m = avisoPendente {
                avisoPendente = nil
                aviso = m
            }
        }) {
            ConfigNovoUsuarioView {
                avisoPendente = "Usuário cadastrado."
                await carregar()
            }
            .environment(app)
        }
        .configAviso($aviso)
        .task { await carregar() }
        .refreshable { await carregar() }
    }

    private func carregar() async {
        guard let api = app.api else { return }
        do {
            usuarios = try await api.usuariosEquipe()
            erro = nil
        } catch {
            if !Task.isCancelled { erro = error.localizedDescription }
        }
        carregou = true
    }
}

private struct ConfigLinhaUsuario: View {
    let usuario: ConfigUsuario

    private var acesso: String {
        if let quando = Datas.instante(usuario.ultimoAcesso) { return "Último acesso \(quando)" }
        return "Ainda não entrou"
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 6) {
                Text(usuario.nome).font(.body.weight(.medium))
                if usuario.eu {
                    Text("Você")
                        .font(.caption2.weight(.semibold))
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .foregroundStyle(.blue)
                        .background(Color.blue.opacity(0.12), in: Capsule())
                }
            }
            Text("\(usuario.login) · \(usuario.admin ? "Administrador" : "Usuário da equipe")")
                .font(.subheadline)
                .foregroundStyle(.secondary)
            HStack(spacing: 4) {
                Text(usuario.ativo ? "Ativo" : "Desativado")
                    .font(.caption.weight(.medium))
                    .foregroundStyle(usuario.ativo ? Color.green : Color.secondary)
                Text("· \(acesso)")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        }
        .opacity(usuario.ativo ? 1 : 0.65)
        .accessibilityElement(children: .combine)
    }
}

/// Editar, redefinir a senha, desativar, reativar e excluir um usuário da equipe.
private struct ConfigUsuarioView: View {
    @Environment(AppModel.self) private var app
    @Environment(\.dismiss) private var fechar
    let aoMudar: () async -> Void

    @State private var atual: ConfigUsuario
    @State private var nome: String
    @State private var login: String
    @State private var admin: Bool
    @State private var novaSenha = ""
    @State private var ocupado = false
    @State private var confirmarDesativacao = false
    @State private var confirmarExclusao = false
    @State private var aviso: String?

    init(usuario: ConfigUsuario, aoMudar: @escaping () async -> Void) {
        self.aoMudar = aoMudar
        _atual = State(initialValue: usuario)
        _nome = State(initialValue: usuario.nome)
        _login = State(initialValue: usuario.login)
        _admin = State(initialValue: usuario.admin)
    }

    private var dadosValidos: Bool {
        !nome.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            && !login.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    var body: some View {
        Form {
            Section {
                ConfigCampo(rotulo: "Nome") {
                    TextField("Nome", text: $nome)
                        .textInputAutocapitalization(.words)
                        .accessibilityIdentifier("config-usuario-nome")
                }
                ConfigCampo(rotulo: "Usuário") {
                    TextField("Usuário", text: $login)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .accessibilityIdentifier("config-usuario-login")
                }
                Picker("Função", selection: $admin) {
                    Text("Usuário da equipe").tag(false)
                    Text("Administrador").tag(true)
                }
                Button {
                    Task {
                        let dadosNovos: [String: Any] = ["nome": nome, "login": login, "admin": admin]
                        if await executar("Usuário atualizado.", { api in
                            try await api.alterarUsuarioEquipe(atual.id, dadosNovos)
                        }) {
                            atual.nome = nome
                            atual.login = login
                            atual.admin = admin
                        }
                    }
                } label: {
                    ConfigRotuloOcupado(texto: "Salvar", ocupado: ocupado)
                }
                .disabled(ocupado || !dadosValidos)
                .accessibilityIdentifier("config-salvar-usuario")
            } header: {
                Text("Dados")
            } footer: {
                Text("O usuário é usado para entrar no sistema: uma palavra só, sem espaços. O administrador altera as configurações, cuida da equipe e pode assumir processos de outros usuários.")
            }

            Section {
                LabeledContent("Situação", value: atual.ativo ? "Ativo" : "Desativado")
                LabeledContent("Último acesso", value: Datas.instante(atual.ultimoAcesso) ?? "Ainda não entrou")
            }

            Section {
                SecureField("Nova senha", text: $novaSenha, prompt: Text("Mínimo de 6 caracteres"))
                    .accessibilityIdentifier("config-usuario-senha")
                Button {
                    Task {
                        let senha = novaSenha
                        if await executar("Senha redefinida.", { api in
                            try await api.alterarUsuarioEquipe(atual.id, ["senha": senha])
                        }) {
                            novaSenha = ""
                        }
                    }
                } label: {
                    Text("Redefinir senha")
                }
                .disabled(ocupado || novaSenha.count < 6)
                .accessibilityIdentifier("config-redefinir-senha")
            } header: {
                Text("Redefinir senha")
            } footer: {
                Text("Crie uma nova senha para \(atual.nome). Quem estiver conectado com a senha antiga sai do sistema. Depois, a pessoa pode trocá-la em Meu perfil.")
            }

            Section {
                if atual.ativo {
                    Button("Desativar acesso", role: .destructive) { confirmarDesativacao = true }
                        .disabled(ocupado)
                        .accessibilityIdentifier("config-desativar-usuario")
                        .confirmationDialog("Desativar acesso", isPresented: $confirmarDesativacao, titleVisibility: .visible) {
                            Button("Desativar acesso", role: .destructive) {
                                Task {
                                    if await executar("Acesso desativado.", { api in
                                        try await api.alterarUsuarioEquipe(atual.id, ["ativo": false])
                                    }) {
                                        atual.ativo = false
                                    }
                                }
                            }
                        } message: {
                            Text("\(atual.nome) deixará de entrar no sistema e sairá dos aparelhos conectados. Os processos reservados voltam para a equipe; as peças e os protocolos continuam registrados com esse nome. O acesso pode ser reativado depois.")
                        }
                } else {
                    Button("Reativar acesso") {
                        Task {
                            if await executar("Acesso reativado.", { api in
                                try await api.alterarUsuarioEquipe(atual.id, ["ativo": true])
                            }) {
                                atual.ativo = true
                            }
                        }
                    }
                    .disabled(ocupado)
                    .accessibilityIdentifier("config-reativar-usuario")
                }
                if atual.podeExcluir {
                    Button("Excluir", role: .destructive) { confirmarExclusao = true }
                        .disabled(ocupado)
                        .accessibilityIdentifier("config-excluir-usuario")
                        .confirmationDialog("Excluir usuário", isPresented: $confirmarExclusao, titleVisibility: .visible) {
                            Button("Excluir", role: .destructive) {
                                Task {
                                    if await executar(nil, { api in try await api.excluirUsuarioEquipe(atual.id) }) {
                                        fechar()
                                    }
                                }
                            }
                        } message: {
                            Text("Excluir \(atual.nome)? O cadastro é apagado de vez, e os processos reservados voltam para a equipe.")
                        }
                }
            } footer: {
                if !atual.podeExcluir {
                    Text("Quem já tem peças, protocolos ou renúncias registrados não pode ser excluído: desative o acesso para manter o histórico.")
                }
            }
        }
        .navigationTitle(atual.nome)
        .navigationBarTitleDisplayMode(.inline)
        .configAviso($aviso)
    }

    /// Executa a alteração, relê a lista da equipe e mostra a mensagem (ou o erro do servidor).
    private func executar(_ mensagem: String?, _ operacao: (APIClient) async throws -> Void) async -> Bool {
        guard let api = app.api else { return false }
        ocupado = true
        defer { ocupado = false }
        do {
            try await operacao(api)
            await aoMudar()
            if let mensagem { aviso = mensagem }
            return true
        } catch {
            aviso = error.localizedDescription
            return false
        }
    }
}

/// Cadastro de um usuário (web/app.js: formularioUsuario).
private struct ConfigNovoUsuarioView: View {
    @Environment(AppModel.self) private var app
    @Environment(\.dismiss) private var fechar
    let aoCriar: () async -> Void

    @State private var nome = ""
    @State private var login = ""
    @State private var senha = ""
    @State private var admin = false
    @State private var enviando = false
    @State private var aviso: String?

    private var valido: Bool {
        !nome.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            && !login.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && senha.count >= 6
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    ConfigCampo(rotulo: "Nome") {
                        TextField("Nome", text: $nome)
                            .textInputAutocapitalization(.words)
                            .accessibilityIdentifier("config-novo-nome")
                    }
                    ConfigCampo(rotulo: "Usuário") {
                        TextField("Usuário", text: $login)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .accessibilityIdentifier("config-novo-login")
                    }
                } footer: {
                    Text("O usuário é usado para entrar no sistema. Uma palavra só, sem espaços.")
                }
                Section {
                    SecureField("Senha", text: $senha, prompt: Text("Mínimo de 6 caracteres"))
                        .accessibilityIdentifier("config-novo-senha")
                } header: {
                    Text("Senha")
                } footer: {
                    Text("Mínimo de 6 caracteres. Depois, a pessoa pode trocá-la em Meu perfil.")
                }
                Section {
                    Picker("Função", selection: $admin) {
                        Text("Usuário da equipe").tag(false)
                        Text("Administrador").tag(true)
                    }
                } footer: {
                    Text("O administrador altera as configurações, cuida da equipe e pode assumir processos de outros usuários.")
                }
            }
            .navigationTitle("Novo usuário")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancelar") { fechar() }
                        .disabled(enviando)
                }
                ToolbarItem(placement: .confirmationAction) {
                    if enviando {
                        ProgressView()
                    } else {
                        Button("Cadastrar") { Task { await cadastrar() } }
                            .disabled(!valido)
                            .accessibilityIdentifier("config-cadastrar-usuario")
                    }
                }
            }
            .configAviso($aviso)
        }
        .interactiveDismissDisabled(enviando)
    }

    private func cadastrar() async {
        guard let api = app.api else { return }
        enviando = true
        defer { enviando = false }
        do {
            try await api.criarUsuarioEquipe(nome: nome, login: login, senha: senha, admin: admin)
            await aoCriar()
            fechar()
        } catch {
            aviso = error.localizedDescription
        }
    }
}
