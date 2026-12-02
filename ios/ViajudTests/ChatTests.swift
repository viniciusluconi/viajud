import XCTest
@testable import Viajud

/// Chat de IA: leitura das respostas do servidor (app/chat.py), do fluxo SSE e do texto digitado.
final class ChatTests: XCTestCase {
    private func decodificar<T: Decodable>(_ tipo: T.Type, _ json: String) throws -> T {
        try APIClient.decodificador.decode(T.self, from: Data(json.utf8))
    }

    func testConversaComPartesDeTodosOsTipos() throws {
        let json = #"""
        {"id": 7, "titulo": "Prazos", "processo_id": null, "criado_em": "2026-12-01T21:20:51-03:00",
         "mensagens": [
           {"id": 1, "papel": "usuario", "partes": [
             {"tipo": "texto", "texto": "Fale do @0001234-56.2024.8.16.0021 "},
             {"tipo": "mencao", "alvo": "processo", "id": 1, "rotulo": "0001234-56.2024.8.16.0021"},
             {"tipo": "mencao", "alvo": "sistema", "id": "projudi", "rotulo": "Projudi"},
             {"tipo": "anexo", "id": 3, "nome": "nota.txt", "anexo_tipo": "texto"}]},
           {"id": 2, "papel": "assistente", "partes": [
             {"tipo": "atividade", "texto": "Consultou o processo"},
             {"tipo": "atividade", "texto": "Leu os documentos"},
             {"tipo": "texto", "texto": "Resposta"},
             {"tipo": "desconhecido", "x": 1},
             {"tipo": "peca", "id": "ab12", "estado": "gerando", "resumo": "Petição", "versao_esperada": 2,
              "modo": "nova_versao", "processo_id": 1, "numero": "0001234-56.2024.8.16.0021"}]}],
         "pendentes": [{"id": 9, "nome": "foto.jpg", "tipo": "imagem", "tamanho": 100, "ocr": 0, "mensagem_id": null}],
         "em_andamento": true, "eventos": 4}
        """#
        let c = try decodificar(ConversaDetalhe.self, json)
        XCTAssertEqual(c.id, 7)
        XCTAssertNil(c.processoId)
        XCTAssertTrue(c.emAndamento)
        XCTAssertEqual(c.eventos, 4)
        XCTAssertEqual(c.pendentes.first?.nome, "foto.jpg")
        XCTAssertNil(c.pendentes.first?.mensagemId)
        XCTAssertFalse(c.pendentes.first?.ocr ?? true)

        let usuario = c.mensagens[0]
        XCTAssertTrue(usuario.ehUsuario)
        XCTAssertEqual(usuario.texto, "Fale do @0001234-56.2024.8.16.0021 ")
        XCTAssertEqual(usuario.partes[1].id, "1", "id numérico da menção vira texto")
        XCTAssertEqual(usuario.partes[2].id, "projudi")
        XCTAssertEqual(usuario.partes[3].anexoTipo, "texto")

        let blocos = BlocoChat.agrupar(c.mensagens[1].partes)
        XCTAssertEqual(blocos.count, 3, "atividades agrupadas, texto, peça; o tipo desconhecido é ignorado")
        XCTAssertEqual(blocos[0].tipo, .atividades(["Consultou o processo", "Leu os documentos"]))
        XCTAssertEqual(blocos[1].tipo, .texto("Resposta"))
        guard case let .peca(p) = blocos[2].tipo else { return XCTFail("esperava a peça") }
        XCTAssertEqual(p.versaoEsperada, 2)
        XCTAssertEqual(p.processoId, 1)
        XCTAssertEqual(p.modo, "nova_versao")
    }

    func testTextosConsecutivosViramUmBloco() {
        let partes = [ParteChat(tipo: "texto", texto: "Olá, "), ParteChat(tipo: "texto", texto: "mundo"),
                      ParteChat(tipo: "atividade", texto: "a"), ParteChat(tipo: "texto", texto: "fim")]
        let blocos = BlocoChat.agrupar(partes)
        XCTAssertEqual(blocos.map(\.tipo), [.texto("Olá, mundo"), .atividades(["a"]), .texto("fim")])
    }

    func testPecaDepoisDoRelatorio() {
        var peca = ParteChat(tipo: "peca")
        peca.resumo = "Contestação"
        let partes = [ParteChat(tipo: "atividade", texto: "Leu a análise"), peca, ParteChat(tipo: "texto", texto: "Relatório"),
                      ParteChat(tipo: "aviso", texto: "Resposta interrompida.")]
        let blocos = BlocoChat.agrupar(partes)
        XCTAssertEqual(blocos.count, 4)
        XCTAssertEqual(blocos[0].tipo, .atividades(["Leu a análise"]))
        XCTAssertEqual(blocos[1].tipo, .texto("Relatório"), "o relatório vem antes da peça, mesmo escrito depois dela")
        XCTAssertEqual(blocos[2].tipo, .peca(peca))
        XCTAssertEqual(blocos[3].tipo, .aviso("Resposta interrompida."))
    }

    func testTextosSeparadosPelaPecaFicamEmParagrafos() {
        let partes = [ParteChat(tipo: "texto", texto: "Vou gerar a contestação."), ParteChat(tipo: "peca"),
                      ParteChat(tipo: "texto", texto: "Relatório.")]
        XCTAssertEqual(BlocoChat.agrupar(partes).map(\.tipo),
                       [.texto("Vou gerar a contestação.\n\nRelatório."), .peca(ParteChat(tipo: "peca"))])
    }

    func testRegraPropostaVemDepoisDoTexto() throws {
        let partes = try decodificar([ParteChat].self, #"""
        [{"tipo": "regra", "id": "r1", "texto": "Pedir sempre a gratuidade.", "estado": "proposta", "escopo": "Geral"},
         {"tipo": "texto", "texto": "Certo."}]
        """#)
        let blocos = BlocoChat.agrupar(partes)
        XCTAssertEqual(blocos.count, 2)
        XCTAssertEqual(blocos[0].tipo, .texto("Certo."))
        guard case let .regra(r) = blocos[1].tipo else { return XCTFail("esperava a regra") }
        XCTAssertEqual(r.escopo, "Geral")
        XCTAssertEqual(r.estado, "proposta")
    }

    func testSugestoesSaemDoTextoEViramItens() throws {
        let partes = try decodificar([ParteChat].self, #"""
        [{"tipo": "texto", "texto": "Feito."}, {"tipo": "sugestoes", "itens": ["Gerar a peça", "Baixar os autos"]}]
        """#)
        XCTAssertEqual(partes[1].itens, ["Gerar a peça", "Baixar os autos"])
        XCTAssertEqual(BlocoChat.agrupar(partes).map(\.tipo), [.texto("Feito.")], "as sugestões não viram bloco de texto")
        XCTAssertEqual(TextoChat.semSugestoes("Resposta.\n\n<sugestoes>\n- A\n</sugestoes>"), "Resposta.")
        XCTAssertEqual(TextoChat.semSugestoes("Resposta chegando <sug"), "Resposta chegando", "pedaço da marca no fluxo")
        XCTAssertEqual(TextoChat.semSugestoes("Use x < 3"), "Use x < 3")
    }

    func testTabelaViraLista() {
        let linhas = ["Prazos:", "", "| Processo | Prazo |", "|---|:---:|", "| [0001](#processo/1) | 04/12 |", "| 0002 | 05/12 |",
                      "Fim"]
        XCTAssertEqual(TextoChat.tabelasEmLista(linhas),
                       ["Prazos:", "", "- [0001](#processo/1) · 04/12", "- 0002 · 05/12", "Fim"])
        XCTAssertEqual(TextoChat.tabelasEmLista(["| só uma linha |"]), ["- só uma linha"])
        let texto = String(TextoChat.markdown("| A | B |\n|---|---|\n| **x** | y |").characters)
        XCTAssertEqual(texto, "•  x · y")
    }

    func testMencoesComIdNumeroOuTexto() throws {
        let r = try decodificar(RespostaMencoes.self, #"""
        {"itens": [{"tipo": "processo", "id": 1, "rotulo": "0001234-56.2024.8.16.0021", "detalhe": "A × B · Projudi", "sistema": "projudi"},
                   {"tipo": "sistema", "id": "projudi", "rotulo": "Projudi", "detalhe": "TJPR"}]}
        """#)
        XCTAssertEqual(r.itens.map(\.id), [.numero(1), .texto("projudi")])
        let mencao = MencaoChat(tipo: "processo", id: r.itens[0].id, rotulo: r.itens[0].rotulo)
        XCTAssertEqual(mencao.json["id"] as? Int, 1)
        XCTAssertEqual(MencaoChat(tipo: "sistema", id: .texto("projudi"), rotulo: "Projudi").json["id"] as? String, "projudi")
    }

    func testResumoDoDia() throws {
        let r = try decodificar(ResumoDia.self, #"""
        {"data": "01/12/2026", "novas": {"total": 2, "itens": [{"id": 2, "numero": "0007654-32.2025.8.16.0001",
         "sistema": "projudi", "detalhe": "Projudi (TJPR)", "prazo": "05/12/2026"}]},
         "prazos": {"total": 0, "itens": []}}
        """#)
        XCTAssertEqual(r.data, "01/12/2026")
        XCTAssertEqual(r.novas.total, 2)
        XCTAssertEqual(r.novas.itens.first?.prazo, "05/12/2026")
        XCTAssertEqual(r.prontas.total, 0, "grupo ausente vira vazio")
        XCTAssertFalse(r.vazio)
    }

    func testLeitorSSE() {
        var divisor = DivisorLinhas()
        var leitor = LeitorSSE()
        let fluxo = ": ping\n\nid: 1\r\ndata: {\"tipo\": \"texto\", \"texto\": \"Olá\"}\n\nid: 2\ndata: {\"tipo\": \"fim\", \"mensagem\": null}\n\n"
        var eventos: [LeitorSSE.Evento] = []
        for b in Array(fluxo.utf8) {
            if let linha = divisor.byte(b), let e = leitor.linha(linha) { eventos.append(e) }
        }
        XCTAssertEqual(eventos, [LeitorSSE.Evento(id: "1", dados: #"{"tipo": "texto", "texto": "Olá"}"#),
                                 LeitorSSE.Evento(id: "2", dados: #"{"tipo": "fim", "mensagem": null}"#)])
        let fim = try? APIClient.decodificador.decode(EventoChat.self, from: Data(eventos[1].dados.utf8))
        XCTAssertEqual(fim?.tipo, "fim")
        XCTAssertNil(fim?.mensagem)
    }

    func testTermoDaMencao() {
        XCTAssertEqual(TextoChat.termoMencao("Fale do @0001"), "0001")
        XCTAssertEqual(TextoChat.termoMencao("@"), "")
        XCTAssertNil(TextoChat.termoMencao("email@exemplo"), "arroba no meio de uma palavra não é menção")
        XCTAssertNil(TextoChat.termoMencao("Fale do @Projudi "), "a menção já foi fechada")
        XCTAssertNil(TextoChat.termoMencao("sem menção"))
    }

    func testMarkdownSimples() {
        let texto = String(TextoChat.markdown("## Prazo\n- **5 dias** úteis\nFim").characters)
        XCTAssertEqual(texto, "Prazo\n•  5 dias úteis\nFim")
    }
}

/// Rotas do chat no APIClient, com o servidor simulado de APIClientTests.swift.
final class ChatAPITests: XCTestCase {
    private var api: APIClient!

    override func setUp() {
        super.setUp()
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [ServidorSimulado.self]
        ServidorSimulado.pedidos = []
        ServidorSimulado.responder = nil
        api = APIClient(base: URL(string: "https://viajud.exemplo.com.br")!, sessao: URLSession(configuration: config))
    }

    func testEnviarMensagemLevaAnexosEMencoes() async throws {
        ServidorSimulado.responder = { _ in
            (202, Data(#"{"mensagem": {"id": 5, "papel": "usuario", "partes": [{"tipo": "texto", "texto": "Oi"}]}, "titulo": "Oi"}"#.utf8))
        }
        let r = try await api.enviarMensagemChat(conversa: 3, texto: "Oi @Projudi", anexos: [9],
                                                 mencoes: [MencaoChat(tipo: "sistema", id: .texto("projudi"), rotulo: "Projudi")])
        XCTAssertEqual(r.mensagem?.id, 5)
        XCTAssertEqual(r.titulo, "Oi")
        let p = try XCTUnwrap(ServidorSimulado.pedidos.last)
        XCTAssertEqual(p.url?.path, "/api/chat/conversas/3/mensagens")
        XCTAssertEqual(p.value(forHTTPHeaderField: "X-Viajud"), "1")
        let corpo = try XCTUnwrap(try JSONSerialization.jsonObject(with: p.httpBody ?? Data()) as? [String: Any])
        XCTAssertEqual(corpo["anexos"] as? [Int], [9])
        let mencoes = try XCTUnwrap(corpo["mencoes"] as? [[String: Any]])
        XCTAssertEqual(mencoes.first?["tipo"] as? String, "sistema")
        XCTAssertEqual(mencoes.first?["id"] as? String, "projudi")
    }

    func testNovaConversaGeralSemProcesso() async throws {
        ServidorSimulado.responder = { _ in (200, Data(#"{"id": 1, "titulo": "Nova conversa", "mensagens": [], "pendentes": []}"#.utf8)) }
        let c = try await api.criarConversa()
        XCTAssertEqual(c.id, 1)
        let p = try XCTUnwrap(ServidorSimulado.pedidos.last)
        let corpo = try XCTUnwrap(try JSONSerialization.jsonObject(with: p.httpBody ?? Data()) as? [String: Any])
        XCTAssertTrue(corpo["processo_id"] is NSNull)
    }

    func testAnexoVaiEmMultipart() async throws {
        ServidorSimulado.responder = { _ in
            (200, Data(#"{"id": 4, "nome": "Documento escaneado.pdf", "tipo": "pdf", "tamanho": 3, "mensagem_id": null}"#.utf8))
        }
        let a = try await api.anexarChat(conversa: 2, nome: "Documento escaneado.pdf", dados: Data("%PD".utf8), tipo: "application/pdf")
        XCTAssertEqual(a.id, 4)
        XCTAssertEqual(a.tipo, "pdf")
        let p = try XCTUnwrap(ServidorSimulado.pedidos.last)
        XCTAssertEqual(p.url?.path, "/api/chat/conversas/2/anexos")
        XCTAssertTrue(p.value(forHTTPHeaderField: "Content-Type")?.hasPrefix("multipart/form-data; boundary=") ?? false)
        let corpo = String(decoding: p.httpBody ?? Data(), as: UTF8.self)
        XCTAssertTrue(corpo.contains(#"name="arquivo"; filename="Documento escaneado.pdf""#))
        XCTAssertTrue(corpo.contains("%PD"))
    }

    func testAnexoRecusadoMostraODetalhe() async {
        ServidorSimulado.responder = { _ in (413, Data(#"{"detail": "O arquivo passa de 25 MB."}"#.utf8)) }
        do {
            _ = try await api.anexarChat(conversa: 2, nome: "grande.pdf", dados: Data(), tipo: "application/pdf")
            XCTFail("deveria falhar")
        } catch let erro as ErroAPI {
            XCTAssertEqual(erro.status, 413)
            XCTAssertEqual(erro.mensagem, "O arquivo passa de 25 MB.")
        } catch {
            XCTFail("erro inesperado: \(error)")
        }
    }

    func testFluxoDeEventosTerminaNoFim() async throws {
        ServidorSimulado.responder = { _ in
            (200, Data("id: 1\ndata: {\"tipo\": \"texto\", \"texto\": \"Res\"}\n\n: ping\n\nid: 2\ndata: {\"tipo\": \"atividade\", \"parte\": {\"tipo\": \"atividade\", \"texto\": \"Consultou\"}}\n\nid: 3\ndata: {\"tipo\": \"fim\", \"mensagem\": {\"id\": 8, \"papel\": \"assistente\", \"partes\": []}}\n\nid: 4\ndata: {\"tipo\": \"texto\", \"texto\": \"depois do fim\"}\n\n".utf8))
        }
        var recebidos: [EventoRecebido] = []
        for try await e in api.eventosChat(conversa: 3, desde: 0) { recebidos.append(e) }
        XCTAssertEqual(recebidos.map(\.numero), [1, 2, 3])
        XCTAssertEqual(recebidos.map(\.evento.tipo), ["texto", "atividade", "fim"])
        XCTAssertEqual(recebidos[1].evento.parte?.texto, "Consultou")
        XCTAssertEqual(recebidos[2].evento.mensagem?.id, 8)
        let url = try XCTUnwrap(ServidorSimulado.pedidos.last?.url)
        XCTAssertEqual(url.path, "/api/chat/conversas/3/eventos")
        XCTAssertEqual(URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems?.first?.value, "0")
    }
}
