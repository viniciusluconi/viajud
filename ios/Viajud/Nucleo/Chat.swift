import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

// Chat de IA (app/chat.py): conversas gerais, sem processo, com resposta em tempo real (SSE). Os campos vêm em
// snake_case e são lidos com `convertFromSnakeCase`; a leitura é tolerante como a de Modelos.swift.

struct DisponibilidadeChat: Decodable {
    var ok: Bool
    var motivo: String

    enum CodingKeys: String, CodingKey { case ok, motivo }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        ok = (try? c.decodeIfPresent(Bool.self, forKey: .ok)) ?? true
        motivo = c.texto(.motivo) ?? ""
    }
}

/// Conversa na lista (GET /api/chat/conversas).
struct ConversaResumo: Decodable, Hashable, Identifiable {
    var id: Int
    var titulo: String
    var processoId: Int?
    var numero: String?
    var criadoEm: String?
    var atualizadoEm: String?
    var emAndamento: Bool

    enum CodingKeys: String, CodingKey { case id, titulo, processoId, numero, criadoEm, atualizadoEm, emAndamento }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(Int.self, forKey: .id)
        titulo = c.texto(.titulo) ?? ""
        processoId = c.inteiro(.processoId)
        numero = c.texto(.numero)
        criadoEm = c.texto(.criadoEm)
        atualizadoEm = c.texto(.atualizadoEm)
        emAndamento = c.booleano(.emAndamento)
    }
}

struct RespostaConversas: Decodable {
    var ok: Bool
    var motivo: String
    var conversas: [ConversaResumo]

    enum CodingKeys: String, CodingKey { case ok, motivo, conversas }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        ok = (try? c.decodeIfPresent(Bool.self, forKey: .ok)) ?? true
        motivo = c.texto(.motivo) ?? ""
        conversas = c.lista(.conversas)
    }
}

/// Parte de uma mensagem: "texto", "anexo", "mencao", "atividade", "peca", "erro", "aviso" ou "proposta" (legado).
/// Tipos desconhecidos são lidos e ignorados na tela.
struct ParteChat: Decodable, Hashable, Sendable {
    var tipo: String
    var texto: String?
    /// Id do anexo, da menção ou da peça. Número ou texto, conforme o tipo: guardado como texto.
    var id: String?
    var nome: String?
    var anexoTipo: String?
    var alvo: String?
    var rotulo: String?
    var estado: String?
    var erro: String?
    var resumo: String?
    var versaoEsperada: Int?
    var modo: String?
    var processoId: Int?
    var numero: String?
    /// Escopo da regra proposta para o Aprendizado.
    var escopo: String?
    /// Próximos passos sugeridos pela IA no fim da resposta (parte "sugestoes").
    var itens: [String]?

    enum CodingKeys: String, CodingKey {
        case tipo, texto, id, nome, anexoTipo, alvo, rotulo, estado, erro, resumo, versaoEsperada, modo, processoId,
             numero, escopo, itens
    }

    init(tipo: String, texto: String? = nil) {
        self.tipo = tipo
        self.texto = texto
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        tipo = c.texto(.tipo) ?? ""
        texto = c.texto(.texto)
        id = c.texto(.id)
        nome = c.texto(.nome)
        anexoTipo = c.texto(.anexoTipo)
        alvo = c.texto(.alvo)
        rotulo = c.texto(.rotulo)
        estado = c.texto(.estado)
        erro = c.texto(.erro)
        resumo = c.texto(.resumo)
        versaoEsperada = c.inteiro(.versaoEsperada)
        modo = c.texto(.modo)
        processoId = c.inteiro(.processoId)
        numero = c.texto(.numero)
        escopo = c.texto(.escopo)
        itens = try? c.decodeIfPresent([String].self, forKey: .itens)
    }
}

struct MensagemChat: Decodable, Hashable, Identifiable, Sendable {
    var id: Int
    var papel: String
    var partes: [ParteChat]
    var criadoEm: String?

    var ehUsuario: Bool { papel == "usuario" }

    /// Texto corrido das partes "texto".
    var texto: String {
        partes.filter { $0.tipo == "texto" }.compactMap(\.texto).joined()
    }

    enum CodingKeys: String, CodingKey { case id, papel, partes, criadoEm }

    init(id: Int, papel: String, partes: [ParteChat] = [], criadoEm: String? = nil) {
        self.id = id
        self.papel = papel
        self.partes = partes
        self.criadoEm = criadoEm
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = c.inteiro(.id) ?? 0
        papel = c.texto(.papel) ?? "assistente"
        partes = c.lista(.partes)
        criadoEm = c.texto(.criadoEm)
    }
}

/// Arquivo enviado na conversa. `mensagemId` nulo: ainda pendente (vai junto com a próxima mensagem).
struct AnexoChat: Decodable, Hashable, Identifiable {
    var id: Int
    var nome: String
    var tipo: String
    var tamanho: Int?
    var paginas: Int?
    var caracteres: Int?
    var ocr: Bool
    var mensagemId: Int?

    enum CodingKeys: String, CodingKey { case id, nome, tipo, tamanho, paginas, caracteres, ocr, mensagemId }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(Int.self, forKey: .id)
        nome = c.texto(.nome) ?? "arquivo"
        tipo = c.texto(.tipo) ?? "documento"
        tamanho = c.inteiro(.tamanho)
        paginas = c.inteiro(.paginas)
        caracteres = c.inteiro(.caracteres)
        ocr = c.booleano(.ocr)
        mensagemId = c.inteiro(.mensagemId)
    }

    /// Ícone pelo tipo do anexo (também usado nas partes "anexo" das mensagens).
    static func icone(_ tipo: String?) -> String {
        switch tipo {
        case "pdf": "doc.richtext"
        case "imagem": "photo"
        case "texto": "doc.plaintext"
        default: "doc"
        }
    }
}

struct ConversaDetalhe: Decodable {
    var id: Int
    var titulo: String
    var processoId: Int?
    var mensagens: [MensagemChat]
    var pendentes: [AnexoChat]
    var emAndamento: Bool
    var eventos: Int

    enum CodingKeys: String, CodingKey { case id, titulo, processoId, mensagens, pendentes, emAndamento, eventos }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(Int.self, forKey: .id)
        titulo = c.texto(.titulo) ?? ""
        processoId = c.inteiro(.processoId)
        mensagens = c.lista(.mensagens)
        pendentes = c.lista(.pendentes)
        emAndamento = c.booleano(.emAndamento)
        eventos = c.inteiro(.eventos) ?? 0
    }
}

struct RespostaEnvioChat: Decodable {
    var mensagem: MensagemChat?
    var titulo: String?

    enum CodingKeys: String, CodingKey { case mensagem, titulo }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        mensagem = try? c.decodeIfPresent(MensagemChat.self, forKey: .mensagem)
        titulo = c.texto(.titulo)
    }
}

/// Id de uma menção: número (processo) ou texto (sistema, como "projudi").
enum IdMencao: Hashable {
    case numero(Int)
    case texto(String)

    /// Valor para o JSON enviado ao servidor.
    var valor: Any {
        switch self {
        case let .numero(n): return n
        case let .texto(s): return s
        }
    }
}

/// Sugestão do `@` (GET /api/chat/mencoes).
struct ItemMencao: Decodable, Hashable, Identifiable {
    var tipo: String
    var id: IdMencao
    var rotulo: String
    var detalhe: String?
    var sistema: String?

    enum CodingKeys: String, CodingKey { case tipo, id, rotulo, detalhe, sistema }

    init(tipo: String, id: IdMencao, rotulo: String, detalhe: String? = nil) {
        self.tipo = tipo
        self.id = id
        self.rotulo = rotulo
        self.detalhe = detalhe
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        tipo = c.texto(.tipo) ?? "processo"
        if let n = try? c.decode(Int.self, forKey: .id) {
            id = .numero(n)
        } else {
            id = .texto(c.texto(.id) ?? "")
        }
        rotulo = c.texto(.rotulo) ?? ""
        detalhe = c.texto(.detalhe)
        sistema = c.texto(.sistema)
    }
}

struct RespostaMencoes: Decodable {
    var itens: [ItemMencao]

    enum CodingKeys: String, CodingKey { case itens }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        itens = c.lista(.itens)
    }
}

/// Menção escolhida no compositor, enviada junto com a mensagem.
struct MencaoChat: Hashable {
    var tipo: String
    var id: IdMencao
    var rotulo: String

    var json: [String: Any] { ["tipo": tipo, "id": id.valor] }
}

/// Resumo do dia no estado vazio do chat (GET /api/chat/resumo).
struct ResumoDia: Decodable {
    struct Item: Decodable, Hashable {
        var id: Int
        var numero: String
        var sistema: String?
        var detalhe: String?
        var prazo: String?

        enum CodingKeys: String, CodingKey { case id, numero, sistema, detalhe, prazo }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            id = try c.decode(Int.self, forKey: .id)
            numero = c.texto(.numero) ?? ""
            sistema = c.texto(.sistema)
            detalhe = c.texto(.detalhe)
            prazo = c.texto(.prazo)
        }
    }

    struct Grupo: Decodable {
        var total: Int
        var itens: [Item]

        enum CodingKeys: String, CodingKey { case total, itens }

        init() {
            total = 0
            itens = []
        }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            itens = c.lista(.itens)
            total = c.inteiro(.total) ?? itens.count
        }
    }

    var data: String?
    var novas: Grupo
    var prazos: Grupo
    var prontas: Grupo

    var vazio: Bool { novas.total == 0 && prazos.total == 0 && prontas.total == 0 }

    enum CodingKeys: String, CodingKey { case data, novas, prazos, prontas }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        data = c.texto(.data)
        novas = (try? c.decodeIfPresent(Grupo.self, forKey: .novas)) ?? Grupo()
        prazos = (try? c.decodeIfPresent(Grupo.self, forKey: .prazos)) ?? Grupo()
        prontas = (try? c.decodeIfPresent(Grupo.self, forKey: .prontas)) ?? Grupo()
    }
}

/// Evento do fluxo SSE da resposta: "texto" (trecho a acrescentar), "atividade", "peca" ou "fim".
struct EventoChat: Decodable, Sendable {
    var tipo: String
    var texto: String?
    var parte: ParteChat?
    var mensagem: MensagemChat?

    enum CodingKeys: String, CodingKey { case tipo, texto, parte, mensagem }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        tipo = c.texto(.tipo) ?? ""
        texto = c.texto(.texto)
        parte = try? c.decodeIfPresent(ParteChat.self, forKey: .parte)
        mensagem = try? c.decodeIfPresent(MensagemChat.self, forKey: .mensagem)
    }
}

/// Evento recebido, com o número do evento (`id:`) para retomar o fluxo com `desde`.
struct EventoRecebido: Sendable {
    var numero: Int?
    var evento: EventoChat
}

// MARK: - Leitura do fluxo SSE

/// Junta os bytes do fluxo em linhas (sem o "\n" nem o "\r" final).
struct DivisorLinhas {
    private var buffer: [UInt8] = []

    mutating func byte(_ b: UInt8) -> String? {
        guard b == 0x0A else {
            buffer.append(b)
            return nil
        }
        if buffer.last == 0x0D { buffer.removeLast() }
        let linha = String(decoding: buffer, as: UTF8.self)
        buffer.removeAll(keepingCapacity: true)
        return linha
    }
}

/// Server-Sent Events: recebe as linhas e devolve o evento quando chega a linha em branco que o fecha.
/// Linhas que começam com ":" são ping e são ignoradas.
struct LeitorSSE {
    struct Evento: Equatable {
        var id: String?
        var dados: String
    }

    private var dados: [String] = []
    private var id: String?

    mutating func linha(_ linha: String) -> Evento? {
        if linha.isEmpty {
            defer {
                dados = []
                id = nil
            }
            guard !dados.isEmpty else { return nil }
            return Evento(id: id, dados: dados.joined(separator: "\n"))
        }
        if linha.hasPrefix(":") { return nil }
        let campo: Substring
        var valor: Substring
        if let i = linha.firstIndex(of: ":") {
            campo = linha[..<i]
            valor = linha[linha.index(after: i)...]
            if valor.hasPrefix(" ") { valor = valor.dropFirst() }
        } else {
            campo = linha[...]
            valor = ""
        }
        switch campo {
        case "data": dados.append(String(valor))
        case "id": id = String(valor)
        default: break
        }
        return nil
    }
}

// MARK: - Texto

enum TextoChat {
    /// Termo do `@` que está sendo digitado no fim do texto ("Fale do @0001" → "0001"); nil se não há menção aberta.
    static func termoMencao(_ texto: String) -> String? {
        guard let arroba = texto.lastIndex(of: "@") else { return nil }
        if arroba != texto.startIndex, !texto[texto.index(before: arroba)].isWhitespace { return nil }
        let termo = texto[texto.index(after: arroba)...]
        guard termo.count <= 60, !termo.contains(where: { $0.isWhitespace }) else { return nil }
        return String(termo)
    }

    /// O texto sem o bloco <sugestoes> que a IA escreve no fim (os próximos passos viram botões), inclusive enquanto
    /// a resposta chega aos pedaços. Sem o bloco, o texto fica como veio: os espaços das pontas ligam os pedaços.
    static func semSugestoes(_ texto: String) -> String {
        var corte: String.Index?
        if let r = texto.range(of: "<sugest", options: [.caseInsensitive]) {
            corte = r.lowerBound
        } else if let r = texto.range(of: "<", options: .backwards), texto[r.lowerBound...].count <= 7,
                  "<sugest".hasPrefix(texto[r.lowerBound...].lowercased()) {
            corte = r.lowerBound
        }
        guard let corte else { return texto }
        var t = String(texto[..<corte])
        while let ultimo = t.last, ultimo.isWhitespace { t.removeLast() }
        return t
    }

    /// Tabela em Markdown vira lista (no celular não há largura para colunas): uma linha por item, com as células
    /// separadas por "·". O cabeçalho e a linha de separação saem.
    static func tabelasEmLista(_ linhas: [String]) -> [String] {
        var saida: [String] = []
        var tabela: [String] = []
        func separador(_ linha: String) -> Bool {
            let t = linha.trimmingCharacters(in: .whitespaces)
            return t.contains("-") && t.allSatisfy { "|-: ".contains($0) }
        }
        func celulas(_ linha: String) -> [String] {
            var t = linha.trimmingCharacters(in: .whitespaces)
            if t.hasPrefix("|") { t.removeFirst() }
            if t.hasSuffix("|") { t.removeLast() }
            return t.components(separatedBy: "|").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
        }
        func fechar() {
            guard !tabela.isEmpty else { return }
            let corpo = tabela.count > 1 && separador(tabela[1]) ? Array(tabela.dropFirst(2)) : tabela
            for linha in corpo where !separador(linha) {
                let itens = celulas(linha)
                if !itens.isEmpty { saida.append("- " + itens.joined(separator: " · ")) }
            }
            tabela = []
        }
        for linha in linhas {
            let t = linha.trimmingCharacters(in: .whitespaces)
            if t.count > 1, t.hasPrefix("|"), t.hasSuffix("|") {
                tabela.append(linha)
            } else {
                fechar()
                saida.append(linha)
            }
        }
        fechar()
        return saida
    }

    /// Markdown simples das respostas: negrito, itálico, código e links (inline), com títulos em negrito, listas
    /// com marcador e tabelas como listas. As quebras de linha são mantidas.
    static func markdown(_ texto: String) -> AttributedString {
        let brutas = texto.replacingOccurrences(of: "\r", with: "").components(separatedBy: "\n")
        let linhas = tabelasEmLista(brutas).map { linha -> String in
            let recuo = String(linha.prefix(while: { $0 == " " }))
            let resto = linha.dropFirst(recuo.count)
            if resto.hasPrefix("#") {
                let titulo = resto.drop(while: { $0 == "#" }).trimmingCharacters(in: .whitespaces)
                return titulo.isEmpty ? "" : "**\(titulo)**"
            }
            if resto.hasPrefix("- ") || resto.hasPrefix("* ") || resto.hasPrefix("• ") {
                return recuo + "•  " + String(resto.dropFirst(2))
            }
            if resto.count >= 3, resto.allSatisfy({ $0 == "-" || $0 == "*" || $0 == "_" }) {
                return "──────────"
            }
            return linha
        }
        let fonte = linhas.joined(separator: "\n")
        let opcoes = AttributedString.MarkdownParsingOptions(interpretedSyntax: .inlineOnlyPreservingWhitespace)
        return (try? AttributedString(markdown: fonte, options: opcoes)) ?? AttributedString(texto)
    }
}

/// Partes de uma resposta como blocos da tela: as atividades consecutivas viram um grupo ("N consultas").
struct BlocoChat: Identifiable, Hashable {
    enum Tipo: Hashable {
        case texto(String)
        case atividades([String])
        case peca(ParteChat)
        case anexo(ParteChat)
        case mencao(ParteChat)
        case erro(String)
        case aviso(String)
        case proposta(String)
        /// Regra proposta pela IA para o Aprendizado (vale depois de salva).
        case regra(ParteChat)
    }

    var id: Int
    var tipo: Tipo

    /// Ordem de leitura (a mesma do servidor, chat.ordenar_partes): o texto com as consultas, depois a peça e, no fim,
    /// o aviso de interrupção ou a falha. A IA pode chamar gerar_peca antes de escrever o relatório: a peça fica por
    /// último, depois dele.
    static func ordem(_ tipo: String) -> Int {
        switch tipo {
        case "peca", "proposta", "regra": return 1
        case "aviso", "erro": return 2
        default: return 0
        }
    }

    static func agrupar(_ partes: [ParteChat]) -> [BlocoChat] {
        let ordenadas = partes.enumerated()
            .sorted { (ordem($0.element.tipo), $0.offset) < (ordem($1.element.tipo), $1.offset) }
        var blocos: [BlocoChat] = []
        var atividades: [String] = []
        // Posição original do último texto: dois textos que a peça separava (a IA escreveu, pediu a peça e continuou)
        // ficam juntos depois da ordenação, mas em parágrafos separados.
        var posicaoTexto = -2
        func fecharAtividades() {
            if !atividades.isEmpty {
                blocos.append(BlocoChat(id: blocos.count, tipo: .atividades(atividades)))
                atividades = []
            }
        }
        for (posicao, p) in ordenadas {
            if p.tipo == "atividade" {
                atividades.append(p.texto ?? "Consulta")
                continue
            }
            let tipo: Tipo?
            let texto = p.tipo == "texto" ? TextoChat.semSugestoes(p.texto ?? "") : (p.texto ?? "")
            switch p.tipo {
            case "texto" where !texto.isEmpty: tipo = .texto(texto)
            case "peca": tipo = .peca(p)
            case "anexo": tipo = .anexo(p)
            case "mencao": tipo = .mencao(p)
            case "erro": tipo = .erro(texto.isEmpty ? (p.erro ?? "Erro na resposta.") : texto)
            case "aviso" where !texto.isEmpty: tipo = .aviso(texto)
            case "proposta": tipo = .proposta(p.resumo ?? (texto.isEmpty ? "Proposta de peça" : texto))
            case "regra" where !texto.isEmpty: tipo = .regra(p)
            default: tipo = nil
            }
            guard let tipo else { continue }
            fecharAtividades()
            if case let .texto(t) = tipo, let ultimo = blocos.last, case let .texto(anterior) = ultimo.tipo {
                let separador = posicao == posicaoTexto + 1 ? "" : "\n\n"
                blocos[blocos.count - 1].tipo = .texto(anterior + separador + t)
            } else {
                blocos.append(BlocoChat(id: blocos.count, tipo: tipo))
            }
            if case .texto = tipo { posicaoTexto = posicao }
        }
        fecharAtividades()
        return blocos
    }
}

// MARK: - API

extension APIClient {
    func chatDisponivel() async throws -> DisponibilidadeChat {
        try await get("/api/chat/disponivel")
    }

    /// Conversas gerais (sem processo) do usuário.
    func conversasChat() async throws -> RespostaConversas {
        try await get("/api/chat/conversas")
    }

    /// Nova conversa. Sem processo: conversa geral.
    func criarConversa(processoId: Int? = nil) async throws -> ConversaDetalhe {
        try await enviar("POST", "/api/chat/conversas", corpo: ["processo_id": processoId.map { $0 as Any } ?? NSNull()])
    }

    func conversaChat(_ id: Int) async throws -> ConversaDetalhe {
        try await get("/api/chat/conversas/\(id)")
    }

    func renomearConversa(_ id: Int, titulo: String) async throws {
        let _: RespostaOK = try await enviar("PATCH", "/api/chat/conversas/\(id)", corpo: ["titulo": titulo])
    }

    func apagarConversa(_ id: Int) async throws {
        let _: RespostaOK = try await enviar("DELETE", "/api/chat/conversas/\(id)", corpo: [:])
    }

    func enviarMensagemChat(conversa: Int, texto: String, anexos: [Int], mencoes: [MencaoChat]) async throws -> RespostaEnvioChat {
        try await enviar("POST", "/api/chat/conversas/\(conversa)/mensagens",
                         corpo: ["texto": texto, "anexos": anexos, "mencoes": mencoes.map(\.json)])
    }

    func pararChat(_ conversa: Int) async throws {
        let _: RespostaOK = try await enviar("POST", "/api/chat/conversas/\(conversa)/parar", corpo: [:])
    }

    func removerAnexoChat(conversa: Int, anexo: Int) async throws {
        let _: RespostaOK = try await enviar("DELETE", "/api/chat/conversas/\(conversa)/anexos/\(anexo)", corpo: [:])
    }

    func mencoesChat(_ termo: String) async throws -> RespostaMencoes {
        try await get("/api/chat/mencoes", consulta: [URLQueryItem(name: "q", value: termo)])
    }

    func resumoChat() async throws -> ResumoDia {
        try await get("/api/chat/resumo")
    }

    /// Salva no Aprendizado ("salvar") ou descarta ("descartar") a regra que a IA propôs na conversa.
    func regraChat(conversa: Int, regra: String, acao: String) async throws -> ParteChat {
        try await enviar("POST", "/api/chat/conversas/\(conversa)/regras/\(regra)/\(acao)", corpo: [:])
    }

    /// Arquivo de um anexo da conversa (para abrir no ArquivoView).
    func urlAnexoChat(conversa: Int, anexo: Int) -> URL {
        enderecoChat("/api/chat/conversas/\(conversa)/anexos/\(anexo)")
    }

    /// Envia um arquivo para a conversa (multipart, campo "arquivo"). Ele fica pendente até a próxima mensagem.
    func anexarChat(conversa: Int, nome: String, dados: Data, tipo: String) async throws -> AnexoChat {
        let fronteira = "ViajudChat" + UUID().uuidString.replacingOccurrences(of: "-", with: "")
        let nomeSeguro = nome.replacingOccurrences(of: "\"", with: "%22")
            .replacingOccurrences(of: "\r", with: "").replacingOccurrences(of: "\n", with: "")
        var corpo = Data()
        corpo.append(Data("--\(fronteira)\r\n".utf8))
        corpo.append(Data("Content-Disposition: form-data; name=\"arquivo\"; filename=\"\(nomeSeguro)\"\r\n".utf8))
        corpo.append(Data("Content-Type: \(tipo)\r\n\r\n".utf8))
        corpo.append(dados)
        corpo.append(Data("\r\n--\(fronteira)--\r\n".utf8))
        var pedido = URLRequest(url: enderecoChat("/api/chat/conversas/\(conversa)/anexos"))
        pedido.httpMethod = "POST"
        pedido.setValue("1", forHTTPHeaderField: "X-Viajud")
        pedido.setValue("multipart/form-data; boundary=\(fronteira)", forHTTPHeaderField: "Content-Type")
        pedido.setValue("application/json", forHTTPHeaderField: "Accept")
        pedido.httpBody = corpo
        pedido.timeoutInterval = 180
        let resposta = try await executarChat(pedido)
        do {
            return try Self.decodificador.decode(AnexoChat.self, from: resposta)
        } catch {
            throw ErroAPI(status: 0, mensagem: "O servidor respondeu num formato inesperado. Confira se o endereço é o do Viajud.")
        }
    }

    /// Eventos da resposta em andamento (SSE), pela mesma URLSession e cookie de sessão dos outros pedidos.
    /// O fluxo termina depois do evento "fim". Sem resposta em andamento, o servidor manda só o "fim".
    func eventosChat(conversa: Int, desde: Int) -> AsyncThrowingStream<EventoRecebido, Error> {
        AsyncThrowingStream { continuacao in
            let tarefa = Task {
                do {
                    var pedido = URLRequest(url: enderecoChat("/api/chat/conversas/\(conversa)/eventos",
                                                              consulta: [URLQueryItem(name: "desde", value: String(desde))]))
                    pedido.setValue("text/event-stream", forHTTPHeaderField: "Accept")
                    pedido.setValue("1", forHTTPHeaderField: "X-Viajud")
                    pedido.cachePolicy = .reloadIgnoringLocalCacheData
                    // Tempo máximo sem receber nada: o servidor manda um ping a cada 15 s.
                    pedido.timeoutInterval = 90
                    let (bytes, resposta) = try await sessao.bytes(for: pedido)
                    guard let http = resposta as? HTTPURLResponse else {
                        throw ErroAPI(status: 0, mensagem: "Resposta inválida do servidor.")
                    }
                    guard (200..<300).contains(http.statusCode) else {
                        var corpo = Data()
                        for try await b in bytes {
                            corpo.append(b)
                            if corpo.count > 65_536 { break }
                        }
                        if http.statusCode == ErroAPI.sessaoExpirada { aoExpirar?() }
                        throw ErroAPI(status: http.statusCode, mensagem: Self.detalhe(corpo, status: http.statusCode))
                    }
                    var divisor = DivisorLinhas()
                    var leitor = LeitorSSE()
                    for try await b in bytes {
                        guard let linha = divisor.byte(b), let ev = leitor.linha(linha) else { continue }
                        guard let evento = try? Self.decodificador.decode(EventoChat.self, from: Data(ev.dados.utf8)) else {
                            continue
                        }
                        continuacao.yield(EventoRecebido(numero: ev.id.flatMap { Int($0) }, evento: evento))
                        if evento.tipo == "fim" { break }
                    }
                    continuacao.finish()
                } catch let erro as URLError {
                    continuacao.finish(throwing: ErroAPI(status: 0, mensagem: Self.mensagem(erro)))
                } catch {
                    continuacao.finish(throwing: error)
                }
            }
            continuacao.onTermination = { _ in tarefa.cancel() }
        }
    }

    // MARK: base do chat

    /// Mesmo endereço que o APIClient monta para as outras rotas (base do servidor + caminho já codificado).
    private func enderecoChat(_ caminho: String, consulta: [URLQueryItem] = []) -> URL {
        var c = URLComponents(url: base, resolvingAgainstBaseURL: false)!
        let prefixo = c.percentEncodedPath.hasSuffix("/") ? String(c.percentEncodedPath.dropLast()) : c.percentEncodedPath
        c.percentEncodedPath = prefixo + caminho
        c.queryItems = consulta.isEmpty ? nil : consulta
        return c.url!
    }

    /// Executa o pedido com a sessão do app e trata os erros como os outros pedidos (`{"detail": "..."}`, 401).
    private func executarChat(_ pedido: URLRequest) async throws -> Data {
        let dados: Data
        let resposta: URLResponse
        do {
            (dados, resposta) = try await sessao.data(for: pedido)
        } catch let erro as URLError {
            throw ErroAPI(status: 0, mensagem: Self.mensagem(erro))
        }
        guard let http = resposta as? HTTPURLResponse else {
            throw ErroAPI(status: 0, mensagem: "Resposta inválida do servidor.")
        }
        guard (200..<300).contains(http.statusCode) else {
            if http.statusCode == ErroAPI.sessaoExpirada { aoExpirar?() }
            throw ErroAPI(status: http.statusCode, mensagem: Self.detalhe(dados, status: http.statusCode))
        }
        return dados
    }
}
