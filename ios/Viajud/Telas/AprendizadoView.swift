import SwiftUI
import UIKit

// Tela Aprendizado: as regras do escritório que orientam a geração das próximas peças (como `paginaAprendizado` em
// web/app.js). A IA redige a regra a partir do pedido do usuário (app/aprendizado.py, `gerar`); aqui se ativa, desativa,
// edita, exclui e exporta.

// MARK: - Modelos

/// Regra cadastrada (`GET /api/regras`, tabela `regras` com o nome do autor).
struct RegraAprendizado: Decodable, Identifiable, Hashable {
    let id: Int
    var texto: String
    var escopo: String
    var ativo: Bool
    var origem: String?
    var autor: String?
    var criadoEm: String?

    enum CodingKeys: String, CodingKey { case id, texto, escopo, ativo, origem, autor, criadoEm }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(Int.self, forKey: .id)
        texto = c.texto(.texto) ?? ""
        let e = (c.texto(.escopo) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        escopo = e.isEmpty ? "Geral" : e
        ativo = c.booleano(.ativo)
        origem = c.texto(.origem)
        autor = c.texto(.autor)
        criadoEm = c.texto(.criadoEm)
    }

    /// Origem, autor e data, como na versão web.
    var meta: String {
        [origem, autor, Datas.instante(criadoEm)]
            .compactMap { $0 }
            .filter { !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
            .joined(separator: " · ")
    }
}

/// `GET /api/regras`: `{"regras": [...], "escopos": [...]}`.
struct RespostaRegrasAprendizado: Decodable {
    var regras: [RegraAprendizado]
    var escopos: [String]

    enum CodingKeys: String, CodingKey { case regras, escopos }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        regras = c.lista(.regras)
        escopos = c.textos(.escopos)
    }
}

/// `POST /api/regras`: `{"ok": true, "regras": [{id, texto, escopo}], "substituidas": [id], "resumo": "..."}`.
struct RegrasGeradasAprendizado: Decodable {
    var regras: [RegraAprendizado]
    var substituidas: [Int]
    var resumo: String

    enum CodingKeys: String, CodingKey { case regras, substituidas, resumo }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        regras = c.lista(.regras)
        substituidas = c.lista(.substituidas)
        resumo = c.texto(.resumo) ?? ""
    }

    /// Aviso depois de gerar: quantas regras a IA cadastrou, quantas substituiu e o resumo dela.
    var aviso: String {
        let n = regras.count
        let k = substituidas.count
        var texto = n == 1 ? "Regra gerada e cadastrada." : "\(n) regras geradas e cadastradas."
        if k > 0 {
            texto += k == 1 ? " 1 regra anterior desativada." : " \(k) regras anteriores desativadas."
        }
        let r = resumo.trimmingCharacters(in: .whitespacesAndNewlines)
        if !r.isEmpty { texto += " " + r }
        return texto
    }
}

// MARK: - API

extension APIClient {
    func regrasAprendizado() async throws -> RespostaRegrasAprendizado {
        try await get("/api/regras")
    }

    /// A IA interpreta o pedido, redige a regra e escolhe o escopo. Chamada demorada (uma consulta à IA, até 10 min).
    func gerarRegraAprendizado(texto: String) async throws -> RegrasGeradasAprendizado {
        try await enviar("POST", "/api/regras", corpo: ["texto": texto], tempoLimite: 600)
    }

    func ativarRegraAprendizado(_ id: Int, ativo: Bool) async throws {
        let _: RespostaOK = try await enviar("PATCH", "/api/regras/\(id)", corpo: ["ativo": ativo])
    }

    /// Troca o texto da regra (o escopo continua o mesmo).
    func editarRegraAprendizado(_ id: Int, texto: String) async throws {
        let _: RespostaOK = try await enviar("PATCH", "/api/regras/\(id)", corpo: ["texto": texto])
    }

    func excluirRegraAprendizado(_ id: Int) async throws {
        let _: RespostaOK = try await enviar("DELETE", "/api/regras/\(id)", corpo: [:])
    }

    /// As regras ativas em Markdown (`GET /api/regras/exportar`), para baixar com `baixar(_:)`.
    func urlExportarRegrasAprendizado() -> URL {
        base.appendingPathComponent("api").appendingPathComponent("regras").appendingPathComponent("exportar")
    }
}

// MARK: - Tela

struct AprendizadoView: View {
    @Environment(AppModel.self) private var app

    @State private var regras: [RegraAprendizado] = []
    @State private var carregado = false
    @State private var erroCarga: String?
    @State private var novaRegra = ""
    @State private var gerandoDesde: Date?
    @State private var novas: Set<Int> = []
    @State private var aviso: String?
    @State private var paraExcluir: RegraAprendizado?
    @State private var emEdicao: RegraAprendizado?

    private var ativas: Int { regras.filter { $0.ativo }.count }

    private var podeGerar: Bool {
        gerandoDesde == nil && novaRegra.trimmingCharacters(in: .whitespacesAndNewlines).count >= 5
    }

    var body: some View {
        List {
            secaoNovaRegra
            secaoRegras
        }
        .navigationTitle("Aprendizado")
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                if let api = app.api {
                    NavigationLink {
                        ArquivoView(titulo: "Regras (.md)", nome: "regras-viajud.md",
                                    endereco: api.urlExportarRegrasAprendizado())
                    } label: {
                        Label("Exportar (.md)", systemImage: "square.and.arrow.up")
                    }
                    .accessibilityIdentifier("aprendizadoExportar")
                }
            }
        }
        .scrollDismissesKeyboard(.interactively)
        .refreshable { await carregar() }
        .task { await carregar() }
        .alert("Viajud", isPresented: Binding(get: { aviso != nil }, set: { if !$0 { aviso = nil } })) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(aviso ?? "")
        }
        .confirmationDialog("Excluir esta regra?",
                            isPresented: Binding(get: { paraExcluir != nil }, set: { if !$0 { paraExcluir = nil } }),
                            titleVisibility: .visible, presenting: paraExcluir) { regra in
            Button("Excluir regra", role: .destructive) {
                Task { await excluir(regra) }
            }
            .accessibilityIdentifier("aprendizadoConfirmarExclusao")
        }
        .sheet(item: $emEdicao) { regra in
            EdicaoRegraAprendizadoView(regra: regra) { texto in
                try await salvarTexto(regra, texto)
            }
        }
    }

    // MARK: seções

    private var secaoNovaRegra: some View {
        Section {
            TextField("Ex.: nos pedidos de penhora, pedir primeiro o SISBAJUD na modalidade teimosinha por 30 dias.",
                      text: $novaRegra, axis: .vertical)
                .lineLimit(4...10)
                .disabled(gerandoDesde != nil)
                .accessibilityIdentifier("aprendizadoTexto")
            Button {
                gerar()
            } label: {
                HStack {
                    Spacer()
                    if gerandoDesde != nil {
                        ProgressView().tint(.white)
                    } else {
                        Label("Gerar nova regra", systemImage: "text.badge.plus").labelStyle(.titleAndIcon)
                    }
                    Spacer()
                }
            }
            .buttonStyle(.borderedProminent)
            .disabled(!podeGerar)
            .listRowInsets(EdgeInsets(top: 8, leading: 16, bottom: 8, trailing: 16))
            .accessibilityIdentifier("aprendizadoGerar")
            if let inicio = gerandoDesde {
                TimelineView(.periodic(from: inicio, by: 1)) { contexto in
                    let s = max(0, Int(contexto.date.timeIntervalSince(inicio)))
                    HStack(alignment: .firstTextBaseline, spacing: 8) {
                        Text("A IA está redigindo a regra. Isso pode levar alguns minutos…")
                        Spacer(minLength: 4)
                        Text(String(format: "%ld:%02ld", s / 60, s % 60)).monospacedDigit()
                    }
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                }
                .accessibilityIdentifier("aprendizadoProgresso")
            }
        } header: {
            Text("Nova regra")
        } footer: {
            Text("Descreva a regra com as suas palavras. A IA interpreta o pedido, confere com as instruções e as regras que já conhece, redige o texto completo e detalhado e escolhe o escopo. Só o texto redigido por ela é cadastrado.")
        }
    }

    private var secaoRegras: some View {
        Section {
            if let erroCarga, regras.isEmpty {
                VStack(alignment: .leading, spacing: 8) {
                    Text(erroCarga).font(.callout).foregroundStyle(.secondary)
                    Button("Tentar de novo") { Task { await carregar() } }
                }
            } else if !carregado {
                HStack(spacing: 8) {
                    ProgressView()
                    Text("Carregando as regras…").foregroundStyle(.secondary)
                }
            } else if regras.isEmpty {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Nenhuma regra cadastrada").font(.subheadline.weight(.semibold))
                    Text("Gere uma regra acima ou marque “Usar também nas próximas peças” ao ajustar uma peça.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
                .padding(.vertical, 4)
            } else {
                ForEach(regras) { regra in
                    linha(regra)
                }
            }
        } header: {
            HStack {
                Text("Regras cadastradas")
                Spacer()
                if carregado {
                    Text("\(ativas) \(ativas == 1 ? "ativa" : "ativas") de \(regras.count)")
                        .textCase(nil)
                        .accessibilityIdentifier("aprendizadoContagem")
                }
            }
        } footer: {
            if carregado && !regras.isEmpty {
                Text("Deslize a regra para a esquerda para editar ou excluir. A exportação traz só as regras ativas.")
            }
        }
    }

    private func linha(_ regra: RegraAprendizado) -> some View {
        Toggle(isOn: Binding(get: { regra.ativo }, set: { novo in Task { await alterarAtivo(regra.id, novo) } })) {
            VStack(alignment: .leading, spacing: 4) {
                Text(regra.escopo)
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(Color.accentColor)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(Color.accentColor.opacity(0.12), in: Capsule())
                Text(regra.texto)
                    .font(.subheadline)
                    .foregroundStyle(regra.ativo ? Color.primary : Color.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                let meta = regra.meta
                if !meta.isEmpty {
                    Text(meta).font(.caption2).foregroundStyle(.secondary)
                }
            }
            .padding(.vertical, 2)
        }
        .accessibilityIdentifier("regra-\(regra.id)")
        .listRowBackground(novas.contains(regra.id) ? Color.accentColor.opacity(0.10) : nil)
        .swipeActions(edge: .trailing, allowsFullSwipe: false) {
            Button {
                paraExcluir = regra
            } label: {
                Label("Excluir", systemImage: "trash")
            }
            .tint(.red)
            Button {
                emEdicao = regra
            } label: {
                Label("Editar", systemImage: "pencil")
            }
            .tint(.blue)
        }
        .contextMenu {
            Button {
                emEdicao = regra
            } label: {
                Label("Editar", systemImage: "pencil")
            }
            Button {
                UIPasteboard.general.string = regra.texto
            } label: {
                Label("Copiar texto", systemImage: "doc.on.doc")
            }
            Button(role: .destructive) {
                paraExcluir = regra
            } label: {
                Label("Excluir", systemImage: "trash")
            }
        }
    }

    // MARK: ações

    private func carregar() async {
        guard let api = app.api else { return }
        do {
            let r = try await api.regrasAprendizado()
            regras = r.regras
            erroCarga = nil
            carregado = true
        } catch {
            erroCarga = error.localizedDescription
            if !regras.isEmpty { aviso = error.localizedDescription }
            carregado = !regras.isEmpty
        }
    }

    /// Não fica preso à tela: a geração continua mesmo se o usuário sair dela.
    private func gerar() {
        let texto = novaRegra.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let api = app.api, gerandoDesde == nil, texto.count >= 5 else { return }
        UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
        gerandoDesde = Date()
        Task {
            do {
                let r = try await api.gerarRegraAprendizado(texto: texto)
                novaRegra = ""
                novas = Set(r.regras.map { $0.id })
                gerandoDesde = nil
                aviso = r.aviso
                await carregar()
            } catch {
                gerandoDesde = nil
                aviso = error.localizedDescription
            }
        }
    }

    private func alterarAtivo(_ id: Int, _ ativo: Bool) async {
        guard let api = app.api else { return }
        if let i = regras.firstIndex(where: { $0.id == id }) { regras[i].ativo = ativo }
        do {
            try await api.ativarRegraAprendizado(id, ativo: ativo)
        } catch {
            if let i = regras.firstIndex(where: { $0.id == id }) { regras[i].ativo = !ativo }
            aviso = error.localizedDescription
        }
        await carregar()
    }

    private func excluir(_ regra: RegraAprendizado) async {
        guard let api = app.api else { return }
        do {
            try await api.excluirRegraAprendizado(regra.id)
            regras.removeAll { $0.id == regra.id }
        } catch {
            aviso = error.localizedDescription
        }
        await carregar()
    }

    /// O erro volta para a folha de edição, que o mostra (o alerta desta tela fica escondido atrás dela).
    private func salvarTexto(_ regra: RegraAprendizado, _ texto: String) async throws {
        guard let api = app.api else { return }
        try await api.editarRegraAprendizado(regra.id, texto: texto)
        if let i = regras.firstIndex(where: { $0.id == regra.id }) { regras[i].texto = texto }
        await carregar()
    }
}

// MARK: - Edição do texto

private struct EdicaoRegraAprendizadoView: View {
    @Environment(\.dismiss) private var fechar
    let regra: RegraAprendizado
    let salvar: (String) async throws -> Void

    @State private var texto: String
    @State private var salvando = false
    @State private var erro: String?

    init(regra: RegraAprendizado, salvar: @escaping (String) async throws -> Void) {
        self.regra = regra
        self.salvar = salvar
        _texto = State(initialValue: regra.texto)
    }

    private var podeSalvar: Bool {
        !salvando && texto.trimmingCharacters(in: .whitespacesAndNewlines).count >= 5
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextEditor(text: $texto)
                        .frame(minHeight: 220)
                        .accessibilityIdentifier("aprendizadoTextoEdicao")
                } header: {
                    Text(regra.escopo)
                } footer: {
                    VStack(alignment: .leading, spacing: 6) {
                        Text("O escopo continua o mesmo. Para outro assunto, gere uma nova regra.")
                        if let erro {
                            Label(erro, systemImage: "xmark.octagon.fill").labelStyle(.titleAndIcon).foregroundStyle(.red)
                        }
                    }
                }
            }
            .navigationTitle("Editar regra")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancelar") { fechar() }.disabled(salvando)
                }
                ToolbarItem(placement: .confirmationAction) {
                    if salvando {
                        ProgressView()
                    } else {
                        Button("Salvar") {
                            let t = texto.trimmingCharacters(in: .whitespacesAndNewlines)
                            salvando = true
                            erro = nil
                            Task {
                                do {
                                    try await salvar(t)
                                    salvando = false
                                    fechar()
                                } catch {
                                    salvando = false
                                    self.erro = error.localizedDescription
                                }
                            }
                        }
                        .disabled(!podeSalvar)
                        .accessibilityIdentifier("aprendizadoSalvarEdicao")
                    }
                }
            }
            .interactiveDismissDisabled(salvando)
        }
    }
}
