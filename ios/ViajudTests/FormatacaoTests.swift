import XCTest
@testable import Viajud

/// Mesmas regras de `capitalizar` e `nomeJuizo` em web/app.js.
final class FormatacaoTests: XCTestCase {
    func testCapitalizaTextosEmMaiusculas() {
        XCTAssertEqual(Formatacao.capitalizar("EXECUÇÃO DE TÍTULO EXTRAJUDICIAL"), "Execução de Título Extrajudicial")
        XCTAssertEqual(Formatacao.capitalizar("EMBARGOS À EXECUÇÃO"), "Embargos à Execução")
        XCTAssertEqual(Formatacao.capitalizar("AÇÃO CIVIL PÚBLICA DO INSS"), "Ação Civil Pública do INSS")
        XCTAssertEqual(Formatacao.capitalizar("COMERCIO MODELO S.A."), "Comercio Modelo S.A.")
        XCTAssertEqual(Formatacao.capitalizar("VI VARA CÍVEL"), "VI Vara Cível")
        XCTAssertEqual(Formatacao.capitalizar("Cumprimento de sentença"), "Cumprimento de sentença")
        XCTAssertEqual(Formatacao.capitalizar(nil), "")
    }

    func testJuizoPorExtensoComUF() {
        XCTAssertEqual(Formatacao.juizo("Juízo da 3º Juizado Especial Cível, Criminal e da Fazenda Pública de Cascavel", sistema: "eproc"),
                       "3º Juizado Especial Cível, Criminal e da Fazenda Pública de Cascavel/PR")
        XCTAssertEqual(Formatacao.juizo("CAS17VJ01Cadastrar", sistema: "eproc"), "CAS17VJ01")
        XCTAssertEqual(Formatacao.juizo("1º Juizado Especial Cível de Cascavel", sistema: "projudi"), "1º Juizado Especial Cível de Cascavel/PR")
        XCTAssertEqual(Formatacao.juizo("JUÍZO DA 2ª VARA CÍVEL DE BLUMENAU", sistema: "eproc_tjsc"), "2ª Vara Cível de Blumenau/SC")
        XCTAssertEqual(Formatacao.juizo("Vara Cível de Toledo/PR", sistema: "projudi"), "Vara Cível de Toledo/PR")
        XCTAssertEqual(Formatacao.juizo(nil, sistema: "eproc"), "")
    }
}
