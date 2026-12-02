import Foundation

/// Textos dos tribunais para exibição, com as mesmas regras de `capitalizar` e `nomeJuizo` em web/app.js.
enum Formatacao {
    private static let particulas: Set<String> = [
        "a", "à", "ao", "aos", "as", "às", "com", "da", "das", "de", "do", "dos", "e", "em", "na", "nas", "no", "nos",
        "o", "os", "ou", "para", "pela", "pelas", "pelo", "pelos", "per", "por", "sem", "sob", "sobre",
    ]
    private static let siglas: Set<String> = [
        "CPC", "CNJ", "CNPJ", "CPF", "INSS", "DJEN", "SA", "ME", "EPP", "MEI", "EIRELI", "PR", "SC", "RS", "UF", "TJPR",
        "TJSC", "TJRS", "TRF4", "JEC", "JEF", "STJ", "STF", "OAB", "MP", "FGTS", "IPTU", "IPVA", "ICMS", "SUS",
    ]
    private static let local = Locale(identifier: "pt_BR")

    /// "EXECUÇÃO DE TÍTULO EXTRAJUDICIAL" → "Execução de Título Extrajudicial". Texto que já tem minúsculas fica como veio.
    static func capitalizar(_ texto: String?) -> String {
        let t = (texto ?? "").split(whereSeparator: \.isWhitespace).joined(separator: " ")
        // "ª" e "º" contam como minúsculas no Swift (no JS, \p{Ll} não os inclui): ficam de fora da conferência.
        guard !t.isEmpty, !t.contains(where: { $0.isLowercase && $0 != "ª" && $0 != "º" }) else { return t }
        let caracteres = Array(t.lowercased(with: local))
        var saida = ""
        var palavra = ""
        var primeira = true

        func ehParteDePalavra(_ c: Character) -> Bool { c.isLetter || c.isNumber || c == "º" || c == "ª" }

        func fecharPalavra(proximo: Character?) {
            guard !palavra.isEmpty else { return }
            let maiuscula = palavra.uppercased(with: local)
            let inicio = primeira
            primeira = false
            let romano = maiuscula.allSatisfy({ "IVX".contains($0) }) && !(maiuscula == "I" && inicio)
            let abreviada = palavra.count == 1 && proximo == "."
            if siglas.contains(maiuscula) || romano || abreviada {
                saida += maiuscula
            } else if !inicio && particulas.contains(palavra) {
                saida += palavra
            } else {
                saida += palavra.prefix(1).uppercased(with: local) + palavra.dropFirst()
            }
            palavra = ""
        }

        for c in caracteres {
            if ehParteDePalavra(c) {
                palavra.append(c)
            } else {
                fecharPalavra(proximo: c)
                saida.append(c)
            }
        }
        fecharPalavra(proximo: nil)
        return saida
    }

    /// UF do tribunal do sistema ("TJPR" → "PR"), pelo cadastro de `Sistemas`.
    static func uf(_ sistema: String) -> String? {
        if sistema == "projudi" || sistema == "eproc" || sistema == "eproc_tjpr_2g" { return "PR" }
        let partes = sistema.split(separator: "_")
        guard partes.count >= 2 else { return nil }
        let tribunal = partes[1].uppercased()
        if tribunal == "TRF4" { return nil }
        return tribunal.count >= 2 ? String(tribunal.suffix(2)) : nil
    }

    /// Juízo por extenso: sem o "Juízo da" da capa do eproc e com a UF ("… de Cascavel/PR"). O código da lista do eproc
    /// ("CAS17VJ01", às vezes com o "Cadastrar Lembrete" grudado) aparece limpo enquanto o nome não é conhecido.
    static func juizo(_ texto: String?, sistema: String) -> String {
        var bruto = (texto ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        if let r = bruto.range(of: #"\s*Cadastrar(\s*Lembrete)?\s*$"#, options: [.regularExpression, .caseInsensitive]) {
            bruto.removeSubrange(r)
        }
        guard !bruto.isEmpty else { return "" }
        if bruto.range(of: #"^[A-Z0-9]+$"#, options: .regularExpression) != nil { return bruto }
        var nome = capitalizar(bruto)
        if let r = nome.range(of: #"^Ju[ií]zo\s+(de\s+Direito\s+)?d[aeo]s?\s+(?=\S)"#,
                              options: [.regularExpression, .caseInsensitive]) {
            nome.removeSubrange(r)
        }
        if let uf = uf(sistema), nome.range(of: #"/[A-Z]{2}$"#, options: .regularExpression) == nil {
            nome += "/" + uf
        }
        return nome
    }
}
