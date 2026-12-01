import XCTest
@testable import Viajud

final class ModelosTests: XCTestCase {
    private func fixture(_ nome: String) throws -> Data {
        #if SWIFT_PACKAGE
        let pacote = Bundle.module
        #else
        let pacote = Bundle(for: ModelosTests.self)
        #endif
        let url = try XCTUnwrap(pacote.url(forResource: nome, withExtension: "json"),
                                "fixture \(nome).json ausente")
        return try Data(contentsOf: url)
    }

    func testFilaDoServidorReal() throws {
        let fila = try APIClient.decodificador.decode(RespostaFila.self, from: fixture("fila"))
        XCTAssertEqual(fila.itens.count, 3)
        XCTAssertEqual(fila.eu?.login, "demo")
        XCTAssertEqual(fila.listas["projudi"]?.total, 2)
        XCTAssertNotNil(fila.listas["analise"], "a entrada 'analise' tem outro formato e não pode derrubar a leitura")

        let pronto = try XCTUnwrap(fila.itens.first { $0.numero == "0001234-56.2024.8.16.0021" })
        XCTAssertEqual(pronto.status, "concluido")
        XCTAssertEqual(pronto.versao, 1)
        XCTAssertTrue(pronto.analiseAtual)
        XCTAssertEqual(pronto.resumo?.termo, "27/11/2026")
        XCTAssertEqual(pronto.peca?.caminho, "Peças/Petição 0001234-56.2024.8.16.0021.pdf")
        XCTAssertEqual(pronto.intimacoes.first?.linhas.count, 2)
        XCTAssertEqual(pronto.partes, "Empresa Exemplo Ltda.")

        let eproc = try XCTUnwrap(fila.itens.first { $0.sistema == "eproc" })
        XCTAssertEqual(eproc.intimacoes.first?.juizo, "3ª Vara Cível de Maringá")
        XCTAssertNil(eproc.resumo)
    }

    func testDetalheDoServidorReal() throws {
        let d = try APIClient.decodificador.decode(DetalheProcesso.self, from: fixture("processo"))
        XCTAssertEqual(d.processo.id, 1)
        XCTAssertEqual(d.resultado.providencia, "Peticionar requerendo a pesquisa de endereço pelo SISBAJUD.")
        XCTAssertEqual(d.resultado.riscos.count, 1)
        XCTAssertEqual(d.resultado.prazo?.termoFinalEstimado, "27/11/2026")
        XCTAssertEqual(d.versoes.first?.usuario, "Usuária Demonstração")
        XCTAssertEqual(d.versoes.first?.arquivos.first?.ehPeca, true)
        XCTAssertNil(d.coleta)
    }

    func testEstadoInicial() throws {
        let e = try APIClient.decodificador.decode(EstadoInicial.self, from: fixture("estado-inicial"))
        XCTAssertTrue(e.temUsuario)
        XCTAssertEqual(e.usuario?.admin, true)
        XCTAssertNotNil(e.versao)
    }

    func testLeituraTolerante() throws {
        // A IA pode devolver tipos trocados; um item malformado não derruba a lista.
        let json = """
        {"itens": [
          {"id": 7, "sistema": "projudi", "numero": "1", "versao": "2", "bloqueado_por": 3, "prazo_correndo": 1,
           "intimacoes": [{"evento": 123, "linhas": "Autor x Réu", "grau": 2}, "lixo"],
           "resumo": {"providencia": ["a", "b"], "gerar_peca": "sim"}},
          {"sem_id": true}
        ], "listas": {}, "eu": null}
        """
        let fila = try APIClient.decodificador.decode(RespostaFila.self, from: Data(json.utf8))
        XCTAssertEqual(fila.itens.count, 1)
        let p = fila.itens[0]
        XCTAssertEqual(p.versao, 2)
        XCTAssertTrue(p.prazoCorrendo)
        XCTAssertEqual(p.intimacoes.count, 1)
        XCTAssertEqual(p.intimacoes[0].evento, "123")
        XCTAssertEqual(p.intimacoes[0].linhas, ["Autor x Réu"])
        XCTAssertEqual(p.resumo?.providencia, "a; b")
        XCTAssertNil(p.resumo?.gerarPeca)
    }

    func testResultadoComListasETextos() throws {
        let json = #"{"riscos": "um só", "observacoes": ["", "x"], "documentos_anexar": null, "prazo": "inválido"}"#
        let r = try APIClient.decodificador.decode(Resultado.self, from: Data(json.utf8))
        XCTAssertEqual(r.riscos, ["um só"])
        XCTAssertEqual(r.observacoes, ["x"])
        XCTAssertEqual(r.documentosAnexar, [])
        XCTAssertNil(r.prazo)
        XCTAssertTrue(r.vazio)
    }
}
