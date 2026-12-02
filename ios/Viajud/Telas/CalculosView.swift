import SwiftUI
import UIKit

// Tela Cálculos: cálculo judicial (demonstrativo do art. 524 do CPC), como `paginaCalculos` em web/app.js. O servidor
// calcula com os índices oficiais (app/calculo.py) e gera o demonstrativo em PDF e DOCX (app/gerador.py).

// MARK: - Modelos

/// Critério de juros (`GET /api/calculo/opcoes`, `criterios`).
struct CriterioCalculo: Decodable, Identifiable, Hashable {
    var id: String
    var nome: String
    var descricao: String
    /// "selic", "fixo" ou "nenhum".
    var jurosAnterior: String
    /// "taxa_legal", "fixo" ou "nenhum".
    var jurosPosterior: String

    enum CodingKeys: String, CodingKey { case id, nome, descricao, jurosAnterior, jurosPosterior }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = c.texto(.id) ?? ""
        nome = c.texto(.nome) ?? id
        descricao = c.texto(.descricao) ?? ""
        jurosAnterior = c.texto(.jurosAnterior) ?? ""
        jurosPosterior = c.texto(.jurosPosterior) ?? ""
    }
}

/// Índice ou método de correção (`{"id": "ipca15", "nome": "IPCA-15 (IBGE)"}`).
struct ItemOpcaoCalculo: Decodable, Identifiable, Hashable {
    var id: String
    var nome: String

    enum CodingKeys: String, CodingKey { case id, nome }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = c.texto(.id) ?? ""
        nome = c.texto(.nome) ?? id
    }
}

/// Situação de uma série de índices (app/indices.py, `status`).
struct SerieIndiceCalculo: Decodable, Identifiable, Hashable {
    var serie: String
    var nome: String
    var meses: Int
    var inicio: String?
    var fim: String?
    var ultimoValor: Double?
    var fonte: String?

    var id: String { serie }

    enum CodingKeys: String, CodingKey { case serie, nome, meses, inicio, fim, ultimoValor, fonte }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        serie = c.texto(.serie) ?? ""
        nome = c.texto(.nome) ?? serie
        meses = c.inteiro(.meses) ?? 0
        inicio = c.texto(.inicio)
        fim = c.texto(.fim)
        ultimoValor = c.realCalculo(.ultimoValor)
        fonte = c.texto(.fonte)
    }
}

struct StatusIndicesCalculo: Decodable {
    var series: [SerieIndiceCalculo]
    var atualizadoEm: String?

    enum CodingKeys: String, CodingKey { case series, atualizadoEm }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        series = c.lista(.series)
        atualizadoEm = c.texto(.atualizadoEm)
    }
}

/// `GET /api/calculo/opcoes`.
struct OpcoesCalculo: Decodable {
    var criterios: [CriterioCalculo]
    var indices: [ItemOpcaoCalculo]
    var metodos: [ItemOpcaoCalculo]
    var indicePadrao: String?
    var metodoPadrao: String?
    var statusIndices: StatusIndicesCalculo?

    enum CodingKeys: String, CodingKey { case criterios, indices, metodos, indicePadrao, metodoPadrao, statusIndices }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let lidos: [CriterioCalculo] = c.lista(.criterios)
        criterios = lidos.filter { !$0.id.isEmpty }
        let idx: [ItemOpcaoCalculo] = c.lista(.indices)
        indices = idx.filter { !$0.id.isEmpty }
        let met: [ItemOpcaoCalculo] = c.lista(.metodos)
        metodos = met.filter { !$0.id.isEmpty }
        indicePadrao = c.texto(.indicePadrao)
        metodoPadrao = c.texto(.metodoPadrao)
        statusIndices = try? c.decodeIfPresent(StatusIndicesCalculo.self, forKey: .statusIndices)
    }
}

/// Mês de uma série (`GET /api/indices`, `tabela`).
struct LinhaIndiceCalculo: Decodable, Identifiable, Hashable {
    var competencia: String
    var valor: Double?
    var fonte: String?

    var id: String { competencia }

    enum CodingKeys: String, CodingKey { case competencia, valor, fonte }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        competencia = c.texto(.competencia) ?? ""
        valor = c.realCalculo(.valor)
        fonte = c.texto(.fonte)
    }
}

/// `GET /api/indices?serie=...`: `{"status": {...}, "tabela": [...]}`.
struct RespostaIndicesCalculo: Decodable {
    var status: StatusIndicesCalculo?
    var tabela: [LinhaIndiceCalculo]

    enum CodingKeys: String, CodingKey { case status, tabela }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        status = try? c.decodeIfPresent(StatusIndicesCalculo.self, forKey: .status)
        tabela = c.lista(.tabela)
    }
}

/// Parcela atualizada no resultado (`calculo.para_json`, `parcelas`).
struct LinhaResultadoCalculo: Decodable {
    var descricao: String
    var data: String?
    var jurosDesde: String?
    var valor: Double
    var valorCorrigido: Double
    var jurosValor: Double
    var total: Double

    enum CodingKeys: String, CodingKey { case descricao, data, jurosDesde, valor, valorCorrigido, jurosValor, total }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        descricao = c.texto(.descricao) ?? ""
        data = c.texto(.data)
        jurosDesde = c.texto(.jurosDesde)
        valor = c.realCalculo(.valor) ?? 0
        valorCorrigido = c.realCalculo(.valorCorrigido) ?? 0
        jurosValor = c.realCalculo(.jurosValor) ?? 0
        total = c.realCalculo(.total) ?? 0
    }
}

/// Pagamento imputado (art. 354 do CC): primeiro nos juros, depois no capital.
struct AbatimentoResultadoCalculo: Decodable {
    var descricao: String
    var data: String?
    var valor: Double
    var juros: Double
    var capital: Double

    enum CodingKeys: String, CodingKey { case descricao, data, valor, juros, capital }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        descricao = c.texto(.descricao) ?? ""
        data = c.texto(.data)
        valor = c.realCalculo(.valor) ?? 0
        juros = c.realCalculo(.juros) ?? 0
        capital = c.realCalculo(.capital) ?? 0
    }
}

struct AcrescimoResultadoCalculo: Decodable {
    var descricao: String
    var percentual: Double
    var valor: Double

    enum CodingKeys: String, CodingKey { case descricao, percentual, valor }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        descricao = c.texto(.descricao) ?? ""
        percentual = c.realCalculo(.percentual) ?? 0
        valor = c.realCalculo(.valor) ?? 0
    }
}

struct TotaisResultadoCalculo: Decodable {
    var valor: Double
    var valorCorrigido: Double
    var jurosValor: Double
    var total: Double

    enum CodingKeys: String, CodingKey { case valor, valorCorrigido, jurosValor, total }

    init(valor: Double, valorCorrigido: Double, jurosValor: Double, total: Double) {
        self.valor = valor
        self.valorCorrigido = valorCorrigido
        self.jurosValor = jurosValor
        self.total = total
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        valor = c.realCalculo(.valor) ?? 0
        valorCorrigido = c.realCalculo(.valorCorrigido) ?? 0
        jurosValor = c.realCalculo(.jurosValor) ?? 0
        total = c.realCalculo(.total) ?? 0
    }
}

/// Resultado do cálculo (`POST /api/calculo`, ou `resultado` em `POST /api/calculo/documento`).
struct ResultadoCalculo: Decodable {
    var autos: String?
    var credor: String?
    var devedor: String?
    var dataCalculo: String?
    var parcelas: [LinhaResultadoCalculo] = []
    var abatimentos: [AbatimentoResultadoCalculo] = []
    var acrescimos: [AcrescimoResultadoCalculo] = []
    var bruto = 0.0
    var abatido = 0.0
    var subtotal = 0.0
    var total = 0.0
    var avisos: [String] = []
    var criteriosTexto: [String] = []
    var rotuloJuros = "Juros"
    /// `placeholders.TOTAL_CALCULO`: "R$ 1.234,56 (mil duzentos e trinta e quatro reais e cinquenta e seis centavos)".
    var totalExtenso: String?
    var totais: TotaisResultadoCalculo?

    enum CodingKeys: String, CodingKey {
        case parametros, parcelas, abatimentos, acrescimos, bruto, abatido, subtotal, total, avisos, criteriosTexto,
             rotuloJuros, placeholders, totaisParcelas
    }

    private enum ChavesParametros: String, CodingKey { case autos, credor, devedor, dataCalculo }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        if let p = try? c.nestedContainer(keyedBy: ChavesParametros.self, forKey: .parametros) {
            autos = p.texto(.autos)
            credor = p.texto(.credor)
            devedor = p.texto(.devedor)
            dataCalculo = p.texto(.dataCalculo)
        }
        parcelas = c.lista(.parcelas)
        abatimentos = c.lista(.abatimentos)
        acrescimos = c.lista(.acrescimos)
        bruto = c.realCalculo(.bruto) ?? 0
        abatido = c.realCalculo(.abatido) ?? 0
        subtotal = c.realCalculo(.subtotal) ?? 0
        total = c.realCalculo(.total) ?? 0
        avisos = c.textos(.avisos)
        criteriosTexto = c.textos(.criteriosTexto)
        rotuloJuros = c.texto(.rotuloJuros) ?? "Juros"
        // As chaves de `placeholders` vêm em maiúsculas ("TOTAL_CALCULO"); o `convertFromSnakeCase` do decodificador
        // as transforma ("totalCalculo"). A comparação ignora as duas formas.
        if let ph = try? c.nestedContainer(keyedBy: ChaveLivreCalculo.self, forKey: .placeholders) {
            for chave in ph.allKeys
            where chave.stringValue.replacingOccurrences(of: "_", with: "").lowercased() == "totalcalculo" {
                totalExtenso = try? ph.decode(String.self, forKey: chave)
            }
        }
        totais = try? c.decodeIfPresent(TotaisResultadoCalculo.self, forKey: .totaisParcelas)
    }

    /// Totais das parcelas (do servidor ou somados aqui).
    var totaisParcelas: TotaisResultadoCalculo {
        if let totais { return totais }
        return TotaisResultadoCalculo(valor: parcelas.reduce(0) { $0 + $1.valor },
                                      valorCorrigido: parcelas.reduce(0) { $0 + $1.valorCorrigido },
                                      jurosValor: parcelas.reduce(0) { $0 + $1.jurosValor },
                                      total: parcelas.reduce(0) { $0 + $1.total })
    }
}

/// `POST /api/calculo/documento`: `{"ok": true, "arquivos": [...], "resultado": {...}}`.
struct DocumentoCalculo: Decodable {
    var arquivos: [Arquivo]
    var resultado: ResultadoCalculo?

    enum CodingKeys: String, CodingKey { case arquivos, resultado }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        arquivos = c.lista(.arquivos)
        resultado = try? c.decodeIfPresent(ResultadoCalculo.self, forKey: .resultado)
    }
}

/// Chave qualquer, para ler um objeto de chaves livres.
private struct ChaveLivreCalculo: CodingKey {
    var stringValue: String
    var intValue: Int?

    init?(stringValue: String) {
        self.stringValue = stringValue
        intValue = nil
    }

    init?(intValue: Int) {
        stringValue = String(intValue)
        self.intValue = intValue
    }
}

fileprivate extension KeyedDecodingContainer {
    /// Número (inteiro, decimal ou texto numérico); nil se ausente ou nulo.
    func realCalculo(_ chave: Key) -> Double? {
        if let d = try? decodeIfPresent(Double.self, forKey: chave) { return d }
        if let i = try? decodeIfPresent(Int.self, forKey: chave) { return Double(i) }
        if let s = try? decodeIfPresent(String.self, forKey: chave) { return Double(s) }
        return nil
    }
}

// MARK: - API

extension APIClient {
    func calculoOpcoes() async throws -> OpcoesCalculo {
        try await get("/api/calculo/opcoes")
    }

    /// `corpo`: a especificação de app/calculo.py (`normalizar`).
    func calculoCalcular(_ corpo: [String: Any]) async throws -> ResultadoCalculo {
        try await enviar("POST", "/api/calculo", corpo: corpo, tempoLimite: 120)
    }

    /// Calcula e gera o demonstrativo em PDF e DOCX (o gerador do servidor pode levar alguns segundos).
    func calculoDocumento(_ corpo: [String: Any]) async throws -> DocumentoCalculo {
        try await enviar("POST", "/api/calculo/documento", corpo: corpo, tempoLimite: 300)
    }

    /// Situação das séries e os últimos 36 meses da série pedida.
    func calculoIndices(serie: String) async throws -> RespostaIndicesCalculo {
        try await get("/api/indices", consulta: [URLQueryItem(name: "serie", value: serie)])
    }

    /// Pede a atualização dos índices (BCB e IBGE) em segundo plano no servidor.
    func calculoAtualizarIndices() async throws {
        let _: RespostaOK = try await enviar("POST", "/api/indices/atualizar", corpo: [:])
    }
}

// MARK: - Formatação

private enum FormatoCalculo {
    static let fuso: TimeZone = TimeZone(identifier: "America/Sao_Paulo") ?? TimeZone(secondsFromGMT: -3 * 3600) ?? .current

    /// Data no formato do servidor (`AAAA-MM-DD`), no fuso de Brasília.
    static func iso(_ data: Date) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.calendar = Calendar(identifier: .gregorian)
        f.timeZone = fuso
        f.dateFormat = "yyyy-MM-dd"
        return f.string(from: data)
    }

    static func dia(_ iso: String?) -> String {
        Datas.dia(iso) ?? "—"
    }

    static func moeda(_ valor: Double) -> String {
        let f = NumberFormatter()
        f.locale = Locale(identifier: "pt_BR")
        f.numberStyle = .currency
        f.currencyCode = "BRL"
        f.minimumFractionDigits = 2
        f.maximumFractionDigits = 2
        return f.string(from: NSNumber(value: valor)) ?? String(format: "R$ %.2f", valor)
    }

    static func numero(_ valor: Double, casas: Int) -> String {
        let f = NumberFormatter()
        f.locale = Locale(identifier: "pt_BR")
        f.numberStyle = .decimal
        f.minimumFractionDigits = casas
        f.maximumFractionDigits = casas
        return f.string(from: NSNumber(value: valor)) ?? String(valor)
    }

    /// "2026-10" → "10/2026".
    static func competencia(_ c: String?) -> String {
        guard let c, c.count >= 7 else { return c ?? "—" }
        return String(c.dropFirst(5).prefix(2)) + "/" + String(c.prefix(4))
    }

    static func casasSerie(_ serie: String) -> Int {
        switch serie {
        case "taxa_legal": return 6
        case "selic": return 4
        default: return 2
        }
    }

    static func nomeSerie(_ s: SerieIndiceCalculo) -> String {
        switch s.serie {
        case "ipca15": return "IPCA-15"
        case "selic": return "Selic mensal"
        case "taxa_legal": return "Taxa legal"
        case "ipca": return "IPCA"
        case "inpc": return "INPC"
        default: return s.nome
        }
    }

    /// Lê o valor digitado como o servidor (app/calculo.py, `_numero`): "1.234,56", "1234,56", "1234.56", "R$ 10".
    static func valor(_ texto: String) -> Double? {
        var s = texto
        for trecho in ["R$", "%", " ", "\u{00A0}"] {
            s = s.replacingOccurrences(of: trecho, with: "")
        }
        if s.contains(",") {
            s = s.replacingOccurrences(of: ".", with: "").replacingOccurrences(of: ",", with: ".")
        } else if s.range(of: #"^-?\d{1,3}(\.\d{3})+$"#, options: .regularExpression) != nil {
            s = s.replacingOccurrences(of: ".", with: "")
        }
        return Double(s)
    }
}

private struct ErroFormularioCalculo: LocalizedError {
    let mensagem: String
    init(_ mensagem: String) { self.mensagem = mensagem }
    var errorDescription: String? { mensagem }
}

// MARK: - Formulário (estado da tela)

private struct ParcelaCalculo: Identifiable {
    let id = UUID()
    var descricao = ""
    var valor = ""
    var data: Date?
    var jurosDesde: Date?
    var semJuros = false
}

private struct AbatimentoCalculo: Identifiable {
    let id = UUID()
    var descricao = ""
    var valor = ""
    var data: Date?
}

private struct FormularioCalculo {
    var criterio = "legal"
    var indice = "ipca15"
    /// Vazio: o mesmo índice em todo o período.
    var indiceAnterior = ""
    var metodo = "pro_rata"
    var dataCalculo = Date()
    var taxaAnterior = "1"
    var taxaPosterior = "1"
    var autos = ""
    var credor = ""
    var devedor = ""
    var parcelas: [ParcelaCalculo] = [ParcelaCalculo()]
    var abatimentos: [AbatimentoCalculo] = []
    var multa = false
    var honorarios = false

    static func padrao(_ o: OpcoesCalculo?) -> FormularioCalculo {
        var f = FormularioCalculo()
        if let i = o?.indicePadrao, !i.isEmpty { f.indice = i }
        if let m = o?.metodoPadrao, !m.isEmpty { f.metodo = m }
        return f
    }

    /// O corpo de `POST /api/calculo` (como `specCalculo` na versão web). Os valores vão como digitados: o servidor
    /// aceita a vírgula decimal e o ponto de milhar.
    func corpo() throws -> [String: Any] {
        var listaParcelas: [[String: Any]] = []
        for (i, p) in parcelas.enumerated() {
            let valor = p.valor.trimmingCharacters(in: .whitespacesAndNewlines)
            if valor.isEmpty { continue }
            guard let numero = FormatoCalculo.valor(valor), numero > 0 else {
                throw ErroFormularioCalculo("Valor inválido na parcela \(i + 1): «\(valor)».")
            }
            guard let data = p.data else {
                throw ErroFormularioCalculo("Informe a data-base da correção da parcela \(i + 1).")
            }
            var item: [String: Any] = [
                "descricao": p.descricao.trimmingCharacters(in: .whitespacesAndNewlines),
                "valor": valor,
                "data": FormatoCalculo.iso(data),
                "sem_juros": p.semJuros,
            ]
            if !p.semJuros, let juros = p.jurosDesde {
                item["juros_desde"] = FormatoCalculo.iso(juros)
            } else {
                item["juros_desde"] = NSNull()
            }
            listaParcelas.append(item)
        }
        if listaParcelas.isEmpty {
            throw ErroFormularioCalculo("Informe ao menos uma parcela com valor.")
        }

        var listaAbatimentos: [[String: Any]] = []
        for (i, a) in abatimentos.enumerated() {
            let valor = a.valor.trimmingCharacters(in: .whitespacesAndNewlines)
            if valor.isEmpty { continue }
            guard let numero = FormatoCalculo.valor(valor), numero > 0 else {
                throw ErroFormularioCalculo("Valor inválido no pagamento \(i + 1): «\(valor)».")
            }
            guard let data = a.data else {
                throw ErroFormularioCalculo("Informe a data do pagamento \(i + 1).")
            }
            listaAbatimentos.append([
                "descricao": a.descricao.trimmingCharacters(in: .whitespacesAndNewlines),
                "valor": valor,
                "data": FormatoCalculo.iso(data),
            ])
        }

        var acrescimos: [[String: Any]] = []
        if multa {
            acrescimos.append(["descricao": "Multa (art. 523, § 1º, do CPC)", "percentual": 10])
        }
        if honorarios {
            acrescimos.append(["descricao": "Honorários advocatícios (art. 523, § 1º, do CPC)", "percentual": 10])
        }

        var corpo: [String: Any] = [
            "criterio": criterio,
            "indice": indice,
            "metodo_correcao": metodo,
            "taxa_anterior": taxaAnterior.trimmingCharacters(in: .whitespacesAndNewlines),
            "taxa_posterior": taxaPosterior.trimmingCharacters(in: .whitespacesAndNewlines),
            "data_calculo": FormatoCalculo.iso(dataCalculo),
            "autos": autos.trimmingCharacters(in: .whitespacesAndNewlines),
            "credor": credor.trimmingCharacters(in: .whitespacesAndNewlines),
            "devedor": devedor.trimmingCharacters(in: .whitespacesAndNewlines),
            "parcelas": listaParcelas,
            "abatimentos": listaAbatimentos,
            "acrescimos": acrescimos,
        ]
        if !indiceAnterior.isEmpty { corpo["indice_anterior"] = indiceAnterior }
        return corpo
    }
}

// MARK: - Tela

struct CalculosView: View {
    @Environment(AppModel.self) private var app

    @State private var opcoes: OpcoesCalculo?
    @State private var erroCarga: String?
    @State private var form = FormularioCalculo()
    @State private var calculando = false
    @State private var gerandoDocumento = false
    @State private var resultado: ResultadoCalculo?
    @State private var arquivos: [Arquivo] = []
    @State private var pdfAberto: Arquivo?
    @State private var statusIndices: StatusIndicesCalculo?
    @State private var atualizandoIndices = false
    @State private var aviso: String?

    private var ocupado: Bool { calculando || gerandoDocumento }

    var body: some View {
        Group {
            if let opcoes {
                formulario(opcoes)
            } else if let erroCarga {
                ContentUnavailableView {
                    Label("Não foi possível carregar", systemImage: "exclamationmark.triangle")
                } description: {
                    Text(erroCarga)
                } actions: {
                    Button("Tentar de novo") { Task { await carregar() } }
                }
            } else {
                ProgressView("Carregando os critérios…")
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .navigationTitle("Cálculos")
        .toolbar {
            ToolbarItemGroup(placement: .keyboard) {
                Spacer()
                Button("OK") { fecharTeclado() }
            }
        }
        .task {
            if opcoes == nil { await carregar() }
        }
        .alert("Viajud", isPresented: Binding(get: { aviso != nil }, set: { if !$0 { aviso = nil } })) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(aviso ?? "")
        }
        .navigationDestination(item: $pdfAberto) { arquivo in
            if let api = app.api {
                ArquivoView(titulo: "Demonstrativo de cálculo", nome: arquivo.nome, endereco: api.urlArquivo(arquivo.caminho))
            }
        }
    }

    private func formulario(_ o: OpcoesCalculo) -> some View {
        ScrollViewReader { proxy in
            Form {
                secaoCriterios(o)
                secaoIdentificacao
                secoesParcelas
                secoesAbatimentos
                secaoAcrescimos
                secaoAcoes(proxy)
                if let resultado {
                    secoesResultado(resultado)
                }
                secaoIndices
            }
            .scrollDismissesKeyboard(.interactively)
        }
    }

    // MARK: critérios

    @ViewBuilder
    private func secaoCriterios(_ o: OpcoesCalculo) -> some View {
        let criterio = o.criterios.first(where: { $0.id == form.criterio }) ?? o.criterios.first
        let usaAnterior = criterio?.jurosAnterior == "fixo"
        let usaPosterior = criterio?.jurosPosterior == "fixo"
        Section {
            Picker("Critério de juros", selection: $form.criterio) {
                ForEach(o.criterios) { c in
                    Text(c.nome).tag(c.id)
                }
            }
            .pickerStyle(.navigationLink)
            .accessibilityIdentifier("calculoCriterio")
            Picker("Índice de correção", selection: $form.indice) {
                ForEach(o.indices) { i in
                    Text(i.nome).tag(i.id)
                }
            }
            Picker("Índice até 29/08/2024", selection: $form.indiceAnterior) {
                Text("O mesmo").tag("")
                ForEach(o.indices) { i in
                    Text(i.nome).tag(i.id)
                }
            }
            Picker("Correção", selection: $form.metodo) {
                ForEach(o.metodos) { m in
                    Text(m.nome).tag(m.id)
                }
            }
            DatePicker("Data do cálculo", selection: $form.dataCalculo, displayedComponents: .date)
                .environment(\.timeZone, FormatoCalculo.fuso)
            if usaAnterior {
                campoNumero(usaPosterior ? "Juros (% ao mês)" : "Juros até 29/08/2024 (% ao mês)",
                            texto: $form.taxaAnterior, exemplo: "1")
            }
            if usaAnterior && usaPosterior {
                campoNumero("Juros desde 30/08/2024 (% ao mês)", texto: $form.taxaPosterior, exemplo: "1")
            }
        } header: {
            Text("Critérios")
        } footer: {
            if let criterio {
                Text(criterio.nome + ". " + criterio.descricao)
            }
        }
    }

    private var secaoIdentificacao: some View {
        Section {
            TextField("Autos (opcional)", text: $form.autos)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
            TextField("Credor (opcional)", text: $form.credor)
                .textInputAutocapitalization(.words)
            TextField("Devedor (opcional)", text: $form.devedor)
                .textInputAutocapitalization(.words)
        } header: {
            Text("Identificação")
        }
    }

    // MARK: parcelas e abatimentos

    @ViewBuilder
    private var secoesParcelas: some View {
        ForEach(form.parcelas) { p in
            let b = parcela(p.id)
            let n = (form.parcelas.firstIndex(where: { $0.id == p.id }) ?? 0) + 1
            Section {
                TextField("Descrição (ex.: Valor da condenação)", text: b.descricao)
                campoNumero("Valor (R$)", texto: b.valor, exemplo: "0,00")
                CampoDataCalculo(rotulo: "Data-base da correção", data: b.data)
                Toggle("Sem juros (ex.: custas)", isOn: b.semJuros)
                if !p.semJuros {
                    CampoDataCalculo(rotulo: "Juros desde", data: b.jurosDesde)
                }
                Button(role: .destructive) {
                    removerParcela(p.id)
                } label: {
                    Label("Remover parcela", systemImage: "trash").labelStyle(.titleAndIcon)
                }
                .accessibilityIdentifier("calculoRemoverParcela")
            } header: {
                Text("Parcela \(n)")
            }
        }
        Section {
            Button {
                form.parcelas.append(ParcelaCalculo())
            } label: {
                Label("Parcela", systemImage: "plus").labelStyle(.titleAndIcon)
            }
            .accessibilityIdentifier("calculoAdicionarParcela")
        } footer: {
            Text("Juros desde: citação, vencimento, evento danoso ou trânsito em julgado, conforme o título.")
        }
    }

    @ViewBuilder
    private var secoesAbatimentos: some View {
        ForEach(form.abatimentos) { a in
            let b = abatimento(a.id)
            let n = (form.abatimentos.firstIndex(where: { $0.id == a.id }) ?? 0) + 1
            Section {
                TextField("Descrição (ex.: Depósito judicial)", text: b.descricao)
                campoNumero("Valor (R$)", texto: b.valor, exemplo: "0,00")
                CampoDataCalculo(rotulo: "Data", data: b.data)
                Button(role: .destructive) {
                    form.abatimentos.removeAll { $0.id == a.id }
                } label: {
                    Label("Remover pagamento", systemImage: "trash").labelStyle(.titleAndIcon)
                }
                .accessibilityIdentifier("calculoRemoverPagamento")
            } header: {
                Text("Pagamento \(n)")
            }
        }
        Section {
            Button {
                form.abatimentos.append(AbatimentoCalculo())
            } label: {
                Label("Pagamento", systemImage: "plus").labelStyle(.titleAndIcon)
            }
            .accessibilityIdentifier("calculoAdicionarPagamento")
        } header: {
            if form.abatimentos.isEmpty { Text("Abatimentos") }
        } footer: {
            Text(form.abatimentos.isEmpty
                 ? "Nenhum pagamento. Os abatimentos são imputados primeiro nos juros (art. 354 do CC)."
                 : "Os abatimentos são imputados primeiro nos juros (art. 354 do CC).")
        }
    }

    private var secaoAcrescimos: some View {
        Section {
            Toggle("Multa de 10% (art. 523, § 1º, do CPC)", isOn: $form.multa)
            Toggle("Honorários de 10% (art. 523, § 1º, do CPC)", isOn: $form.honorarios)
        } header: {
            Text("Acréscimos")
        }
    }

    private func secaoAcoes(_ proxy: ScrollViewProxy) -> some View {
        Section {
            Button {
                Task { await calcular(documento: false, proxy: proxy) }
            } label: {
                HStack {
                    Spacer()
                    if calculando {
                        ProgressView().tint(.white)
                    } else {
                        Label("Calcular", systemImage: "equal.circle").labelStyle(.titleAndIcon)
                    }
                    Spacer()
                }
            }
            .buttonStyle(.borderedProminent)
            .disabled(ocupado)
            .listRowInsets(EdgeInsets(top: 8, leading: 16, bottom: 4, trailing: 16))
            .accessibilityIdentifier("calculoCalcular")
            Button {
                Task { await calcular(documento: true, proxy: proxy) }
            } label: {
                HStack {
                    Spacer()
                    if gerandoDocumento {
                        ProgressView()
                        Text("Gerando o demonstrativo…")
                    } else {
                        Label("Gerar demonstrativo (PDF e DOCX)", systemImage: "doc.richtext").labelStyle(.titleAndIcon)
                    }
                    Spacer()
                }
            }
            .buttonStyle(.bordered)
            .disabled(ocupado)
            .listRowInsets(EdgeInsets(top: 4, leading: 16, bottom: 4, trailing: 16))
            .accessibilityIdentifier("calculoDocumento")
            Button(role: .destructive) {
                limpar()
            } label: {
                HStack {
                    Spacer()
                    Text("Limpar")
                    Spacer()
                }
            }
            .disabled(ocupado)
            .accessibilityIdentifier("calculoLimpar")
        }
    }

    // MARK: resultado

    @ViewBuilder
    private func secoesResultado(_ r: ResultadoCalculo) -> some View {
        let dataCalculo = FormatoCalculo.dia(r.dataCalculo)
        Section {
            VStack(alignment: .leading, spacing: 2) {
                Text("Total geral").font(.caption).foregroundStyle(.secondary)
                Text(FormatoCalculo.moeda(r.total))
                    .font(.title2.weight(.bold).monospacedDigit())
                    .textSelection(.enabled)
                    .accessibilityIdentifier("calculoTotal")
                Text("Atualizado até \(dataCalculo)").font(.caption).foregroundStyle(.secondary)
            }
            .padding(.vertical, 4)
            .id("resultadoCalculo")
            ForEach(r.avisos, id: \.self) { a in
                Label(a, systemImage: "exclamationmark.triangle.fill")
                    .labelStyle(.titleAndIcon)
                    .font(.footnote)
                    .foregroundStyle(.orange)
            }
            LinhaInfo(rotulo: "Autos nº", valor: r.autos)
            LinhaInfo(rotulo: "Credor", valor: r.credor)
            LinhaInfo(rotulo: "Devedor", valor: r.devedor)
            ForEach(r.criteriosTexto, id: \.self) { f in
                if let corte = f.range(of: ": ") {
                    LinhaTextoCalculo(rotulo: String(f[..<corte.lowerBound]), valor: String(f[corte.upperBound...]))
                } else {
                    Text(f).font(.footnote)
                }
            }
            ForEach(arquivos) { a in
                if let api = app.api {
                    NavigationLink {
                        ArquivoView(titulo: a.rotulo ?? a.nome, nome: a.nome, endereco: api.urlArquivo(a.caminho))
                    } label: {
                        Label(a.ehPDF ? "Demonstrativo em PDF" : "Demonstrativo em Word (DOCX)",
                              systemImage: a.ehPDF ? "doc.richtext" : "doc.text")
                            .labelStyle(.titleAndIcon)
                    }
                    .accessibilityIdentifier(a.ehPDF ? "calculoAbrirPDF" : "calculoAbrirDOCX")
                }
            }
        } header: {
            Text("Planilha de débitos judiciais")
        }

        Section {
            ForEach(r.parcelas.indices, id: \.self) { i in
                linhaParcela(r.parcelas[i], numero: i + 1, rotuloJuros: r.rotuloJuros, dataCalculo: dataCalculo)
            }
            let t = r.totaisParcelas
            VStack(alignment: .leading, spacing: 4) {
                HStack(alignment: .firstTextBaseline) {
                    Text("Totais").font(.subheadline.weight(.semibold))
                    Spacer()
                    Text(FormatoCalculo.moeda(t.total)).font(.subheadline.weight(.semibold).monospacedDigit())
                }
                ParValorCalculo(rotulo: "Valor original", valor: FormatoCalculo.numero(t.valor, casas: 2))
                ParValorCalculo(rotulo: "Valor corrigido", valor: FormatoCalculo.numero(t.valorCorrigido, casas: 2))
                ParValorCalculo(rotulo: r.rotuloJuros, valor: FormatoCalculo.numero(t.jurosValor, casas: 2))
            }
            .padding(.vertical, 2)
        } header: {
            Text("Parcelas")
        }

        if !r.abatimentos.isEmpty {
            Section {
                ForEach(r.abatimentos.indices, id: \.self) { i in
                    let a = r.abatimentos[i]
                    VStack(alignment: .leading, spacing: 4) {
                        HStack(alignment: .firstTextBaseline) {
                            Text("\(FormatoCalculo.dia(a.data)) · \(a.descricao)").font(.subheadline.weight(.semibold))
                            Spacer()
                            Text(FormatoCalculo.moeda(a.valor)).font(.subheadline.monospacedDigit())
                        }
                        ParValorCalculo(rotulo: "Imputado nos juros", valor: FormatoCalculo.moeda(a.juros))
                        ParValorCalculo(rotulo: "Imputado no capital", valor: FormatoCalculo.moeda(a.capital))
                    }
                    .padding(.vertical, 2)
                }
            } header: {
                Text("Abatimentos")
            }
        }

        Section {
            if !r.abatimentos.isEmpty {
                linhaResumo("Total das parcelas atualizadas", r.bruto)
                linhaResumo("(-) Abatimentos atualizados", -r.abatido)
            }
            linhaResumo("Subtotal", r.subtotal, destaque: true)
            ForEach(r.acrescimos.indices, id: \.self) { i in
                let a = r.acrescimos[i]
                linhaResumo("\(a.descricao) (\(FormatoCalculo.numero(a.percentual, casas: 2))%)", a.valor)
            }
            HStack(alignment: .firstTextBaseline) {
                Text("Total geral").font(.headline)
                Spacer()
                Text(FormatoCalculo.moeda(r.total)).font(.headline.monospacedDigit())
            }
            if let extenso = r.totalExtenso, !extenso.isEmpty {
                BotaoCopiar(texto: extenso, rotulo: "Copiar total por extenso")
            }
        } header: {
            Text("Resumo")
        } footer: {
            if let extenso = r.totalExtenso, !extenso.isEmpty {
                Text("\(extenso), atualizado até \(dataCalculo).")
            }
        }
    }

    private func linhaParcela(_ l: LinhaResultadoCalculo, numero: Int, rotuloJuros: String, dataCalculo: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .firstTextBaseline) {
                Text("\(numero). \(l.descricao)").font(.subheadline.weight(.semibold))
                Spacer()
                Text(FormatoCalculo.moeda(l.total)).font(.subheadline.weight(.semibold).monospacedDigit())
            }
            ParValorCalculo(rotulo: "Data", valor: FormatoCalculo.dia(l.data))
            ParValorCalculo(rotulo: "Valor original", valor: FormatoCalculo.numero(l.valor, casas: 2))
            ParValorCalculo(rotulo: "Valor corrigido", valor: FormatoCalculo.numero(l.valorCorrigido, casas: 2))
            ParValorCalculo(rotulo: rotuloJuros, valor: FormatoCalculo.numero(l.jurosValor, casas: 2))
            ParValorCalculo(rotulo: "Período dos juros",
                            valor: l.jurosDesde.map { "\(FormatoCalculo.dia($0)) a \(dataCalculo)" } ?? "sem juros")
        }
        .padding(.vertical, 2)
    }

    private func linhaResumo(_ rotulo: String, _ valor: Double, destaque: Bool = false) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Text(rotulo).font(destaque ? Font.subheadline.weight(.semibold) : Font.subheadline)
            Spacer()
            Text(FormatoCalculo.moeda(valor))
                .font(destaque ? Font.subheadline.weight(.semibold).monospacedDigit() : Font.subheadline.monospacedDigit())
        }
    }

    // MARK: índices

    private var secaoIndices: some View {
        Section {
            if let st = statusIndices ?? opcoes?.statusIndices {
                ForEach(st.series) { s in
                    NavigationLink {
                        TabelaIndiceCalculoView(serie: s.serie, nome: FormatoCalculo.nomeSerie(s))
                    } label: {
                        linhaSerie(s)
                    }
                }
            }
            Button {
                Task { await atualizarIndices() }
            } label: {
                HStack {
                    Label("Atualizar", systemImage: "arrow.clockwise").labelStyle(.titleAndIcon)
                    if atualizandoIndices {
                        Spacer()
                        ProgressView()
                    }
                }
            }
            .disabled(atualizandoIndices)
            .accessibilityIdentifier("calculoAtualizarIndices")
        } header: {
            Text("Índices oficiais")
        } footer: {
            Text(rodapeIndices)
        }
    }

    private var rodapeIndices: String {
        let st = statusIndices ?? opcoes?.statusIndices
        var texto = "Ainda não atualizados. "
        if let quando = st?.atualizadoEm, !quando.isEmpty {
            texto = "Atualizados \(Datas.instante(quando) ?? quando). "
        }
        return texto + "Atualização automática a cada 12 horas (BCB e IBGE)."
    }

    private func linhaSerie(_ s: SerieIndiceCalculo) -> some View {
        HStack(alignment: .firstTextBaseline) {
            VStack(alignment: .leading, spacing: 2) {
                Text(FormatoCalculo.nomeSerie(s)).font(.subheadline.weight(.semibold))
                Text(s.fonte ?? "sem dados").font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            if let fim = s.fim {
                VStack(alignment: .trailing, spacing: 2) {
                    Text(FormatoCalculo.competencia(fim) + ": " + valorSerie(s) + "%")
                        .font(.subheadline.monospacedDigit())
                    Text("\(s.meses) meses desde \(String((s.inicio ?? "").prefix(4)))")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            } else {
                Text("—").foregroundStyle(.secondary)
            }
        }
    }

    private func valorSerie(_ s: SerieIndiceCalculo) -> String {
        guard let v = s.ultimoValor else { return "–" }
        return FormatoCalculo.numero(v, casas: FormatoCalculo.casasSerie(s.serie))
    }

    // MARK: campos

    private func campoNumero(_ rotulo: String, texto: Binding<String>, exemplo: String) -> some View {
        LabeledContent(rotulo) {
            TextField(exemplo, text: texto)
                .keyboardType(.decimalPad)
                .multilineTextAlignment(.trailing)
                .monospacedDigit()
        }
    }

    /// Ligação por id (e não por posição): remover uma parcela não invalida as outras.
    private func parcela(_ id: UUID) -> Binding<ParcelaCalculo> {
        Binding(
            get: { form.parcelas.first(where: { $0.id == id }) ?? ParcelaCalculo() },
            set: { novo in
                if let i = form.parcelas.firstIndex(where: { $0.id == id }) { form.parcelas[i] = novo }
            })
    }

    private func abatimento(_ id: UUID) -> Binding<AbatimentoCalculo> {
        Binding(
            get: { form.abatimentos.first(where: { $0.id == id }) ?? AbatimentoCalculo() },
            set: { novo in
                if let i = form.abatimentos.firstIndex(where: { $0.id == id }) { form.abatimentos[i] = novo }
            })
    }

    // MARK: ações

    private func carregar() async {
        guard let api = app.api else { return }
        erroCarga = nil
        do {
            let o = try await api.calculoOpcoes()
            if opcoes == nil { form = FormularioCalculo.padrao(o) }
            opcoes = o
            statusIndices = o.statusIndices
        } catch {
            erroCarga = error.localizedDescription
        }
    }

    private func removerParcela(_ id: UUID) {
        form.parcelas.removeAll { $0.id == id }
        if form.parcelas.isEmpty { form.parcelas.append(ParcelaCalculo()) }
    }

    private func limpar() {
        form = FormularioCalculo.padrao(opcoes)
        resultado = nil
        arquivos = []
    }

    private func calcular(documento: Bool, proxy: ScrollViewProxy) async {
        guard let api = app.api, !ocupado else { return }
        fecharTeclado()
        let corpo: [String: Any]
        do {
            corpo = try form.corpo()
        } catch {
            aviso = error.localizedDescription
            return
        }
        if documento { gerandoDocumento = true } else { calculando = true }
        defer {
            calculando = false
            gerandoDocumento = false
        }
        do {
            if documento {
                let d = try await api.calculoDocumento(corpo)
                if let r = d.resultado { resultado = r }
                arquivos = d.arquivos
                if let pdf = d.arquivos.first(where: { $0.ehPDF }) {
                    pdfAberto = pdf
                    return
                }
                if d.arquivos.isEmpty { aviso = "O demonstrativo não foi gerado. Tente de novo." }
            } else {
                resultado = try await api.calculoCalcular(corpo)
                arquivos = []
            }
            try? await Task.sleep(for: .milliseconds(250))
            withAnimation { proxy.scrollTo("resultadoCalculo", anchor: .top) }
        } catch {
            aviso = error.localizedDescription
        }
    }

    private func atualizarIndices() async {
        guard let api = app.api, !atualizandoIndices else { return }
        atualizandoIndices = true
        defer { atualizandoIndices = false }
        do {
            try await api.calculoAtualizarIndices()
        } catch {
            aviso = error.localizedDescription
            return
        }
        aviso = "Atualizando os índices… A lista é relida em 30 segundos."
        // O servidor atualiza em segundo plano (BCB e IBGE); como a versão web, relê a situação depois de 30 s.
        try? await Task.sleep(for: .seconds(30))
        if let r = try? await api.calculoIndices(serie: "ipca15"), let st = r.status {
            statusIndices = st
        }
    }

    private func fecharTeclado() {
        UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
    }
}

// MARK: - Componentes

/// Data opcional: sem data, mostra "Definir"; com data, o seletor e o botão de limpar. Datas no fuso de Brasília.
private struct CampoDataCalculo: View {
    let rotulo: String
    @Binding var data: Date?

    var body: some View {
        if data != nil {
            HStack {
                DatePicker(rotulo, selection: Binding(get: { data ?? Date() }, set: { data = $0 }),
                           displayedComponents: .date)
                    .environment(\.timeZone, FormatoCalculo.fuso)
                Button {
                    data = nil
                } label: {
                    Image(systemName: "xmark.circle.fill").foregroundStyle(.secondary)
                }
                .buttonStyle(.borderless)
                .accessibilityLabel("Limpar \(rotulo)")
            }
        } else {
            LabeledContent(rotulo) {
                Button("Definir") { data = Date() }
                    .buttonStyle(.borderless)
            }
        }
    }
}

/// "Rótulo  valor" pequeno, numa linha, para as parcelas do resultado.
private struct ParValorCalculo: View {
    let rotulo: String
    let valor: String

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(rotulo).foregroundStyle(.secondary)
            Spacer(minLength: 8)
            Text(valor).monospacedDigit().multilineTextAlignment(.trailing)
        }
        .font(.caption)
    }
}

/// Rótulo em cima e texto longo embaixo (critérios do cálculo).
private struct LinhaTextoCalculo: View {
    let rotulo: String
    let valor: String

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(rotulo).font(.caption).foregroundStyle(.secondary)
            Text(valor).font(.subheadline).textSelection(.enabled)
        }
    }
}

/// Últimos 36 meses de uma série de índices (`GET /api/indices?serie=...`).
private struct TabelaIndiceCalculoView: View {
    @Environment(AppModel.self) private var app
    let serie: String
    let nome: String

    @State private var linhas: [LinhaIndiceCalculo] = []
    @State private var carregado = false
    @State private var erro: String?

    var body: some View {
        List {
            if let erro {
                Text(erro).foregroundStyle(.secondary)
            } else if !carregado {
                HStack {
                    Spacer()
                    ProgressView()
                    Spacer()
                }
            } else if linhas.isEmpty {
                Text("Sem dados. Atualize os índices.").foregroundStyle(.secondary)
            } else {
                Section {
                    ForEach(linhas) { l in
                        HStack(alignment: .firstTextBaseline) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(FormatoCalculo.competencia(l.competencia)).monospacedDigit()
                                if let fonte = l.fonte, !fonte.isEmpty {
                                    Text(fonte).font(.caption).foregroundStyle(.secondary)
                                }
                            }
                            Spacer()
                            Text(l.valor.map { FormatoCalculo.numero($0, casas: FormatoCalculo.casasSerie(serie)) + "%" } ?? "–")
                                .monospacedDigit()
                        }
                    }
                } header: {
                    Text("Últimos meses")
                }
            }
        }
        .navigationTitle(nome)
        .navigationBarTitleDisplayMode(.inline)
        .refreshable { await carregar() }
        .task { await carregar() }
    }

    private func carregar() async {
        guard let api = app.api else { return }
        do {
            let r = try await api.calculoIndices(serie: serie)
            linhas = r.tabela
            erro = nil
        } catch {
            erro = error.localizedDescription
        }
        carregado = true
    }
}
