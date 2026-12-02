import Foundation

/// Situações do processo, com os mesmos nomes e regras da versão web (web/app.js: STATUS e estadoDoProcesso).
enum Tom {
    case neutro, andamento, sucesso, atencao, erro, novo
}

enum Situacao {
    static let andamento: Set<String> = ["na_fila", "coletando", "analisando", "calculando", "corrigindo", "gerando",
                                         "protocolando"]

    static let rotulos: [String: (String, Tom)] = [
        "nova": ("Nova", .novo), "na_fila": ("Na fila", .andamento), "coletando": ("Baixando os autos", .andamento),
        "analisando": ("Em análise", .andamento), "calculando": ("Calculando", .andamento),
        "corrigindo": ("Revisando a peça", .andamento), "gerando": ("Gerando a peça", .andamento),
        "concluido": ("Peça pronta", .sucesso), "sem_peca": ("Sem peça", .atencao),
        "coletado": ("Autos baixados", .sucesso), "erro": ("Erro", .erro), "cancelado": ("Cancelado", .neutro),
        "protocolando": ("Protocolando", .andamento), "cumprido": ("Intimação cumprida", .sucesso),
        "protocolado": ("Petição protocolada", .sucesso), "incerto": ("Conferir protocolo", .atencao),
        "falhou": ("Falha no protocolo", .erro), "renunciado": ("Prazo renunciado", .sucesso),
        "renunciando": ("Renúncia em andamento", .andamento), "renuncia_incerta": ("Conferir renúncia", .atencao),
        "renuncia_falhou": ("Falha na renúncia", .erro), "renuncia_parcial": ("Renúncia parcial", .atencao),
    ]

    /// Ordem da lista: primeiro o que pede conferência ou deu erro, depois o que falta fazer e por fim o resolvido.
    static let ordem = ["incerto", "renuncia_incerta", "renuncia_parcial", "erro", "falhou", "renuncia_falhou", "nova",
                        "concluido", "coletado", "sem_peca", "cancelado", "na_fila", "coletando", "analisando",
                        "calculando", "corrigindo", "gerando", "protocolando", "renunciando", "cumprido", "protocolado",
                        "renunciado"]

    static func rotulo(_ estado: String) -> String { rotulos[estado]?.0 ?? estado }
    static func tom(_ estado: String) -> Tom { rotulos[estado]?.1 ?? .neutro }

    static func estado(_ p: Processo) -> String {
        if p.protocolo != nil { return Sistemas.ehEproc(p.sistema) ? "protocolado" : "cumprido" }
        if p.estadoProtocolo == "incerto" { return "incerto" }
        let renuncia: [String: String] = ["cumprido": "renunciado", "preparando": "renunciando",
                                          "enviando": "renunciando", "incerto": "renuncia_incerta",
                                          "falhou": "renuncia_falhou", "parcial": "renuncia_parcial"]
        let emRenuncia = p.status == "protocolando" && ["preparando", "enviando"].contains(p.estadoRenuncia ?? "")
        if let r = renuncia[p.estadoRenuncia ?? ""],
           ["concluido", "sem_peca"].contains(p.status) || emRenuncia || p.estadoRenuncia == "cumprido" {
            return r
        }
        if p.estadoProtocolo == "falhou" && p.status == "concluido" { return "falhou" }
        if p.status == "concluido" && p.novaIntimacao && !p.analiseAtual { return "nova" }
        return p.status
    }

    static func emAndamento(_ p: Processo) -> Bool {
        let e = estado(p)
        return andamento.contains(e) || e == "renunciando"
    }

    static func posicao(_ p: Processo) -> Int {
        ordem.firstIndex(of: estado(p)) ?? ordem.count
    }
}

enum Filtro: String, CaseIterable, Identifiable {
    case todas, novas, andamento, prontas, semPeca, conferir, erro, minhas

    var id: String { rawValue }

    var titulo: String {
        switch self {
        case .todas: "Todas"
        case .novas: "Novas"
        case .andamento: "Em andamento"
        case .prontas: "Peça pronta"
        case .semPeca: "Sem peça"
        case .conferir: "A conferir"
        case .erro: "Com erro"
        case .minhas: "Comigo"
        }
    }

    func aceita(_ p: Processo, eu: Int?) -> Bool {
        let e = Situacao.estado(p)
        switch self {
        case .todas: return true
        case .novas: return p.status == "nova" || p.novaIntimacao
        case .andamento: return Situacao.emAndamento(p)
        case .prontas: return e == "concluido"
        case .semPeca: return ["sem_peca", "coletado"].contains(e)
        case .conferir:
            return p.prazoCorrendo || p.temProtocoloIncerto || p.temRenunciaIncerta
                || ["incerto", "renuncia_incerta", "renuncia_parcial"].contains(e)
        case .erro: return ["erro", "cancelado", "falhou", "renuncia_falhou"].contains(e)
        case .minhas: return eu != nil && p.bloqueadoPor == eu
        }
    }
}

enum Sistemas {
    /// Mesmo cadastro de app/config.py (TRIBUNAIS_EPROC). "eproc" é o eproc do TJPR.
    static let nomes: [(id: String, nome: String)] = [
        ("projudi", "Projudi · TJPR"), ("eproc", "eproc · TJPR"), ("eproc_tjsc", "eproc · TJSC"),
        ("eproc_tjrs", "eproc · TJRS"), ("eproc_jfpr", "eproc · JFPR"), ("eproc_jfsc", "eproc · JFSC"),
        ("eproc_jfrs", "eproc · JFRS"), ("eproc_tjpr_2g", "eproc 2º grau · TJPR"),
        ("eproc_tjsc_2g", "eproc 2º grau · TJSC"), ("eproc_tjrs_2g", "eproc 2º grau · TJRS"),
        ("eproc_trf4_2g", "eproc 2º grau · TRF4"),
    ]

    static func nome(_ id: String) -> String {
        nomes.first(where: { $0.id == id })?.nome ?? id
    }

    static func curto(_ id: String) -> String {
        id == "projudi" ? "Projudi" : nome(id).replacingOccurrences(of: " · ", with: " ")
    }

    static func ehEproc(_ id: String) -> Bool { id.hasPrefix("eproc") }
}

enum Busca {
    /// Pesquisa sem diferenciar acentos e maiúsculas, em número, partes, cliente, providência e intimações.
    static func aceita(_ p: Processo, termo: String) -> Bool {
        let t = normalizar(termo)
        if t.isEmpty { return true }
        var campos = [p.numero, p.partes ?? "", p.resumo?.providencia ?? "", p.bloqueadoNome ?? "", p.classeExibida, p.juizoExibido]
        for i in p.intimacoes {
            campos += [i.evento ?? "", i.partes ?? "", i.destino ?? "", i.classe ?? "", i.assunto ?? ""]
        }
        let alvo = normalizar(campos.joined(separator: " "))
        let digitos = t.filter(\.isNumber)
        if digitos.count >= 4, normalizar(p.numero).filter(\.isNumber).contains(digitos) { return true }
        return t.split(separator: " ").allSatisfy { alvo.contains($0) }
    }

    static func normalizar(_ s: String) -> String {
        s.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: Locale(identifier: "pt_BR"))
            .trimmingCharacters(in: .whitespacesAndNewlines)
    }
}

enum Datas {
    private static func iso() -> ISO8601DateFormatter {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime]
        return f
    }

    /// Instantes gravados em UTC sem fuso ("2026-12-01 17:21:31"), como o último acesso do perfil.
    private static func utc(_ valor: String) -> Date? {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = TimeZone(identifier: "UTC")
        f.dateFormat = "yyyy-MM-dd HH:mm:ss"
        return f.date(from: valor)
    }

    /// Instante ISO do servidor ("2026-12-01T13:52:57-03:00") em data e hora de Brasília.
    static func instante(_ valor: String?) -> String? {
        guard let valor, !valor.isEmpty else { return nil }
        guard let d = iso().date(from: valor) ?? utc(valor) else { return valor }
        let f = DateFormatter()
        f.locale = Locale(identifier: "pt_BR")
        f.timeZone = TimeZone(secondsFromGMT: -3 * 3600)
        f.dateFormat = Calendar.current.isDate(d, inSameDayAs: Date()) ? "'hoje às' HH:mm" : "dd/MM/yyyy 'às' HH:mm"
        return f.string(from: d)
    }

    /// Datas só com o dia, que o servidor manda em ISO ("2026-11-20") ou já no formato brasileiro.
    static func dia(_ valor: String?) -> String? {
        guard let valor, !valor.isEmpty else { return nil }
        let partes = valor.prefix(10).split(separator: "-")
        if partes.count == 3, partes[0].count == 4 { return "\(partes[2])/\(partes[1])/\(partes[0])" }
        return valor
    }
}
