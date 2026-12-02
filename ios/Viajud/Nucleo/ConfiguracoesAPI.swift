import Foundation

// Configurações do escritório (web/app.js: paginaConfig; web/ia.js; app/main.py: /api/config e vizinhas).
// `/api/config` é um objeto livre: lido com JSONSerialization, porque o `convertFromSnakeCase` do decodificador
// também converteria as chaves dos dicionários ("eproc_tjsc" → "eprocTjsc", "lista_auto_min" → "listaAutoMin").

/// Leitura de valores soltos do JSON (`JSONSerialization`).
enum ConfigJSON {
    static func texto(_ v: Any?) -> String? {
        if let s = v as? String { return s }
        if let n = v as? NSNumber { return n.stringValue }
        return nil
    }

    /// Texto não vazio (o JS trata "" como ausente).
    static func preenchido(_ v: Any?) -> String? {
        guard let s = texto(v)?.trimmingCharacters(in: .whitespacesAndNewlines), !s.isEmpty else { return nil }
        return s
    }

    static func booleano(_ v: Any?) -> Bool {
        if let b = v as? Bool { return b }
        if let n = v as? NSNumber { return n.boolValue }
        if let s = v as? String { return s == "1" || s.lowercased() == "true" }
        return false
    }

    static func inteiro(_ v: Any?) -> Int? {
        if let n = v as? NSNumber { return n.intValue }
        if let s = v as? String { return Int(s) }
        return nil
    }
}

/// Cor do ponto de situação, como na web ("ok", "erro", "at").
enum ConfigPonto {
    case ok, erro, atencao
}

/// Login parado por recusa do tribunal (app/sistemas.py: estado → suspenso).
struct ConfigSuspensao {
    var mensagem: String
    var retomarEm: String?
    var manual: Bool

    init(json: [String: Any]) {
        mensagem = ConfigJSON.texto(json["mensagem"]) ?? ""
        retomarEm = ConfigJSON.preenchido(json["retomar_em"])
        manual = ConfigJSON.booleano(json["manual"])
    }
}

/// Situação do acesso a um tribunal (app/sistemas.py: estado).
struct ConfigSistema {
    var configurado: Bool
    var logado: Bool?
    var sessaoConfirmada: String?
    var ultimoLogin: String?
    var mensagem: String?
    var desvioRelogio: Int
    var diagnostico: String?
    var suspenso: ConfigSuspensao?

    init(json: [String: Any]) {
        configurado = ConfigJSON.booleano(json["configurado"])
        logado = json["logado"] as? Bool
        sessaoConfirmada = ConfigJSON.preenchido(json["sessao_confirmada"])
        ultimoLogin = ConfigJSON.preenchido(json["ultimo_login"])
        mensagem = ConfigJSON.preenchido(json["mensagem"])
        desvioRelogio = ConfigJSON.inteiro(json["desvio_relogio"]) ?? 0
        diagnostico = ConfigJSON.preenchido(json["diagnostico"])
        if let s = json["suspenso"] as? [String: Any] {
            suspenso = ConfigSuspensao(json: s)
        } else {
            suspenso = nil
        }
    }
}

/// Certificado A1 da equipe para o protocolo no Projudi (app/certificado.py: info).
struct ConfigCertificado {
    var titular: String
    var validade: String?
}

/// Resposta de GET /api/config.
struct ConfigDados {
    var config: [String: String] = [:]
    var segredos: [String: Bool] = [:]
    var sistemas: [String: ConfigSistema] = [:]
    var claude: String?
    var codexInstalado = false
    var codexConectado = false
    var soffice = true
    var admin = false
    var certificado: ConfigCertificado?

    init(json: [String: Any]) {
        if let c = json["config"] as? [String: Any] {
            for (k, v) in c { config[k] = ConfigJSON.texto(v) ?? "" }
        }
        if let s = json["segredos"] as? [String: Any] {
            for (k, v) in s { segredos[k] = ConfigJSON.booleano(v) }
        }
        if let s = json["sistemas"] as? [String: Any] {
            for (k, v) in s {
                if let e = v as? [String: Any] { sistemas[k] = ConfigSistema(json: e) }
            }
        }
        claude = ConfigJSON.preenchido(json["claude"])
        if let c = json["codex"] as? [String: Any] {
            codexInstalado = ConfigJSON.booleano(c["instalado"])
            codexConectado = ConfigJSON.booleano(c["conectado"])
        }
        soffice = json["soffice"] == nil ? true : ConfigJSON.booleano(json["soffice"])
        admin = ConfigJSON.booleano(json["admin"])
        if let c = json["certificado"] as? [String: Any] {
            certificado = ConfigCertificado(titular: ConfigJSON.texto(c["titular"]) ?? "",
                                            validade: ConfigJSON.preenchido(c["validade"]))
        }
    }

    /// Valor de configuração (sempre texto no servidor); "" quando ausente.
    func valor(_ chave: String) -> String { config[chave] ?? "" }

    /// Tribunais que a API devolveu, na ordem do cadastro do app (os desconhecidos no fim, em ordem alfabética).
    var ordemSistemas: [String] {
        let conhecidos = Sistemas.nomes.map { $0.id }.filter { sistemas[$0] != nil }
        let outros = sistemas.keys.filter { !conhecidos.contains($0) }.sorted()
        return conhecidos + outros
    }

    /// Situação do acesso (web/app.js: estadoAcesso).
    func estadoAcesso(_ s: String) -> (ponto: ConfigPonto, texto: String) {
        guard let e = sistemas[s] else { return (ConfigPonto.atencao, "Tribunal indisponível") }
        var ponto = ConfigPonto.atencao
        var texto = "Acesso não cadastrado"
        if e.configurado {
            if e.logado == true {
                ponto = .ok
                let confirmada = e.sessaoConfirmada ?? e.ultimoLogin
                if let quando = Datas.instante(confirmada) {
                    texto = "Conectado · sessão confirmada \(quando)"
                } else {
                    texto = "Conectado"
                }
            } else if e.logado == false {
                ponto = .erro
                texto = "O último login falhou"
            } else {
                texto = "Cadastrado, ainda não testado"
                if let quando = Datas.instante(e.ultimoLogin) { texto = "Último acesso confirmado \(quando)" }
            }
            if let susp = e.suspenso {
                ponto = .erro
                texto = susp.manual ? "Login parado: precisa de atenção"
                    : "Login em pausa; nova tentativa \(ConfigDatas.proxima(susp.retomarEm))"
            }
        }
        return (ponto, texto)
    }

    /// Situação em poucas palavras, para a lista de tribunais (web/app.js: resumoAcesso).
    func resumoAcesso(_ s: String) -> String {
        let (ponto, texto) = estadoAcesso(s)
        if texto.hasPrefix("Conectado") { return "Conectado" }
        if texto == "Acesso não cadastrado" { return "Não cadastrado" }
        if texto == "Tribunal indisponível" { return "Indisponível" }
        if texto.hasPrefix("Cadastrado") { return "Não testado" }
        if texto.hasPrefix("Último acesso") { return "Cadastrado" }
        if texto.hasPrefix("Login em pausa") { return "Login em pausa" }
        return ponto == .erro ? "Precisa de atenção" : texto
    }

    /// Atualização automática das listas (web/app.js: resumoAtualizacao).
    var resumoAtualizacao: String {
        let minutos = Int(valor("lista_auto_min")) ?? 0
        if minutos == 0 { return "Desligada" }
        let inicio = valor("lista_auto_inicio")
        let fim = valor("lista_auto_fim")
        let diaTodo = inicio.isEmpty || inicio == fim
        return "A cada \(minutos) min · " + (diaTodo ? "o dia todo" : "\(inicio) às \(fim)")
    }

    /// Situação de cada provedor de IA (web/ia.js: conexaoClaude, mostrarDevice, botoes).
    func statusIA(_ p: String) -> (ponto: ConfigPonto, texto: String) {
        switch p {
        case "claude":
            if let versao = claude { return (ConfigPonto.ok, versao) }
            return (ConfigPonto.atencao, "CLI indisponível")
        case "codex":
            if !codexInstalado { return (ConfigPonto.atencao, "CLI indisponível") }
            if codexConectado { return (ConfigPonto.ok, "Conta conectada") }
            return (ConfigPonto.atencao, "Conta desconectada")
        default:
            if segredos["openai_api_key"] == true { return (ConfigPonto.ok, "Chave cadastrada") }
            return (ConfigPonto.atencao, "Sem chave cadastrada")
        }
    }
}

/// Nomes dos tribunais nas configurações, como a web (ROTULO_SIS, NOME_SIS e o endereço de login padrão).
enum ConfigTribunal {
    static func tribunal(_ s: String) -> String {
        if s == "projudi" || s == "eproc" { return "TJPR" }
        var resto = s
        if resto.hasPrefix("eproc_") { resto = String(resto.dropFirst(6)) }
        if resto.hasSuffix("_2g") { resto = String(resto.dropLast(3)) }
        return resto.uppercased()
    }

    static func segundoGrau(_ s: String) -> Bool { s.hasSuffix("_2g") }

    /// "TJPR (Projudi)", "TJSC (Eproc)", "TJPR (Eproc) · 2º Grau".
    static func rotulo(_ s: String) -> String {
        "\(tribunal(s)) (\(s == "projudi" ? "Projudi" : "Eproc"))" + (segundoGrau(s) ? " · 2º Grau" : "")
    }

    /// Nas frases ("Login no Projudi concluído").
    static func nomeFrase(_ s: String) -> String {
        if s == "projudi" { return "Projudi" }
        if s == "eproc" { return "eproc" }
        return "eproc (\(tribunal(s)))"
    }

    static let urlPadrao: [String: String] = [
        "projudi": "https://projudi.tjpr.jus.br/projudi/",
        "eproc": "https://eproc1g.tjpr.jus.br/eproc/",
        "eproc_tjsc": "https://eproc1g.tjsc.jus.br/eproc/",
        "eproc_tjrs": "https://eproc1g.tjrs.jus.br/eproc/",
        "eproc_jfpr": "https://eproc.jfpr.jus.br/eprocV2/",
        "eproc_jfsc": "https://eproc.jfsc.jus.br/",
        "eproc_jfrs": "https://eproc.jfrs.jus.br/eprocV2/",
        "eproc_tjpr_2g": "https://eproc2g.tjpr.jus.br/eproc/",
        "eproc_tjsc_2g": "https://eproc2g.tjsc.jus.br/eproc/",
        "eproc_tjrs_2g": "https://eproc2g.tjrs.jus.br/eproc/",
        "eproc_trf4_2g": "https://eproc.trf4.jus.br/eproc2trf4/",
    ]
}

/// Provedores de IA (web/ia.js: NOMES_IA, NOMES_ESFORCO, PADRAO_MODELO).
enum ConfigIA {
    static let provedores = ["claude", "codex", "openai"]
    static let padraoModelo: [String: String] = ["claude": "Padrão do Claude Code", "codex": "Padrão da conta"]
    static let esforcosLivres = ["low", "medium", "high", "xhigh", "max"]
    static let fasesPendentes: Set<String> = ["iniciando", "aguardando", "ocupado"]
    static let enderecoDevice = URL(string: "https://auth.openai.com/codex/device")!
    static let chavesOpenAI = URL(string: "https://platform.openai.com/api-keys")!

    static func nome(_ p: String) -> String {
        switch p {
        case "claude": return "Claude"
        case "codex": return "Codex CLI"
        case "openai": return "OpenAI API"
        default: return p
        }
    }

    static func nomeEsforco(_ n: String) -> String {
        switch n {
        case "none": return "Nenhum"
        case "minimal": return "Mínimo"
        case "low": return "Baixo"
        case "medium": return "Médio"
        case "high": return "Alto"
        case "xhigh": return "Muito alto"
        case "max": return "Máximo"
        case "ultra": return "Ultra (com delegação de tarefas)"
        default: return n
        }
    }
}

/// Horários do servidor nas configurações.
enum ConfigDatas {
    private static func data(_ s: String?) -> Date? {
        guard let s, !s.isEmpty else { return nil }
        if let d = ISO8601DateFormatter().date(from: s) { return d }
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = TimeZone(identifier: "UTC")
        f.dateFormat = "yyyy-MM-dd HH:mm:ss"
        return f.date(from: s)
    }

    /// Horário que ainda vai chegar (web/app.js: quandoProxima): "às 14:30", "amanhã às 06:00".
    static func proxima(_ s: String?) -> String {
        guard let d = data(s) else { return "" }
        let fuso = TimeZone(secondsFromGMT: -3 * 3600) ?? TimeZone.current
        let f = DateFormatter()
        f.locale = Locale(identifier: "pt_BR")
        f.timeZone = fuso
        f.dateFormat = "HH:mm"
        let hora = f.string(from: d)
        var calendario = Calendar(identifier: .gregorian)
        calendario.timeZone = fuso
        let agora = Date()
        if calendario.isDate(d, inSameDayAs: agora) { return "às \(hora)" }
        if let amanha = calendario.date(byAdding: .day, value: 1, to: agora), calendario.isDate(d, inSameDayAs: amanha) {
            return "amanhã às \(hora)"
        }
        return Datas.instante(s) ?? ""
    }
}

// MARK: - Respostas decodificadas

/// Usuário da equipe (GET /api/usuarios).
struct ConfigUsuario: Decodable, Identifiable, Hashable {
    var id: Int
    var nome: String
    var login: String
    var admin: Bool
    var ativo: Bool
    var ultimoAcesso: String?
    var eu: Bool
    var podeExcluir: Bool

    enum CodingKeys: String, CodingKey { case id, nome, login, admin, ativo, ultimoAcesso, eu, podeExcluir }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(Int.self, forKey: .id)
        nome = c.texto(.nome) ?? ""
        login = c.texto(.login) ?? ""
        admin = c.booleano(.admin)
        ativo = c.booleano(.ativo)
        ultimoAcesso = c.texto(.ultimoAcesso)
        eu = c.booleano(.eu)
        podeExcluir = c.booleano(.podeExcluir)
    }
}

/// Resposta de POST /api/usuarios.
struct ConfigUsuarioCriado: Decodable {
    var id: Int?

    enum CodingKeys: String, CodingKey { case id }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = c.inteiro(.id)
    }
}

/// Conexão do Codex CLI pela conta do ChatGPT (app/codex.py: estado).
struct ConfigCodex: Decodable, Equatable {
    var instalado: Bool
    var conectado: Bool
    var fase: String
    var tentativa: String?
    var codigo: String?
    var endereco: String?

    enum CodingKeys: String, CodingKey { case instalado, conectado, fase, tentativa, codigo, endereco }

    init(instalado: Bool, conectado: Bool) {
        self.instalado = instalado
        self.conectado = conectado
        fase = conectado ? "conectado" : "desconectado"
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        instalado = c.booleano(.instalado)
        conectado = c.booleano(.conectado)
        fase = c.texto(.fase) ?? (conectado ? "conectado" : "desconectado")
        tentativa = c.texto(.tentativa)
        codigo = c.texto(.codigo)
        endereco = c.texto(.endereco)
    }
}

/// Modelo oferecido por um provedor (app/modelos_ia.py: _item).
struct ConfigModeloIA: Decodable, Identifiable, Hashable {
    var id: String
    var nome: String
    var esforcos: [String]
    var esforcoPadrao: String
    /// Falso para o modelo salvo que não está no catálogo (os níveis aceitos não são conhecidos).
    var conhecido = true

    enum CodingKeys: String, CodingKey { case id, nome, esforcos, esforcoPadrao }

    init(desconhecido id: String) {
        self.id = id
        nome = id
        esforcos = []
        esforcoPadrao = ""
        conhecido = false
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = c.texto(.id) ?? ""
        nome = c.texto(.nome) ?? ""
        esforcos = c.textos(.esforcos)
        esforcoPadrao = c.texto(.esforcoPadrao) ?? ""
    }

    var rotulo: String { !nome.isEmpty && nome != id ? "\(nome) · \(id)" : id }
}

/// Resposta de GET /api/ia/modelos/{provedor}.
struct ConfigModelosIA: Decodable {
    var modelos: [ConfigModeloIA]
    var fonte: String
    var aviso: String

    enum CodingKeys: String, CodingKey { case modelos, fonte, aviso }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let lidos: [ConfigModeloIA] = c.lista(.modelos)
        modelos = lidos.filter { !$0.id.isEmpty }
        fonte = c.texto(.fonte) ?? ""
        aviso = c.texto(.aviso) ?? ""
    }
}

/// Resposta dos testes de IA (POST /api/claude/testar e /api/ia/{provedor}/testar).
struct ConfigTesteIA: Decodable {
    var ok: Bool
    var erro: String?
    var versao: String?

    enum CodingKeys: String, CodingKey { case ok, erro, versao }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        ok = c.booleano(.ok)
        erro = c.texto(.erro)
        versao = c.texto(.versao)
    }
}

// MARK: - Rotas

extension APIClient {
    /// GET /api/config, lido como objeto livre.
    func configuracoes() async throws -> ConfigDados {
        let dados = try await baixar(base.appendingPathComponent("api").appendingPathComponent("config"))
        guard let json = try? JSONSerialization.jsonObject(with: dados) as? [String: Any] else {
            throw ErroAPI(status: 0, mensagem: "O servidor respondeu num formato inesperado. Confira se o endereço é o do Viajud.")
        }
        return ConfigDados(json: json)
    }

    /// POST /api/config (só administrador). Os valores vão como texto, como na web.
    func salvarConfiguracoes(_ valores: [String: String]) async throws {
        let corpo: [String: Any] = valores
        let _: RespostaOK = try await enviar("POST", "/api/config", corpo: corpo)
    }

    /// POST /api/config/segredos: usuário, senha e chave TOTP de cada tribunal, endereços de login, chaves de IA e
    /// `limpar` (lista de segredos a remover). Campos vazios são ignorados pelo servidor.
    func salvarSegredosConfig(_ corpo: [String: Any]) async throws {
        let _: RespostaOK = try await enviar("POST", "/api/config/segredos", corpo: corpo)
    }

    /// POST /api/sistemas/{sistema}/testar. O servidor tenta até três logins (até 480 s).
    func testarLoginSistema(_ sistema: String) async throws {
        let _: RespostaOK = try await enviar("POST", "/api/sistemas/\(sistema)/testar", corpo: [:], tempoLimite: 500)
    }

    /// PUT /api/config/certificado: o .pfx em base64 e a senha.
    func salvarCertificadoEquipe(nome: String, arquivo: String, senha: String) async throws {
        let _: RespostaOK = try await enviar("PUT", "/api/config/certificado",
                                             corpo: ["nome": nome, "arquivo": arquivo, "senha": senha], tempoLimite: 90)
    }

    func removerCertificadoEquipe() async throws {
        let _: RespostaOK = try await enviar("DELETE", "/api/config/certificado", corpo: [:])
    }

    // MARK: equipe

    func usuariosEquipe() async throws -> [ConfigUsuario] {
        try await get("/api/usuarios")
    }

    @discardableResult
    func criarUsuarioEquipe(nome: String, login: String, senha: String, admin: Bool) async throws -> Int? {
        let r: ConfigUsuarioCriado = try await enviar("POST", "/api/usuarios",
                                                      corpo: ["nome": nome, "login": login, "senha": senha, "admin": admin])
        return r.id
    }

    /// PATCH /api/usuarios/{id}: `nome`, `login`, `admin`, `ativo` ou `senha`.
    func alterarUsuarioEquipe(_ id: Int, _ dados: [String: Any]) async throws {
        let _: RespostaOK = try await enviar("PATCH", "/api/usuarios/\(id)", corpo: dados)
    }

    func excluirUsuarioEquipe(_ id: Int) async throws {
        let _: RespostaOK = try await enviar("DELETE", "/api/usuarios/\(id)", corpo: [:])
    }

    // MARK: inteligência artificial

    func testarClaudeConfig() async throws -> ConfigTesteIA {
        try await enviar("POST", "/api/claude/testar", corpo: [:], tempoLimite: 200)
    }

    /// POST /api/ia/{codex|openai}/testar.
    func testarProvedorIAConfig(_ provedor: String) async throws -> ConfigTesteIA {
        try await enviar("POST", "/api/ia/\(provedor)/testar", corpo: [:], tempoLimite: 200)
    }

    func modelosIAConfig(_ provedor: String, atualizar: Bool) async throws -> ConfigModelosIA {
        try await get("/api/ia/modelos/\(provedor)",
                      consulta: atualizar ? [URLQueryItem(name: "atualizar", value: "1")] : [])
    }

    func estadoCodexConfig() async throws -> ConfigCodex {
        try await get("/api/ia/codex")
    }

    /// POST /api/ia/codex/{conectar|cancelar|desconectar}; o cancelamento leva a tentativa em andamento.
    func acaoCodexConfig(_ acao: String, tentativa: String? = nil) async throws -> ConfigCodex {
        var corpo: [String: Any] = [:]
        if acao == "cancelar" { corpo["tentativa"] = tentativa.map { $0 as Any } ?? NSNull() }
        return try await enviar("POST", "/api/ia/codex/\(acao)", corpo: corpo)
    }

    /// PUT /api/ia/openai: modelo e esforço; a chave vazia mantém a salva.
    func salvarOpenAIConfig(modelo: String, esforco: String, chave: String) async throws {
        let _: RespostaOK = try await enviar("PUT", "/api/ia/openai",
                                             corpo: ["modelo": modelo, "esforco": esforco, "chave": chave])
    }
}
