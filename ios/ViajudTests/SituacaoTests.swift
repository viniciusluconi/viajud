import XCTest
@testable import Viajud

final class SituacaoTests: XCTestCase {
    private func processo(_ status: String, _ ajuste: (inout Processo) -> Void = { _ in }) -> Processo {
        var p = Processo(id: 1, sistema: "projudi", numero: "0001234-56.2024.8.16.0021", status: status)
        ajuste(&p)
        return p
    }

    func testEstadoSegueAVersaoWeb() {
        XCTAssertEqual(Situacao.estado(processo("concluido")), "concluido")
        XCTAssertEqual(Situacao.estado(processo("concluido") { $0.protocolo = "123" }), "cumprido")
        XCTAssertEqual(Situacao.estado(processo("concluido") { $0.protocolo = "1"; $0.sistema = "eproc_tjsc" }), "protocolado")
        XCTAssertEqual(Situacao.estado(processo("concluido") { $0.estadoProtocolo = "incerto" }), "incerto")
        XCTAssertEqual(Situacao.estado(processo("concluido") { $0.estadoProtocolo = "falhou" }), "falhou")
        XCTAssertEqual(Situacao.estado(processo("concluido") { $0.novaIntimacao = true }), "nova")
        XCTAssertEqual(Situacao.estado(processo("concluido") { $0.novaIntimacao = true; $0.analiseAtual = true }), "concluido")
        XCTAssertEqual(Situacao.estado(processo("sem_peca") { $0.estadoRenuncia = "cumprido" }), "renunciado")
        XCTAssertEqual(Situacao.estado(processo("protocolando") { $0.estadoRenuncia = "enviando" }), "renunciando")
        XCTAssertEqual(Situacao.estado(processo("na_fila") { $0.estadoRenuncia = "falhou" }), "na_fila")
    }

    func testRotulos() {
        XCTAssertEqual(Situacao.rotulo("concluido"), "Peça pronta")
        XCTAssertEqual(Situacao.rotulo("coletando"), "Baixando os autos")
        XCTAssertEqual(Situacao.rotulo("desconhecido"), "desconhecido")
        XCTAssertEqual(Situacao.tom("gerando"), .andamento)
        XCTAssertEqual(Situacao.tom("erro"), .erro)
    }

    func testFiltros() {
        let eu = 5
        let pronto = processo("concluido")
        let comigo = processo("nova") { $0.bloqueadoPor = eu }
        let andando = processo("analisando")
        let conferir = processo("concluido") { $0.temProtocoloIncerto = true }
        let erro = processo("erro")

        XCTAssertTrue(Filtro.prontas.aceita(pronto, eu: eu))
        XCTAssertTrue(Filtro.novas.aceita(comigo, eu: eu))
        XCTAssertTrue(Filtro.minhas.aceita(comigo, eu: eu))
        XCTAssertFalse(Filtro.minhas.aceita(pronto, eu: eu))
        XCTAssertFalse(Filtro.minhas.aceita(pronto, eu: nil))
        XCTAssertTrue(Filtro.andamento.aceita(andando, eu: eu))
        XCTAssertTrue(Filtro.conferir.aceita(conferir, eu: eu))
        XCTAssertTrue(Filtro.erro.aceita(erro, eu: eu))
        XCTAssertTrue(Filtro.semPeca.aceita(processo("coletado"), eu: eu))
    }

    func testOrdemPoeConferenciaEErroPrimeiro() {
        let itens = [processo("concluido"), processo("erro"), processo("nova"), processo("concluido") { $0.estadoProtocolo = "incerto" }]
        let ordem = itens.sorted { Situacao.posicao($0) < Situacao.posicao($1) }.map(Situacao.estado)
        XCTAssertEqual(ordem, ["incerto", "erro", "nova", "concluido"])
    }

    func testBuscaSemAcentoEPorNumero() {
        let p = processo("nova") {
            $0.intimacoes = [Intimacao(evento: "Despacho", linhas: ["Comércio Modelo S.A. x Beltrano", "2ª Vara Cível"])]
        }
        XCTAssertTrue(Busca.aceita(p, termo: "comercio"))
        XCTAssertTrue(Busca.aceita(p, termo: "CIVEL beltrano"))
        XCTAssertTrue(Busca.aceita(p, termo: "00012345620248160021"))
        XCTAssertTrue(Busca.aceita(p, termo: "  "))
        XCTAssertFalse(Busca.aceita(p, termo: "fulano"))
    }

    func testSistemasEDatas() {
        XCTAssertEqual(Sistemas.nome("eproc_tjsc"), "eproc · TJSC")
        XCTAssertTrue(Sistemas.ehEproc("eproc_jfpr"))
        XCTAssertFalse(Sistemas.ehEproc("projudi"))
        XCTAssertEqual(Datas.dia("2026-11-20"), "20/11/2026")
        XCTAssertEqual(Datas.dia("20/11/2026"), "20/11/2026")
        XCTAssertEqual(Datas.instante("2026-01-02T08:05:00-03:00"), "02/01/2026 às 08:05")
        XCTAssertEqual(Datas.instante("2026-01-02 11:05:00"), "02/01/2026 às 08:05")
        XCTAssertNil(Datas.instante(nil))
    }
}
