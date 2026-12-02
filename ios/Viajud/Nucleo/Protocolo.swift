import Foundation

// Protocolo pelo app: as mesmas respostas que a versão web usa (web/app.js, abrirProtocoloLote, e web/eproc.js).
// O servidor assina e envia; o app só confere os dados e confirma o pedido.

// MARK: - Projudi (app/protocolo.py)

struct CertificadoEquipe: Decodable, Hashable {
    var titular: String
    var validade: String?
    var digital: String

    enum CodingKeys: String, CodingKey { case titular, validade, digital }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        titular = c.texto(.titular) ?? ""
        validade = c.texto(.validade)
        digital = c.texto(.digital) ?? ""
    }
}

struct ArquivoProtocolo: Decodable, Hashable, Identifiable {
    var nome: String
    var caminho: String
    var sha256: String?
    var tipo: String?

    var id: String { caminho }

    enum CodingKeys: String, CodingKey { case nome, caminho, sha256, tipo }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        caminho = c.texto(.caminho) ?? ""
        nome = c.texto(.nome) ?? (caminho.split(separator: "/").last.map(String.init) ?? "")
        sha256 = c.texto(.sha256)
        tipo = c.texto(.tipo)
    }
}

/// `POST /api/fila/projudi/protocolos/previa`: um item por processo, com o motivo quando ele não pode ser protocolado.
struct PreviaProjudi: Decodable {
    struct Item: Decodable, Hashable, Identifiable {
        var id: Int
        var numero: String?
        var motivo: String?
        var versao: Int
        var assinatura: String
        var intimacoes: Int
        var tipo: String?
        var arquivos: [ArquivoProtocolo]

        enum CodingKeys: String, CodingKey { case id, numero, motivo, versao, assinatura, intimacoes, tipo, arquivos }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            id = try c.decode(Int.self, forKey: .id)
            numero = c.texto(.numero)
            motivo = c.texto(.motivo)
            versao = c.inteiro(.versao) ?? 0
            assinatura = c.texto(.assinatura) ?? ""
            intimacoes = c.inteiro(.intimacoes) ?? 0
            tipo = c.texto(.tipo)
            arquivos = c.lista(.arquivos)
        }
    }

    var itens: [Item]
    var certificado: CertificadoEquipe?

    enum CodingKeys: String, CodingKey { case itens, certificado }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        itens = c.lista(.itens)
        certificado = try? c.decodeIfPresent(CertificadoEquipe.self, forKey: .certificado)
    }
}

/// Movimento oferecido pelo Projudi (código → nome).
struct Movimento: Hashable, Identifiable {
    var codigo: String
    var nome: String

    var id: String { codigo }
}

/// `POST /api/fila/projudi/protocolos/catalogo`: movimentos do catálogo do Projudi (ou os tipos fixos, sem ciência).
struct CatalogoProjudi: Decodable {
    var movimentos: [Movimento]
    var sugestao: String
    var token: String
    var semCiencia: Bool
    var assinatura: String
    var versao: Int

    enum CodingKeys: String, CodingKey { case tipos, sugestao, token, semCiencia, assinatura, versao }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let tipos = (try? c.decodeIfPresent([String: String].self, forKey: .tipos)) ?? [:]
        movimentos = tipos.map { Movimento(codigo: $0.key, nome: $0.value) }
            .sorted { $0.nome.localizedStandardCompare($1.nome) == .orderedAscending }
        sugestao = c.texto(.sugestao) ?? ""
        token = c.texto(.token) ?? ""
        semCiencia = c.booleano(.semCiencia)
        assinatura = c.texto(.assinatura) ?? ""
        versao = c.inteiro(.versao) ?? 0
    }
}

/// `POST /api/fila/projudi/protocolos`.
struct ResultadoProtocoloProjudi: Decodable {
    struct Recusa: Decodable, Hashable {
        var id: Int
        var motivo: String

        enum CodingKeys: String, CodingKey { case id, motivo }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            id = c.inteiro(.id) ?? 0
            motivo = c.texto(.motivo) ?? "Recusado pelo servidor."
        }
    }

    var enfileirados: [Int]
    var recusados: [Recusa]

    enum CodingKeys: String, CodingKey { case enfileirados, recusados }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        enfileirados = (try? c.decodeIfPresent([Int].self, forKey: .enfileirados)) ?? []
        recusados = c.lista(.recusados)
    }
}

// MARK: - eproc (app/eproc.py)

/// `POST /api/fila/eproc/protocolos/previa`.
struct PreviaEproc: Decodable {
    struct Prazo: Decodable, Hashable {
        var seq: Int?
        var ato: String?
        var data: String?
        var fim: String?
        var pendente: Bool

        enum CodingKeys: String, CodingKey { case seq, ato, data, fim, pendente }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            seq = c.inteiro(.seq)
            ato = c.texto(.ato)
            data = c.texto(.data)
            fim = c.texto(.fim)
            pendente = c.booleano(.pendente)
        }

        var detalhe: String {
            [ato, data.map { "envio \($0)" }, fim.map { "término \($0)" }, pendente ? "prazo a abrir" : nil]
                .compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · ")
        }
    }

    struct Item: Decodable, Hashable, Identifiable {
        var id: Int
        var numero: String?
        var motivo: String?
        var versao: Int
        var assinatura: String
        var evento: String
        var gerados: [ArquivoProtocolo]
        var prazos: [Prazo]
        var providencia: String
        var abrir: Bool
        var previstos: [String]

        enum CodingKeys: String, CodingKey {
            case id, numero, motivo, versao, assinatura, evento, gerados, prazos, providencia, abrir, previstos
        }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            id = try c.decode(Int.self, forKey: .id)
            numero = c.texto(.numero)
            motivo = c.texto(.motivo)
            versao = c.inteiro(.versao) ?? 0
            assinatura = c.texto(.assinatura) ?? ""
            evento = c.texto(.evento) ?? ""
            gerados = c.lista(.gerados)
            prazos = c.lista(.prazos)
            providencia = c.texto(.providencia) ?? ""
            abrir = c.booleano(.abrir)
            previstos = c.textos(.previstos)
        }
    }

    var itens: [Item]
    var eventos: [String]
    var tipos: [String]
    var sigilos: [String]

    enum CodingKeys: String, CodingKey { case itens, eventos, tipos, sigilos }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        itens = c.lista(.itens)
        eventos = c.textos(.eventos)
        tipos = c.textos(.tipos)
        sigilos = c.textos(.sigilos)
    }
}

/// `POST /api/processos/{id}/eproc/opcoes`: o que o eproc oferece para o evento escolhido neste processo.
struct OpcoesEproc: Decodable {
    /// PDF que já está na seleção do eproc (de um envio anterior que não terminou).
    struct Pendente: Decodable, Hashable, Identifiable {
        var id: String
        var nome: String
        var sha256: String
        var versao: Int?

        enum CodingKeys: String, CodingKey { case id, nome, sha256, versao }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            id = c.texto(.id) ?? ""
            nome = c.texto(.nome) ?? ""
            sha256 = c.texto(.sha256) ?? ""
            versao = c.inteiro(.versao)
        }
    }

    var eventos: [String]
    var prazos: [Int]
    var tipos: [String]
    var sigilos: [String]
    var pendentes: [Pendente]
    var obrigatorio: Bool

    enum CodingKeys: String, CodingKey { case eventos, prazos, tipos, sigilos, pendentes, obrigatorio }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        eventos = c.textos(.eventos)
        prazos = (try? c.decodeIfPresent([Int].self, forKey: .prazos)) ?? []
        tipos = c.textos(.tipos)
        sigilos = c.textos(.sigilos)
        pendentes = c.lista(.pendentes)
        obrigatorio = c.booleano(.obrigatorio)
    }
}

/// Documento do envio ao eproc (PDF gerado ou anexo escolhido no aparelho), como em `app/eproc.py` (Documento).
struct DocumentoEproc: Identifiable, Hashable {
    let id = UUID()
    var nome: String
    var tipo: String
    var sigilo: String
    var observacao = ""
    /// PDF gerado pelo Viajud (o servidor confere o conteúdo pelo hash).
    var sha256: String?
    var caminho: String?
    /// Anexo escolhido no aparelho.
    var conteudo: Data?

    var ehAnexo: Bool { conteudo != nil }
    /// OUTROS (ou "OUTROS (…)", como o eproc de cada tribunal chamar) exige a descrição. Anexo do aparelho é sempre OUTROS.
    var exigeDescricao: Bool { ehAnexo || RegrasEproc.ehOutros(tipo) }

    var json: [String: Any] {
        var d: [String: Any] = ["nome": nome, "tipo": tipo.trimmingCharacters(in: .whitespaces), "sigilo": sigilo,
                                "observacao": exigeDescricao ? observacao.trimmingCharacters(in: .whitespacesAndNewlines) : ""]
        if let sha256, !ehAnexo { d["sha256"] = sha256 }
        return d
    }
}

enum ConferenciaAnexos: String, CaseIterable, Identifiable {
    case incluidos, naPeca = "na_peca", nosAutos = "nos_autos"

    var id: String { rawValue }

    var titulo: String {
        switch self {
        case .incluidos: "Estão nos PDFs anexos selecionados"
        case .naPeca: "Estão no próprio PDF da petição"
        case .nosAutos: "Já constam dos autos e foram conferidos"
        }
    }
}

/// `POST /api/processos/{id}/protocolo/anexos`: o PDF do aparelho guardado no servidor para o protocolo do Projudi.
struct AnexoEnviado: Decodable, Hashable {
    var token: String
    var nome: String
    var bytes: Int

    enum CodingKeys: String, CodingKey { case token, nome, bytes }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        token = c.texto(.token) ?? ""
        nome = c.texto(.nome) ?? ""
        bytes = c.inteiro(.bytes) ?? 0
    }
}

/// Anexo do aparelho no protocolo do Projudi: sobe ao ser escolhido (token) e vai com o tipo «Outros» e a descrição.
struct AnexoProjudi: Identifiable, Hashable {
    let id = UUID()
    var nome: String
    var token: String?
    var descricao = ""
    var falha: String?

    var pronto: Bool { token != nil && descricao.trimmingCharacters(in: .whitespacesAndNewlines).count >= 3 }
}

enum RegrasEproc {
    /// O tipo OUTROS do eproc (a lista de cada tribunal pode trazer "OUTROS" ou um nome que começa assim).
    static func ehOutros(_ tipo: String) -> Bool {
        tipo.trimmingCharacters(in: .whitespaces).uppercased().hasPrefix("OUTROS")
    }

    static func tipoOutros(_ tipos: [String]) -> String? {
        tipos.first(where: ehOutros)
    }

    /// Prazos que podem ser encerrados com o evento escolhido (mesma regra de web/eproc.js): o eproc lista o prazo uma
    /// única vez, ou o prazo ainda vai ser aberto pelo protocolo (só aparece no eproc depois da abertura).
    static func elegiveis(_ prazos: [PreviaEproc.Prazo], oferecidos: [Int]) -> [PreviaEproc.Prazo] {
        prazos.filter { p in
            guard let seq = p.seq else { return false }
            return oferecidos.filter { $0 == seq }.count == 1 || (p.pendente && !oferecidos.contains(seq))
        }
    }

    /// Nome aceito pelo servidor para um anexo: termina em .pdf, sem barras, aspas nem caracteres de controle.
    static func nomeValido(_ nome: String) -> Bool {
        guard nome == nome.trimmingCharacters(in: .whitespaces), nome.lowercased().hasSuffix(".pdf"), nome.count > 4,
              nome.utf8.count <= 240 else { return false }
        return !nome.unicodeScalars.contains { $0 == "/" || $0 == "\\" || $0 == "\"" || $0.value < 0x20 || $0.value == 0x7f }
    }
}
