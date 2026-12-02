import SwiftUI

@MainActor
@Observable
final class FilaModelo {
    var sistema = "todas"
    var itens: [Processo] = []
    var listas: [String: EstadoLista] = [:]
    var eu: Usuario?
    var carregou = false
    var erro: String?
    var aviso: String?

    var algumEmAndamento: Bool {
        itens.contains(where: Situacao.emAndamento) || listas.values.contains(where: \.atualizando)
    }

    /// Sistemas com processos na lista, para o seletor (Projudi e eproc do TJPR sempre aparecem).
    var sistemasDisponiveis: [(id: String, nome: String)] {
        Sistemas.nomes.filter { s in
            s.id == "projudi" || s.id == "eproc" || (listas[s.id]?.total ?? 0) > 0 || listas[s.id]?.atualizadoEm != nil
        }
    }

    func carregar(_ api: APIClient) async {
        do {
            let r = try await api.fila(sistema: sistema)
            itens = r.itens
            listas = r.listas
            eu = r.eu
            erro = nil
        } catch {
            if !Task.isCancelled { erro = error.localizedDescription }
        }
        carregou = true
    }

    func visiveis(filtro: Filtro, busca: String) -> [Processo] {
        itens
            .filter { filtro.aceita($0, eu: eu?.id) && Busca.aceita($0, termo: busca) }
            .sorted { (Situacao.posicao($0), $0.id) < (Situacao.posicao($1), $1.id) }
    }

    func contagem(_ filtro: Filtro) -> Int {
        itens.filter { filtro.aceita($0, eu: eu?.id) }.count
    }

    /// Linha de estado: quando a lista foi lida no tribunal e se está sendo lida agora.
    var linhaEstado: String {
        let alvo = sistema == "todas" ? Array(listas.keys) : [sistema]
        let estados = alvo.compactMap { listas[$0] }
        if estados.contains(where: \.atualizando) { return "Lendo a lista no tribunal…" }
        let datas = estados.compactMap(\.atualizadoEm).sorted()
        guard let ultima = datas.last, let texto = Datas.instante(ultima) else { return "Lista ainda não lida no tribunal." }
        return "Lista lida \(texto)"
    }

    var avisosListas: [String] {
        let alvo = sistema == "todas" ? Array(listas.keys).sorted() : [sistema]
        return alvo.flatMap { s in
            (listas[s]?.mensagem == "erro" ? listas[s]?.avisos ?? [] : []).map { "\(Sistemas.curto(s)): \($0)" }
        }
    }
}

struct FilaView: View {
    @Environment(AppModel.self) private var app
    @State private var modelo = FilaModelo()
    @State private var filtro: Filtro = .todas
    @State private var busca = ""
    @State private var selecao = Set<Int>()
    @State private var editando = false
    @State private var enviando = false

    var body: some View {
        let lista = modelo.visiveis(filtro: filtro, busca: busca)
        List {
            Section {
                filtros
                    .listRowInsets(EdgeInsets(top: 4, leading: 0, bottom: 4, trailing: 0))
                    .listRowBackground(Color.clear)
                    .listRowSeparator(.hidden)
                Text(modelo.linhaEstado)
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .listRowBackground(Color.clear)
                    .listRowSeparator(.hidden)
                    .accessibilityIdentifier("estadoLista")
                ForEach(modelo.avisosListas, id: \.self) { a in
                    Label(a, systemImage: "exclamationmark.triangle.fill")
                        .font(.footnote)
                        .foregroundStyle(.orange)
                }
                if let erro = modelo.erro {
                    Label(erro, systemImage: "wifi.exclamationmark")
                        .font(.footnote)
                        .foregroundStyle(.red)
                }
            }

            Section {
                ForEach(lista) { p in
                    if editando {
                        Button {
                            if selecao.contains(p.id) { selecao.remove(p.id) } else { selecao.insert(p.id) }
                        } label: {
                            HStack(spacing: 12) {
                                Image(systemName: selecao.contains(p.id) ? "checkmark.circle.fill" : "circle")
                                    .font(.title3)
                                    .foregroundStyle(selecao.contains(p.id) ? Color.accentColor : Color.secondary)
                                LinhaProcesso(processo: p, eu: modelo.eu?.id)
                            }
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("selecionar-\(p.numero)")
                        .accessibilityAddTraits(selecao.contains(p.id) ? .isSelected : [])
                    } else {
                        NavigationLink(value: p.id) {
                            LinhaProcesso(processo: p, eu: modelo.eu?.id)
                        }
                        .accessibilityIdentifier("processo-\(p.numero)")
                        .swipeActions(edge: .trailing) { acoesDeslize(p) }
                        .contextMenu { acoesMenu(p) }
                    }
                }
            }
        }
        .listStyle(.insetGrouped)
        .overlay {
            if modelo.carregou && lista.isEmpty {
                ContentUnavailableView(
                    busca.isEmpty ? "Nenhuma intimação" : "Nada encontrado",
                    systemImage: busca.isEmpty ? "tray" : "magnifyingglass",
                    description: Text(busca.isEmpty ? "A lista reproduz a do tribunal. Puxe para atualizar." : "Confira o número ou o nome pesquisado.")
                )
            } else if !modelo.carregou {
                ProgressView()
            }
        }
        .searchable(text: $busca, prompt: "Número, parte ou providência")
        .navigationTitle(modelo.sistema == "todas" ? "Intimações" : Sistemas.curto(modelo.sistema))
        .navigationDestination(for: Int.self) { id in ProcessoView(id: id) }
        .toolbar { barra }
        .safeAreaInset(edge: .bottom) { barraLote }
        .refreshable { if let api = app.api { await modelo.carregar(api) } }
        .task(id: modelo.sistema) { await acompanhar() }
        .alert("Viajud", isPresented: Binding(get: { modelo.aviso != nil }, set: { if !$0 { modelo.aviso = nil } })) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(modelo.aviso ?? "")
        }
        .accessibilityIdentifier("listaFila")
    }

    private var filtros: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach(Filtro.allCases) { f in
                    let n = modelo.contagem(f)
                    if f == .todas || f == filtro || n > 0 {
                        Button {
                            filtro = f
                        } label: {
                            Text("\(f.titulo) \(n)")
                                .font(.subheadline.weight(f == filtro ? .semibold : .regular))
                                .padding(.horizontal, 12)
                                .padding(.vertical, 6)
                                .foregroundStyle(f == filtro ? Color.white : Color.primary)
                                .background(f == filtro ? Color.accentColor : Color(.secondarySystemFill), in: Capsule())
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("filtro-\(f.rawValue)")
                        .accessibilityAddTraits(f == filtro ? .isSelected : [])
                    }
                }
            }
            .padding(.horizontal, 16)
        }
    }

    @ToolbarContentBuilder
    private var barra: some ToolbarContent {
        ToolbarItem(placement: .topBarLeading) {
            Menu {
                Picker("Sistema", selection: $modelo.sistema) {
                    Text("Todas").tag("todas")
                    ForEach(modelo.sistemasDisponiveis, id: \.id) { s in
                        Text(s.nome).tag(s.id)
                    }
                }
            } label: {
                Label("Sistema", systemImage: "line.3.horizontal.decrease.circle")
            }
            .accessibilityIdentifier("menuSistema")
        }
        ToolbarItemGroup(placement: .topBarTrailing) {
            Button {
                Task { await atualizarNoTribunal() }
            } label: {
                Label("Atualizar lista no tribunal", systemImage: "arrow.clockwise")
            }
            .disabled(modelo.listas.values.contains(where: \.atualizando))
            .accessibilityIdentifier("botaoAtualizarTribunal")
            Button(editando ? "OK" : "Selecionar") {
                editando.toggle()
                selecao.removeAll()
            }
            .accessibilityIdentifier("botaoSelecionar")
        }
    }

    @ViewBuilder
    private var barraLote: some View {
        if editando {
            HStack {
                Button("Só baixar os autos") { Task { await processar(Array(selecao), modo: "coletar") } }
                Spacer()
                Text(selecao.isEmpty ? "Nenhum" : "\(selecao.count) selecionado(s)")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                Spacer()
                Button("Gerar peças") { Task { await processar(Array(selecao), modo: "gerar") } }
                    .bold()
                    .accessibilityIdentifier("botaoGerarLote")
            }
            .disabled(selecao.isEmpty || enviando)
            .padding()
            .background(.bar)
        }
    }

    @ViewBuilder
    private func acoesDeslize(_ p: Processo) -> some View {
        if podeGerar(p) {
            Button {
                Task { await processar([p.id], modo: "gerar") }
            } label: {
                Label(p.versao > 0 ? "Gerar de novo" : "Gerar peça", systemImage: "wand.and.stars")
            }
            .tint(.accentColor)
        }
        cadeado(p)
    }

    @ViewBuilder
    private func acoesMenu(_ p: Processo) -> some View {
        if podeGerar(p) {
            Button {
                Task { await processar([p.id], modo: "gerar") }
            } label: {
                Label(p.versao > 0 ? "Gerar de novo" : "Gerar peça", systemImage: "wand.and.stars")
            }
            Button {
                Task { await processar([p.id], modo: "coletar") }
            } label: {
                Label("Só baixar os autos", systemImage: "arrow.down.doc")
            }
        }
        cadeado(p)
        BotaoCopiar(texto: p.numero, rotulo: "Copiar número")
    }

    @ViewBuilder
    private func cadeado(_ p: Processo) -> some View {
        if !Situacao.emAndamento(p) {
            if p.bloqueadoPor == modelo.eu?.id, p.bloqueadoPor != nil {
                Button {
                    Task { await responsavel(p, assumir: false) }
                } label: {
                    Label("Liberar para a equipe", systemImage: "lock.open")
                }
                .tint(.gray)
            } else if p.bloqueadoPor == nil || modelo.eu?.admin == true {
                Button {
                    Task { await responsavel(p, assumir: true) }
                } label: {
                    Label("Ficar com o processo", systemImage: "lock")
                }
                .tint(.orange)
            }
        }
    }

    private func podeGerar(_ p: Processo) -> Bool {
        !p.somenteLista && !Situacao.emAndamento(p) && (p.bloqueadoPor == nil || p.bloqueadoPor == modelo.eu?.id)
    }

    /// Recarrega a lista enquanto a tela está aberta: a cada 4 s com algo em andamento, senão a cada 30 s.
    private func acompanhar() async {
        guard let api = app.api else { return }
        if modelo.itens.isEmpty {
            try? await api.atualizarFilaAutomatica()
        }
        while !Task.isCancelled {
            await modelo.carregar(api)
            try? await Task.sleep(for: .seconds(modelo.algumEmAndamento ? 4 : 30))
        }
    }

    private func atualizarNoTribunal() async {
        guard let api = app.api else { return }
        do {
            try await api.atualizarFila(sistemas: modelo.sistema == "todas" ? nil : [modelo.sistema])
            await modelo.carregar(api)
        } catch {
            modelo.aviso = error.localizedDescription
        }
    }

    private func processar(_ ids: [Int], modo: String) async {
        guard let api = app.api, !ids.isEmpty else { return }
        enviando = true
        defer { enviando = false }
        do {
            let r = try await api.processar(ids: ids, modo: modo)
            if !r.bloqueados.isEmpty || !r.ignorados.isEmpty { modelo.aviso = r.resumo }
            editando = false
            selecao.removeAll()
            await modelo.carregar(api)
        } catch {
            modelo.aviso = error.localizedDescription
        }
    }

    private func responsavel(_ p: Processo, assumir: Bool) async {
        guard let api = app.api else { return }
        do {
            if assumir {
                try await api.assumir(p.id, responsavelEsperado: p.bloqueadoPor)
            } else {
                try await api.liberar(p.id, responsavelEsperado: p.bloqueadoPor)
            }
            await modelo.carregar(api)
        } catch {
            modelo.aviso = error.localizedDescription
        }
    }
}

struct LinhaProcesso: View {
    let processo: Processo
    let eu: Int?

    var body: some View {
        let p = processo
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline) {
                Text(p.numero)
                    .font(.subheadline.monospacedDigit().weight(.semibold))
                    .lineLimit(1)
                    .minimumScaleFactor(0.8)
                Spacer(minLength: 4)
                SeloSituacao(estado: Situacao.estado(p))
            }
            // Como na web: a classe (no Projudi sem autos baixados, a parte) e o juízo por extenso com a UF.
            let classe = p.classeExibida
            if !classe.isEmpty {
                Text(classe).font(.subheadline).lineLimit(2)
            } else if let partes = p.partes {
                Text(Formatacao.capitalizar(partes)).font(.subheadline).lineLimit(2)
            }
            let juizo = p.juizoExibido
            if !juizo.isEmpty {
                Text(juizo).font(.footnote).foregroundStyle(.secondary).lineLimit(2)
            }
            if let providencia = p.resumo?.providencia, !providencia.isEmpty {
                Text(providencia).font(.footnote).foregroundStyle(.secondary).lineLimit(2)
            } else if let evento = p.intimacoes.first?.evento {
                Text(evento).font(.footnote).foregroundStyle(.secondary).lineLimit(2)
            }
            HStack(spacing: 10) {
                Text(Sistemas.curto(p.sistema))
                if let termo = p.resumo?.termo, !termo.isEmpty {
                    Label("Prazo \(termo)", systemImage: "calendar")
                } else if let ciencia = Datas.dia(p.intimacoes.first?.ultimoDiaCiencia) {
                    Label("Ciência até \(ciencia)", systemImage: "calendar")
                }
                if p.intimacoes.count > 1 {
                    Label("\(p.intimacoes.count)", systemImage: "bell")
                }
                Spacer(minLength: 0)
                if let nome = p.bloqueadoNome {
                    Label(p.bloqueadoPor == eu ? "Com você" : nome, systemImage: "lock.fill")
                        .foregroundStyle(p.bloqueadoPor == eu ? Color.accentColor : Color.orange)
                        .accessibilityIdentifier("responsavel")
                }
            }
            .font(.caption)
            .foregroundStyle(.secondary)
            .labelStyle(.titleAndIcon)
            if p.prazoCorrendo {
                Label("Prazo correndo: a intimação foi aberta e o protocolo não terminou.", systemImage: "exclamationmark.triangle.fill")
                    .font(.caption)
                    .foregroundStyle(.orange)
            }
        }
        .padding(.vertical, 2)
    }
}
