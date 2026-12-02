import Foundation

// Respostas da API do servidor Viajud (app/main.py e app/pipeline.py). Os campos vêm em snake_case e são lidos com
// `convertFromSnakeCase`. A leitura é tolerante: um campo ausente ou com o tipo inesperado não derruba a tela.

struct Usuario: Decodable, Equatable, Hashable {
    let id: Int
    let nome: String
    let login: String
    let admin: Bool

    enum CodingKeys: String, CodingKey { case id, nome, login, admin }

    init(id: Int, nome: String, login: String, admin: Bool) {
        self.id = id
        self.nome = nome
        self.login = login
        self.admin = admin
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(Int.self, forKey: .id)
        nome = c.texto(.nome) ?? ""
        login = c.texto(.login) ?? ""
        admin = c.booleano(.admin)
    }
}

struct EstadoInicial: Decodable {
    let temUsuario: Bool
    let usuario: Usuario?
    let versao: String?

    enum CodingKeys: String, CodingKey { case temUsuario, usuario, versao }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        temUsuario = c.booleano(.temUsuario)
        usuario = try? c.decodeIfPresent(Usuario.self, forKey: .usuario)
        versao = c.texto(.versao)
    }
}

struct Perfil: Decodable {
    let id: Int
    let nome: String
    let login: String
    let admin: Bool
    let ultimoAcesso: String?
    let sessoes: Int?

    enum CodingKeys: String, CodingKey { case id, nome, login, admin, ultimoAcesso, sessoes }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(Int.self, forKey: .id)
        nome = c.texto(.nome) ?? ""
        login = c.texto(.login) ?? ""
        admin = c.booleano(.admin)
        ultimoAcesso = c.texto(.ultimoAcesso)
        sessoes = c.inteiro(.sessoes)
    }
}

struct Intimacao: Decodable, Hashable {
    var evento: String?
    var dataEnvio: String?
    var ultimoDiaCiencia: String?
    var inicioPrazo: String?
    var finalPrazo: String?
    var prazo: String?
    var destino: String?
    var parteJuizo: String?
    var classe: String?
    var assunto: String?
    var juizo: String?
    var situacao: String?
    var linhas: [String] = []

    enum CodingKeys: String, CodingKey {
        case evento, dataEnvio, ultimoDiaCiencia, inicioPrazo, finalPrazo, prazo, destino, parteJuizo, classe,
             assunto, juizo, situacao, linhas
    }

    init(evento: String? = nil, linhas: [String] = []) {
        self.evento = evento
        self.linhas = linhas
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        evento = c.texto(.evento)
        dataEnvio = c.texto(.dataEnvio)
        ultimoDiaCiencia = c.texto(.ultimoDiaCiencia)
        inicioPrazo = c.texto(.inicioPrazo)
        finalPrazo = c.texto(.finalPrazo)
        prazo = c.texto(.prazo)
        destino = c.texto(.destino)
        parteJuizo = c.texto(.parteJuizo)
        classe = c.texto(.classe)
        assunto = c.texto(.assunto)
        juizo = c.texto(.juizo)
        situacao = c.texto(.situacao)
        linhas = c.textos(.linhas)
    }

    /// Partes e juízo, como na lista do tribunal.
    var partes: String? {
        if !linhas.isEmpty { return linhas.joined(separator: " · ") }
        return parteJuizo ?? juizo
    }
}

struct Arquivo: Decodable, Hashable, Identifiable {
    var tipo: String
    var rotulo: String?
    var nome: String
    var caminho: String

    var id: String { caminho }
    var ehPeca: Bool { tipo == "peca_pdf" }
    var ehPDF: Bool { nome.lowercased().hasSuffix(".pdf") }

    enum CodingKeys: String, CodingKey { case tipo, rotulo, nome, caminho }

    init(tipo: String, rotulo: String? = nil, nome: String, caminho: String) {
        self.tipo = tipo
        self.rotulo = rotulo
        self.nome = nome
        self.caminho = caminho
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        tipo = c.texto(.tipo) ?? ""
        rotulo = c.texto(.rotulo)
        caminho = c.texto(.caminho) ?? ""
        nome = c.texto(.nome) ?? (caminho.split(separator: "/").last.map(String.init) ?? "")
    }
}

struct ResumoAnalise: Decodable, Hashable {
    var providencia: String?
    var cliente: String?
    var gerarPeca: Bool?
    var dependeDoCliente: Bool?
    var termo: String?

    enum CodingKeys: String, CodingKey { case providencia, cliente, gerarPeca, dependeDoCliente, termo }

    init(providencia: String? = nil, cliente: String? = nil, termo: String? = nil) {
        self.providencia = providencia
        self.cliente = cliente
        self.termo = termo
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        providencia = c.texto(.providencia)
        cliente = c.texto(.cliente)
        gerarPeca = try? c.decodeIfPresent(Bool.self, forKey: .gerarPeca)
        dependeDoCliente = try? c.decodeIfPresent(Bool.self, forKey: .dependeDoCliente)
        termo = c.texto(.termo)
    }
}

/// Processo como aparece na lista (fila) e no topo da página do processo.
struct Processo: Decodable, Hashable, Identifiable {
    var id: Int
    var sistema: String
    var numero: String
    var intimacoes: [Intimacao] = []
    var status: String = "nova"
    var mensagem: String = ""
    var estadoProtocolo: String?
    var protocolo: String?
    var mensagemProtocolo: String?
    var estadoRenuncia: String?
    var prazoCorrendo = false
    var temProtocoloIncerto = false
    var temRenunciaIncerta = false
    var somenteLista = false
    var bloqueadoPor: Int?
    var bloqueadoNome: String?
    var bloqueadoEm: String?
    var atualizadoEm: String?
    var versao = 0
    var novaIntimacao = false
    var analiseAtual = false
    var temColeta = false
    var temOrientacao = false
    var resumo: ResumoAnalise?
    var arquivos: [Arquivo] = []
    /// Classe e juízo da capa coletada (app/capa.py).
    var capa: CapaProcesso?
    /// eproc: renúncia ao prazo disponível e se o protocolo atual é uma renúncia.
    var renunciaEproc: RenunciaEprocResumo?
    /// Projudi: a renúncia de cada intimação, na ordem de `intimacoes`.
    var renunciaAtos: [AtoRenuncia] = []

    enum CodingKeys: String, CodingKey {
        case id, sistema, numero, intimacoes, status, mensagem, estadoProtocolo, protocolo, mensagemProtocolo,
             estadoRenuncia, prazoCorrendo, temProtocoloIncerto, temRenunciaIncerta, somenteLista, bloqueadoPor,
             bloqueadoNome, bloqueadoEm, atualizadoEm, versao, novaIntimacao, analiseAtual, temColeta, temOrientacao,
             resumo, arquivos, capa, renunciaEproc, renunciaAtos
    }

    init(id: Int, sistema: String, numero: String, status: String = "nova") {
        self.id = id
        self.sistema = sistema
        self.numero = numero
        self.status = status
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(Int.self, forKey: .id)
        sistema = c.texto(.sistema) ?? "projudi"
        numero = c.texto(.numero) ?? ""
        intimacoes = c.lista(.intimacoes)
        status = c.texto(.status) ?? "nova"
        mensagem = c.texto(.mensagem) ?? ""
        estadoProtocolo = c.texto(.estadoProtocolo)
        protocolo = c.texto(.protocolo)
        mensagemProtocolo = c.texto(.mensagemProtocolo)
        estadoRenuncia = c.texto(.estadoRenuncia)
        prazoCorrendo = c.booleano(.prazoCorrendo)
        temProtocoloIncerto = c.booleano(.temProtocoloIncerto)
        temRenunciaIncerta = c.booleano(.temRenunciaIncerta)
        somenteLista = c.booleano(.somenteLista)
        bloqueadoPor = c.inteiro(.bloqueadoPor)
        bloqueadoNome = c.texto(.bloqueadoNome)
        bloqueadoEm = c.texto(.bloqueadoEm)
        atualizadoEm = c.texto(.atualizadoEm)
        versao = c.inteiro(.versao) ?? 0
        novaIntimacao = c.booleano(.novaIntimacao)
        analiseAtual = c.booleano(.analiseAtual)
        temColeta = c.booleano(.temColeta)
        temOrientacao = c.booleano(.temOrientacao)
        resumo = try? c.decodeIfPresent(ResumoAnalise.self, forKey: .resumo)
        arquivos = c.lista(.arquivos)
        capa = try? c.decodeIfPresent(CapaProcesso.self, forKey: .capa)
        renunciaEproc = try? c.decodeIfPresent(RenunciaEprocResumo.self, forKey: .renunciaEproc)
        renunciaAtos = c.lista(.renunciaAtos)
    }

    var peca: Arquivo? { arquivos.first(where: \.ehPeca) }

    /// Classe para a lista e o cabeçalho (como na web: a da capa ou, no eproc, a da lista do tribunal).
    var classeExibida: String {
        let projudi = !Sistemas.ehEproc(sistema)
        return Formatacao.capitalizar(capa?.classe ?? (projudi ? nil : intimacoes.first?.classe))
    }

    /// Juízo por extenso com a UF ("3º Juizado Especial Cível… de Cascavel/PR").
    var juizoExibido: String {
        var bruto: String? = capa?.juizo
        if bruto == nil, let primeiro = intimacoes.first {
            if Sistemas.ehEproc(sistema) {
                bruto = primeiro.juizo
            } else if primeiro.linhas.count > 1 {
                bruto = primeiro.linhas[1]
            }
        }
        return Formatacao.juizo(bruto, sistema: sistema)
    }

    /// Partes do processo: as da análise, se houver, ou as da intimação.
    var partes: String? {
        if let cliente = resumo?.cliente, !cliente.isEmpty { return cliente }
        return intimacoes.lazy.compactMap { $0.linhas.first ?? $0.parteJuizo }.first
    }
}

struct PrazoResultado: Decodable, Hashable {
    var termoFinalEstimado: String?
    var inicio: String?
    var dias: String?
    var observacao: String?

    enum CodingKeys: String, CodingKey { case termoFinalEstimado, inicio, dias, observacao }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        termoFinalEstimado = c.texto(.termoFinalEstimado)
        inicio = c.texto(.inicio)
        dias = c.texto(.dias)
        observacao = c.texto(.observacao)
    }
}

/// Resultado da análise feita pela IA (pipeline.normalizar_resultado).
struct Resultado: Decodable, Hashable {
    var providencia: String?
    var justificativa: String?
    var cliente: String?
    var poloCliente: String?
    var parteContraria: String?
    var fase: String?
    var modeloUtilizado: String?
    var mensagemCliente: String?
    var regraSugerida: String?
    var motivoSemPeca: String?
    var gerarPeca: Bool?
    var dependeDoCliente: Bool?
    var documentosAnexar: [String] = []
    var riscos: [String] = []
    var observacoes: [String] = []
    var prazo: PrazoResultado?

    enum CodingKeys: String, CodingKey {
        case providencia, justificativa, cliente, poloCliente, parteContraria, fase, modeloUtilizado, mensagemCliente,
             regraSugerida, motivoSemPeca, gerarPeca, dependeDoCliente, documentosAnexar, riscos, observacoes, prazo
    }

    init() {}

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        providencia = c.texto(.providencia)
        justificativa = c.texto(.justificativa)
        cliente = c.texto(.cliente)
        poloCliente = c.texto(.poloCliente)
        parteContraria = c.texto(.parteContraria)
        fase = c.texto(.fase)
        modeloUtilizado = c.texto(.modeloUtilizado)
        mensagemCliente = c.texto(.mensagemCliente)
        regraSugerida = c.texto(.regraSugerida)
        motivoSemPeca = c.texto(.motivoSemPeca)
        gerarPeca = try? c.decodeIfPresent(Bool.self, forKey: .gerarPeca)
        dependeDoCliente = try? c.decodeIfPresent(Bool.self, forKey: .dependeDoCliente)
        documentosAnexar = c.textos(.documentosAnexar)
        riscos = c.textos(.riscos)
        observacoes = c.textos(.observacoes)
        prazo = try? c.decodeIfPresent(PrazoResultado.self, forKey: .prazo)
    }

    var vazio: Bool { (providencia ?? "").isEmpty && (justificativa ?? "").isEmpty }
}

struct Versao: Decodable, Hashable, Identifiable {
    var versao: Int
    var adendo: String?
    var criadoEm: String?
    var usuario: String?
    var arquivos: [Arquivo] = []

    var id: Int { versao }

    enum CodingKeys: String, CodingKey { case versao, adendo, criadoEm, usuario, arquivos }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        versao = c.inteiro(.versao) ?? 0
        adendo = c.texto(.adendo)
        criadoEm = c.texto(.criadoEm)
        usuario = c.texto(.usuario)
        arquivos = c.lista(.arquivos)
    }
}

/// Protocolo (Projudi ou eproc) ou renúncia registrados no processo.
struct RegistroProtocolo: Decodable, Hashable, Identifiable {
    var id: Int
    var estado: String?
    var recibo: String?
    var mensagem: String?
    var tipo: String?
    var evento: String?
    var usuario: String?
    var atualizadoEm: String?
    var versao: Int?
    var usuarioId: Int?
    /// eproc: o registro é uma renúncia ao prazo (e não uma petição).
    var renuncia: Bool

    enum CodingKeys: String, CodingKey {
        case id, estado, recibo, mensagem, tipo, evento, usuario, atualizadoEm, versao, usuarioId, renuncia
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        usuarioId = c.inteiro(.usuarioId)
        renuncia = c.booleano(.renuncia)
        id = c.inteiro(.id) ?? 0
        estado = c.texto(.estado)
        recibo = c.texto(.recibo)
        mensagem = c.texto(.mensagem)
        tipo = c.texto(.tipo)
        evento = c.texto(.evento)
        usuario = c.texto(.usuario)
        atualizadoEm = c.texto(.atualizadoEm)
        versao = c.inteiro(.versao)
    }
}

struct DocumentoColetado: Decodable, Hashable, Identifiable {
    var ref: String?
    var rotulo: String?
    var data: String?
    var motivo: String?
    var arquivo: String?
    var integra: Bool
    var ocr: Bool

    var id: String { (ref ?? "") + "|" + (arquivo ?? rotulo ?? "") }

    enum CodingKeys: String, CodingKey { case ref, rotulo, data, motivo, arquivo, integra, ocr }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        ref = c.texto(.ref)
        rotulo = c.texto(.rotulo)
        data = c.texto(.data)
        motivo = c.texto(.motivo)
        arquivo = c.texto(.arquivo)
        integra = (try? c.decodeIfPresent(Bool.self, forKey: .integra)) ?? true
        ocr = c.booleano(.ocr)
    }
}

struct Coleta: Decodable, Hashable {
    var coletadoEm: String?
    var eventos: Int?
    var origem: String?
    var paginas: Int?
    var documentos: [DocumentoColetado] = []
    var avisos: [String] = []

    enum CodingKeys: String, CodingKey { case coletadoEm, eventos, origem, paginas, documentos, avisos }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        coletadoEm = c.texto(.coletadoEm)
        eventos = c.inteiro(.eventos)
        origem = c.texto(.origem)
        paginas = c.inteiro(.paginas)
        documentos = c.lista(.documentos)
        avisos = c.textos(.avisos)
    }
}

/// Página do processo (pipeline.detalhe).
struct DetalheProcesso: Decodable {
    var processo: Processo
    var orientacao: String
    var resultado: Resultado
    var versoes: [Versao]
    var protocolos: [RegistroProtocolo]
    var renuncias: [RegistroProtocolo]
    var coleta: Coleta?

    enum CodingKeys: String, CodingKey { case orientacao, resultado, versoes, protocolos, renuncias, coleta }

    init(processo: Processo, resultado: Resultado = Resultado()) {
        self.processo = processo
        self.orientacao = ""
        self.resultado = resultado
        self.versoes = []
        self.protocolos = []
        self.renuncias = []
        self.coleta = nil
    }

    init(from decoder: Decoder) throws {
        processo = try Processo(from: decoder)
        let c = try decoder.container(keyedBy: CodingKeys.self)
        orientacao = c.texto(.orientacao) ?? ""
        resultado = (try? c.decodeIfPresent(Resultado.self, forKey: .resultado)) ?? Resultado()
        versoes = c.lista(.versoes)
        protocolos = c.lista(.protocolos)
        renuncias = c.lista(.renuncias)
        coleta = try? c.decodeIfPresent(Coleta.self, forKey: .coleta)
    }
}

struct EstadoLista: Decodable, Hashable {
    var atualizando = false
    var atualizadoEm: String?
    var mensagem: String?
    var avisos: [String] = []
    var total = 0
    var fila = 0

    enum CodingKeys: String, CodingKey { case atualizando, atualizadoEm, mensagem, avisos, total, fila }

    init() {}

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        atualizando = c.booleano(.atualizando)
        atualizadoEm = c.texto(.atualizadoEm)
        mensagem = c.texto(.mensagem)
        avisos = c.textos(.avisos)
        total = c.inteiro(.total) ?? 0
        fila = c.inteiro(.fila) ?? 0
    }
}

struct RespostaFila: Decodable {
    var itens: [Processo]
    var listas: [String: EstadoLista]
    var eu: Usuario?

    enum CodingKeys: String, CodingKey { case itens, listas, eu }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        itens = c.lista(.itens)
        listas = (try? c.decodeIfPresent([String: EstadoLista].self, forKey: .listas)) ?? [:]
        eu = try? c.decodeIfPresent(Usuario.self, forKey: .eu)
    }
}

struct ResultadoProcessar: Decodable {
    struct Recusa: Decodable, Hashable {
        var numero: String?
        var motivo: String?
        var por: String?

        enum CodingKeys: String, CodingKey { case numero, motivo, por }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            numero = c.texto(.numero)
            motivo = c.texto(.motivo)
            por = c.texto(.por)
        }
    }

    var enfileirados: [String]
    var bloqueados: [Recusa]
    var ignorados: [Recusa]

    enum CodingKeys: String, CodingKey { case enfileirados, bloqueados, ignorados }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        enfileirados = c.textos(.enfileirados)
        bloqueados = c.lista(.bloqueados)
        ignorados = c.lista(.ignorados)
    }

    /// Resumo para o aviso depois de pedir a geração.
    var resumo: String {
        var partes: [String] = []
        if !enfileirados.isEmpty {
            partes.append(enfileirados.count == 1 ? "1 processo na fila." : "\(enfileirados.count) processos na fila.")
        }
        for b in bloqueados {
            partes.append("\(b.numero ?? "Processo") está com \(b.por ?? "outro usuário").")
        }
        for i in ignorados {
            partes.append("\(i.numero ?? "Processo"): \(i.motivo ?? "ignorado").")
        }
        return partes.isEmpty ? "Nenhum processo foi enviado." : partes.joined(separator: " ")
    }
}

struct RespostaOK: Decodable {
    var ok: Bool

    enum CodingKeys: String, CodingKey { case ok }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        ok = c.booleano(.ok)
    }
}

// MARK: - Leitura tolerante

extension KeyedDecodingContainer {
    func texto(_ chave: Key) -> String? {
        if let s = try? decodeIfPresent(String.self, forKey: chave) { return s }
        if let i = try? decodeIfPresent(Int.self, forKey: chave) { return String(i) }
        if let d = try? decodeIfPresent(Double.self, forKey: chave) { return String(d) }
        if let a = try? decodeIfPresent([String].self, forKey: chave) { return a.joined(separator: "; ") }
        return nil
    }

    func textos(_ chave: Key) -> [String] {
        if let a = try? decodeIfPresent([String].self, forKey: chave) {
            return a.filter { !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
        }
        if let s = texto(chave), !s.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { return [s] }
        return []
    }

    func inteiro(_ chave: Key) -> Int? {
        if let i = try? decodeIfPresent(Int.self, forKey: chave) { return i }
        if let s = try? decodeIfPresent(String.self, forKey: chave) { return Int(s) }
        return nil
    }

    func booleano(_ chave: Key) -> Bool {
        if let b = try? decodeIfPresent(Bool.self, forKey: chave) { return b }
        if let i = try? decodeIfPresent(Int.self, forKey: chave) { return i != 0 }
        return false
    }

    func lista<T: Decodable>(_ chave: Key) -> [T] {
        guard var itens = try? nestedUnkeyedContainer(forKey: chave) else { return [] }
        var saida: [T] = []
        while !itens.isAtEnd {
            if let item = try? itens.decode(T.self) {
                saida.append(item)
            } else {
                _ = try? itens.decode(Ignorado.self)
            }
        }
        return saida
    }
}

/// Avança sobre um item da lista que não pôde ser lido.
private struct Ignorado: Decodable {
    init(from decoder: Decoder) throws {}
}
