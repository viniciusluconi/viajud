import Foundation

// Renúncia de prazo e conferência de resultado incerto pelo app, com as mesmas rotas da versão web
// (web/app.js: abrirRenuncia, abrirRenunciaEproc e as ações "registrar-recibo"/"liberar-reenvio").

/// Classe, juízo e parte para mostrar (app/capa.py, `exibicao`): textos crus; a formatação fica em `Formatacao`.
struct CapaProcesso: Decodable, Hashable {
    var classe: String?
    var juizo: String?
    var parte: String?

    enum CodingKeys: String, CodingKey { case classe, juizo, parte }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        classe = c.texto(.classe)
        juizo = c.texto(.juizo)
        parte = c.texto(.parte)
    }
}

/// eproc: se o processo pode ter os prazos renunciados agora e se o protocolo atual é uma renúncia.
struct RenunciaEprocResumo: Decodable, Hashable {
    var pode: Bool
    var motivo: String?
    var atual: Bool

    enum CodingKeys: String, CodingKey { case pode, motivo, atual }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        pode = c.booleano(.pode)
        motivo = c.texto(.motivo)
        atual = c.booleano(.atual)
    }
}

/// Projudi: a renúncia de cada intimação, na mesma ordem das intimações do processo (`renuncia_atos`).
struct AtoRenuncia: Decodable, Hashable {
    var chave: String
    var estado: String?
    var recibo: String?
    var mensagem: String?
    var pode: Bool
    var motivo: String?

    enum CodingKeys: String, CodingKey { case chave, estado, recibo, mensagem, pode, motivo }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        chave = c.texto(.chave) ?? ""
        estado = c.texto(.estado)
        recibo = c.texto(.recibo)
        mensagem = c.texto(.mensagem)
        pode = c.booleano(.pode)
        motivo = c.texto(.motivo)
    }
}

/// Confirmação da renúncia (Projudi: `/api/fila/projudi/renuncias/previa`; eproc: `/api/processos/{id}/eproc/renuncia/previa`).
struct PreviaRenuncia: Decodable {
    var id: Int
    var numero: String?
    var motivo: String?
    var versao: Int
    var assinatura: String
    /// Projudi: a intimação escolhida.
    var chave: String?
    var ato: Intimacao?
    var outrasSemCiencia: Int
    var restantes: Int
    /// eproc: todos os prazos do processo.
    var prazos: [PreviaEproc.Prazo]
    var abrir: Bool
    var temPeca: Bool
    var dependeDoCliente: Bool
    var conferirCliente: Bool
    var justificativa: String

    enum CodingKeys: String, CodingKey {
        case id, numero, motivo, versao, assinatura, chave, ato, outrasSemCiencia, restantes, prazos, abrir, temPeca,
             dependeDoCliente, conferirCliente, justificativa
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = c.inteiro(.id) ?? 0
        numero = c.texto(.numero)
        motivo = c.texto(.motivo)
        versao = c.inteiro(.versao) ?? 0
        assinatura = c.texto(.assinatura) ?? ""
        chave = c.texto(.chave)
        ato = try? c.decodeIfPresent(Intimacao.self, forKey: .ato)
        outrasSemCiencia = c.inteiro(.outrasSemCiencia) ?? 0
        restantes = c.inteiro(.restantes) ?? 0
        prazos = c.lista(.prazos)
        abrir = c.booleano(.abrir)
        temPeca = c.booleano(.temPeca)
        dependeDoCliente = c.booleano(.dependeDoCliente)
        conferirCliente = c.booleano(.conferirCliente)
        justificativa = c.texto(.justificativa) ?? ""
    }
}

/// Resposta das rotas que só confirmam (o servidor pode devolver qualquer objeto).
struct RespostaLivre: Decodable {
    init(from decoder: Decoder) throws {}
}

extension APIClient {
    func previaRenunciaProjudi(_ id: Int, chave: String) async throws -> PreviaRenuncia {
        try await enviar("POST", "/api/fila/projudi/renuncias/previa", corpo: ["id": id, "chave": chave])
    }

    func renunciarProjudi(_ p: PreviaRenuncia, confirmarPendencia: Bool) async throws {
        let _: RespostaLivre = try await enviar("POST", "/api/fila/projudi/renuncias", corpo: [
            "id": p.id, "chave": p.chave ?? "", "versao": p.versao, "assinatura": p.assinatura, "confirmar": true,
            "confirmar_pendencia_cliente": confirmarPendencia,
        ])
    }

    func previaRenunciaEproc(_ id: Int) async throws -> PreviaRenuncia {
        try await enviar("POST", "/api/processos/\(id)/eproc/renuncia/previa", corpo: [:])
    }

    func renunciarEproc(_ p: PreviaRenuncia, confirmarPendencia: Bool) async throws {
        let _: RespostaLivre = try await enviar("POST", "/api/processos/\(p.id)/eproc/renunciar", corpo: [
            "versao": p.versao, "assinatura": p.assinatura, "confirmar": true,
            "confirmar_pendencia_cliente": confirmarPendencia,
        ])
    }

    /// Resultado incerto: registra o número do protocolo (Projudi) ou do evento (eproc), ou libera um novo envio
    /// depois de conferir no tribunal que nada entrou. `renunciaProjudi`: a renúncia do Projudi tem rota própria.
    func conferirRegistro(processo: Int, registro: Int, renunciaProjudi: Bool, confirmacao: String?) async throws {
        let rota = renunciaProjudi ? "renuncias" : "protocolos"
        let corpo: [String: Any] = confirmacao.map { ["confirmacao": $0] } ?? ["sem_movimento": true]
        let _: RespostaLivre = try await enviar("POST", "/api/processos/\(processo)/\(rota)/\(registro)/conferir", corpo: corpo)
    }
}
