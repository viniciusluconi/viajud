import SwiftUI
import UniformTypeIdentifiers

/// Protocolo pelo app, com a mesma conferência da versão web. O servidor assina os PDFs (Projudi, com o certificado da
/// equipe) ou envia pela conta do advogado (eproc); o app só confere os dados e põe o pedido na fila.
struct ProtocoloView: View {
    let processo: Processo
    /// Recebe o aviso para a página do processo depois que o pedido entrou na fila.
    let concluir: (String) -> Void

    var body: some View {
        NavigationStack {
            if Sistemas.ehEproc(processo.sistema) {
                ProtocoloEprocView(processo: processo, concluir: concluir)
            } else {
                ProtocoloProjudiView(processo: processo, concluir: concluir)
            }
        }
    }
}

/// Situação da carga das telas de protocolo.
private enum Carga: Equatable {
    case carregando(String)
    case recusado(String)
    case pronto
}

private struct TelaCarregando: View {
    let texto: String

    var body: some View {
        VStack(spacing: 12) {
            ProgressView()
            Text(texto).font(.callout).foregroundStyle(.secondary).multilineTextAlignment(.center)
        }
        .padding()
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

private struct TelaRecusada: View {
    let numero: String
    let motivo: String

    var body: some View {
        ContentUnavailableView {
            Label("Fora do envio", systemImage: "exclamationmark.triangle")
        } description: {
            Text(numero).font(.callout.monospacedDigit())
            Text(motivo)
        }
    }
}

private struct LinhaArquivo: View {
    @Environment(AppModel.self) private var app
    let nome: String
    let caminho: String?

    var body: some View {
        if let caminho, let api = app.api {
            NavigationLink {
                ArquivoView(titulo: nome, nome: nome, endereco: api.urlArquivo(caminho))
            } label: {
                Label(nome, systemImage: "doc.richtext").labelStyle(.titleAndIcon)
            }
        } else {
            Label(nome, systemImage: "paperclip").labelStyle(.titleAndIcon)
        }
    }
}

// MARK: - Projudi

struct ProtocoloProjudiView: View {
    @Environment(AppModel.self) private var app
    @Environment(\.dismiss) private var fechar
    @Environment(\.openURL) private var abrirURL
    let processo: Processo
    let concluir: (String) -> Void

    @State private var carga: Carga = .carregando("Conferindo o processo…")
    @State private var item: PreviaProjudi.Item?
    @State private var certificado: CertificadoEquipe?
    @State private var catalogo: CatalogoProjudi?
    @State private var tipo = ""
    @State private var urgente = false
    @State private var anexos: [AnexoProjudi] = []
    @State private var importando = false
    @State private var enviando = false
    @State private var erro: String?

    var body: some View {
        Group {
            switch carga {
            case let .carregando(texto): TelaCarregando(texto: texto)
            case let .recusado(motivo): TelaRecusada(numero: processo.numero, motivo: motivo)
            case .pronto:
                if let item, let catalogo { formulario(item, catalogo) }
            }
        }
        .fileImporter(isPresented: $importando, allowedContentTypes: [.pdf], allowsMultipleSelection: true) { r in
            switch r {
            case let .success(urls): Task { await anexar(urls) }
            case let .failure(e): erro = e.localizedDescription
            }
        }
        .navigationTitle("Assinar e protocolar")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .cancellationAction) { Button("Cancelar") { fechar() }.disabled(enviando) }
        }
        .interactiveDismissDisabled(enviando)
        .task { await carregar() }
    }

    private func formulario(_ item: PreviaProjudi.Item, _ catalogo: CatalogoProjudi) -> some View {
        Form {
            Section {
                Text(item.numero ?? processo.numero).font(.headline.monospacedDigit())
                Text("Versão \(item.versao) · \(item.intimacoes) \(item.intimacoes == 1 ? "intimação" : "intimações")")
                    .font(.subheadline).foregroundStyle(.secondary)
                ForEach(item.arquivos) { LinhaArquivo(nome: $0.nome, caminho: $0.caminho) }
            } header: {
                Text("Peça para protocolo")
            }

            Section {
                if let certificado {
                    LabeledContent("Certificado da equipe", value: certificado.titular)
                } else {
                    Label("Para protocolar, o administrador precisa cadastrar o certificado digital da equipe na versão web, em Configurações › Projudi.",
                          systemImage: "exclamationmark.triangle.fill")
                        .labelStyle(.titleAndIcon)
                        .foregroundStyle(.orange)
                    if let servidor = app.servidor {
                        Button {
                            abrirURL(Servidor.web(servidor, fragmento: "configuracoes/projudi"))
                        } label: {
                            Label("Abrir Configurações na versão web", systemImage: "safari").labelStyle(.titleAndIcon)
                        }
                    }
                }
            } header: {
                Text("Assinatura")
            }

            Section {
                Picker("Tipo de documento", selection: $tipo) {
                    Text("Selecione o movimento").tag("")
                    ForEach(catalogo.movimentos) { m in Text(m.nome).tag(m.codigo) }
                }
                .pickerStyle(.navigationLink)
                .accessibilityIdentifier("tipoMovimento")
                Toggle(isOn: $urgente) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Pedido de urgência?")
                        Text("Envolve pedido de tutela, liminar, arrestos etc.").font(.caption).foregroundStyle(.secondary)
                    }
                }
            } header: {
                Text("Movimento")
            } footer: {
                VStack(alignment: .leading, spacing: 6) {
                    Text(catalogo.movimentos.contains(where: { $0.codigo == catalogo.sugestao })
                         ? "Sugestão da IA pré-selecionada. Confira antes de enviar."
                         : "Sem sugestão da IA. Escolha o movimento no catálogo do Projudi.")
                    if catalogo.semCiencia {
                        Text("Intimação ainda sem ciência: o envio registra a ciência no Projudi ao cumprir o prazo.")
                            .foregroundStyle(.orange)
                    }
                }
            }

            Section {
                ForEach($anexos) { $a in
                    VStack(alignment: .leading, spacing: 8) {
                        HStack(spacing: 8) {
                            Label(a.nome, systemImage: "paperclip").labelStyle(.titleAndIcon).lineLimit(1)
                            Text("Outros").font(.caption.weight(.medium)).padding(.horizontal, 6).padding(.vertical, 2)
                                .background(Color.orange.opacity(0.15), in: Capsule()).foregroundStyle(.orange)
                            Spacer()
                            if a.token == nil { ProgressView().controlSize(.small) }
                            Button(role: .destructive) {
                                anexos.removeAll { $0.id == a.id }
                            } label: {
                                Label("Remover", systemImage: "trash").labelStyle(.iconOnly)
                            }
                            .buttonStyle(.borderless)
                        }
                        TextField("Descrição do documento", text: $a.descricao)
                            .textFieldStyle(.roundedBorder)
                            .accessibilityIdentifier("descricaoAnexo")
                            .onChange(of: a.descricao) { _, novo in
                                if novo.count > 120 { a.descricao = String(novo.prefix(120)) }
                            }
                    }
                    .padding(.vertical, 4)
                }
                Button {
                    importando = true
                } label: {
                    Label("Adicionar outros documentos (PDF)", systemImage: "doc.badge.plus").labelStyle(.titleAndIcon)
                }
                .accessibilityIdentifier("adicionarAnexoProjudi")
            } header: {
                Text("Outros documentos")
            } footer: {
                Text("Seguem junto com a petição, assinados com o certificado da equipe, com o tipo “Outros” e a descrição digitada (que também dá o nome ao arquivo no Projudi).")
            }

            Section {
                Button {
                    Task { await enviar(item, catalogo) }
                } label: {
                    HStack {
                        Spacer()
                        if enviando { ProgressView().tint(.white) } else {
                            Label("Assinar e protocolar", systemImage: "signature").labelStyle(.titleAndIcon)
                        }
                        Spacer()
                    }
                }
                .buttonStyle(.borderedProminent)
                .disabled(enviando || tipo.isEmpty || certificado == nil || !anexos.allSatisfy(\.pronto))
                .listRowInsets(EdgeInsets(top: 8, leading: 16, bottom: 8, trailing: 16))
                .accessibilityIdentifier("confirmarProtocolo")
                if let erro {
                    Label(erro, systemImage: "xmark.octagon.fill").labelStyle(.titleAndIcon)
                        .font(.footnote).foregroundStyle(.red)
                }
            } footer: {
                Text("Ao confirmar, você autoriza assinar os PDFs com o certificado da equipe e cumprir as intimações da mesma peça com o movimento escolhido."
                     + (catalogo.semCiencia ? " Nas intimações ainda sem ciência, o envio abre a intimação no Projudi e registra a ciência."
                                            : " A consulta não registra ciência."))
            }
        }
        .disabled(enviando)
    }

    private func carregar() async {
        guard let api = app.api else { return }
        do {
            let previa = try await api.previaProtocoloProjudi(processo.id)
            guard let i = previa.itens.first(where: { $0.id == processo.id }) else {
                carga = .recusado("Processo não encontrado.")
                return
            }
            if let motivo = i.motivo {
                carga = .recusado(motivo)
                return
            }
            item = i
            certificado = previa.certificado
            carga = .carregando("Consultando os movimentos do Projudi…")
            let c = try await api.catalogoProjudi(processo.id)
            guard c.assinatura == i.assinatura, c.versao == i.versao else {
                carga = .recusado("A versão mudou. Feche e abra a confirmação de novo.")
                return
            }
            catalogo = c
            tipo = c.movimentos.contains(where: { $0.codigo == c.sugestao }) ? c.sugestao : ""
            carga = .pronto
        } catch {
            if !Task.isCancelled { carga = .recusado(error.localizedDescription) }
        }
    }

    private func enviar(_ item: PreviaProjudi.Item, _ catalogo: CatalogoProjudi) async {
        guard let api = app.api, let certificado, !tipo.isEmpty else { return }
        enviando = true
        erro = nil
        defer { enviando = false }
        do {
            let r = try await api.protocolarProjudi(id: item.id, versao: item.versao, assinatura: item.assinatura, tipo: tipo,
                                                    catalogoToken: catalogo.token, urgente: urgente,
                                                    digital: certificado.digital,
                                                    anexos: anexos.compactMap { a in
                                                        a.token.map { (token: $0, descricao: a.descricao.trimmingCharacters(in: .whitespacesAndNewlines)) }
                                                    })
            if r.enfileirados.contains(item.id) {
                concluir("Protocolo na fila. O servidor assina e envia ao Projudi; acompanhe a situação na página do processo.")
                fechar()
            } else {
                erro = r.recusados.first(where: { $0.id == item.id })?.motivo ?? "O servidor não aceitou o pedido."
            }
        } catch {
            erro = error.localizedDescription + " Confira a situação do processo antes de tentar novamente."
        }
    }

    /// Cada PDF sobe ao servidor na hora (o pedido leva o token); a descrição é digitada em seguida.
    private func anexar(_ urls: [URL]) async {
        guard let api = app.api else { return }
        erro = nil
        for url in urls {
            let acesso = url.startAccessingSecurityScopedResource()
            let dados = try? Data(contentsOf: url)
            if acesso { url.stopAccessingSecurityScopedResource() }
            let nome = url.lastPathComponent
            guard let dados, !dados.isEmpty, dados.starts(with: Data("%PDF-".utf8)) else {
                erro = "\(nome): selecione um arquivo PDF com conteúdo."
                continue
            }
            let novo = AnexoProjudi(nome: nome)
            anexos.append(novo)
            do {
                let r = try await api.enviarAnexoProjudi(processo.id, nome: nome, dados: dados)
                if let i = anexos.firstIndex(where: { $0.id == novo.id }) { anexos[i].token = r.token }
            } catch {
                anexos.removeAll { $0.id == novo.id }
                erro = "\(nome): \(error.localizedDescription)"
            }
        }
    }
}

// MARK: - eproc

struct ProtocoloEprocView: View {
    @Environment(AppModel.self) private var app
    @Environment(\.dismiss) private var fechar
    let processo: Processo
    let concluir: (String) -> Void

    @State private var carga: Carga = .carregando("Conferindo o processo…")
    @State private var item: PreviaEproc.Item?
    @State private var eventos: [String] = []
    @State private var tipos: [String] = []
    @State private var sigilos: [String] = []
    @State private var evento = ""
    @State private var documentos: [DocumentoEproc] = []
    @State private var conferencia: ConferenciaAnexos?

    // Resultado da consulta do evento no eproc.
    @State private var consulta = 0
    /// Evento da última consulta: a troca de evento no seletor consulta de novo; a troca feita pela própria consulta, não.
    @State private var consultado: String?
    @State private var consultando = false
    @State private var situacaoConsulta: String?
    @State private var falhaConsulta = false
    @State private var pronto = false
    @State private var obrigatorio = false
    @State private var elegiveis: [PreviaEproc.Prazo] = []
    @State private var prazos: Set<Int> = []
    @State private var pendentes: [OpcoesEproc.Pendente] = []
    @State private var substituir: Set<String> = []

    @State private var importando = false
    @State private var enviando = false
    @State private var erro: String?

    var body: some View {
        Group {
            switch carga {
            case let .carregando(texto): TelaCarregando(texto: texto)
            case let .recusado(motivo): TelaRecusada(numero: processo.numero, motivo: motivo)
            case .pronto:
                if let item { formulario(item) }
            }
        }
        .navigationTitle("Protocolar no eproc")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .cancellationAction) { Button("Cancelar") { fechar() }.disabled(enviando) }
        }
        .interactiveDismissDisabled(enviando)
        .fileImporter(isPresented: $importando, allowedContentTypes: [.pdf], allowsMultipleSelection: true) { r in
            switch r {
            case let .success(urls): anexar(urls)
            case let .failure(e): erro = e.localizedDescription
            }
        }
        .task { await carregar() }
    }

    private func formulario(_ item: PreviaEproc.Item) -> some View {
        Form {
            Section {
                Text(item.numero ?? processo.numero).font(.headline.monospacedDigit())
                Text("Peça da versão \(item.versao)").font(.subheadline).foregroundStyle(.secondary)
                if !item.providencia.isEmpty { Text(item.providencia).font(.callout) }
                if item.abrir {
                    Label("A intimação ainda não foi aberta no eproc. Ao peticionar, o sistema abre o prazo no eproc (o prazo passa a correr) e, em seguida, protocola a petição. Se o eproc não permitir abrir (intimação pelo DJEN, cujo prazo abre sozinho depois da publicação), a petição é protocolada mesmo assim.",
                          systemImage: "exclamationmark.triangle.fill")
                        .labelStyle(.titleAndIcon)
                        .font(.footnote).foregroundStyle(.orange)
                }
            }

            Section {
                Picker("Evento", selection: $evento) {
                    Text("Selecione o evento").tag("")
                    ForEach(eventos, id: \.self) { Text($0).tag($0) }
                }
                .pickerStyle(.navigationLink)
                .accessibilityIdentifier("eventoEproc")
                if consultando {
                    HStack(spacing: 8) {
                        ProgressView()
                        Text("Consultando os prazos e os tipos de documento no eproc…").font(.footnote).foregroundStyle(.secondary)
                    }
                } else if let situacaoConsulta {
                    Text(situacaoConsulta).font(.footnote).foregroundStyle(falhaConsulta ? .red : .secondary)
                }
                if falhaConsulta && !consultando {
                    Button("Consultar novamente") { Task { await consultar() } }
                }
            } header: {
                Text("Evento a ser lançado")
            }

            if pronto || !elegiveis.isEmpty {
                Section("Prazos a encerrar") {
                    if elegiveis.isEmpty {
                        Text(obrigatorio ? "Este evento exige um prazo que corresponda à intimação da peça."
                                         : "Com este evento, os prazos da peça permanecerão em aberto.")
                            .font(.footnote).foregroundStyle(.secondary)
                    }
                    ForEach(elegiveis, id: \.seq) { p in
                        if let seq = p.seq {
                            Toggle(isOn: marcado(seq, em: $prazos)) {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text("Evento \(seq)")
                                    if !p.detalhe.isEmpty { Text(p.detalhe).font(.caption).foregroundStyle(.secondary) }
                                }
                            }
                        }
                    }
                }
            }

            if !pendentes.isEmpty {
                Section("PDFs já presentes na seleção do eproc") {
                    ForEach(pendentes) { d in
                        if let v = d.versao, v < item.versao {
                            Toggle(isOn: marcado(d.id, em: $substituir)) {
                                Text("Substituir o PDF da versão \(v) (\(d.nome)) pela versão \(item.versao) ao peticionar.")
                                    .font(.footnote)
                            }
                        } else {
                            Text(d.versao == item.versao
                                 ? "\(d.nome) · versão atual. O aplicativo conferirá este PDF para reutilizá-lo."
                                 : "\(d.nome) · inclua o mesmo arquivo entre os PDFs do envio para reutilizá-lo, na ordem exibida pelo eproc.")
                                .font(.footnote)
                        }
                    }
                }
            }

            Section {
                ForEach($documentos) { $d in
                    VStack(alignment: .leading, spacing: 8) {
                        HStack {
                            LinhaArquivo(nome: d.nome, caminho: d.ehAnexo ? nil : d.caminho)
                            if d.ehAnexo {
                                Spacer()
                                Button(role: .destructive) {
                                    documentos.removeAll { $0.id == d.id }
                                } label: {
                                    Label("Remover", systemImage: "trash").labelStyle(.iconOnly)
                                }
                                .buttonStyle(.borderless)
                            }
                        }
                        if d.ehAnexo {
                            // Documento do aparelho: sempre OUTROS, com a descrição obrigatória.
                            LabeledContent("Tipo de documento", value: d.tipo.isEmpty ? "OUTROS (indisponível neste evento)" : d.tipo)
                        } else {
                            Picker("Tipo de documento", selection: $d.tipo) {
                                Text("Selecione o tipo").tag("")
                                ForEach(tipos, id: \.self) { Text($0).tag($0) }
                            }
                        }
                        Picker("Sigilo", selection: $d.sigilo) {
                            ForEach(sigilos, id: \.self) { Text($0).tag($0) }
                        }
                        if d.exigeDescricao {
                            TextField("Descrição do documento", text: $d.observacao)
                                .textFieldStyle(.roundedBorder)
                                .onChange(of: d.observacao) { _, novo in
                                    if novo.count > 240 { d.observacao = String(novo.prefix(240)) }
                                }
                        }
                    }
                    .padding(.vertical, 4)
                }
                Button {
                    importando = true
                } label: {
                    Label("Adicionar outros documentos (PDF)", systemImage: "doc.badge.plus").labelStyle(.titleAndIcon)
                }
                .accessibilityIdentifier("adicionarAnexo")
            } header: {
                Text("Documentos para o envio")
            } footer: {
                let n = documentos.count
                Text("\(n) \(n == 1 ? "PDF" : "PDFs") para envio · "
                     + (prazos.isEmpty ? "nenhum prazo marcado" : "\(prazos.count) \(prazos.count == 1 ? "prazo marcado" : "prazos marcados")")
                     + ". Os documentos do aparelho seguem com o tipo “OUTROS” e a descrição digitada.")
            }

            if !item.previstos.isEmpty {
                Section("Documentos indicados na peça") {
                    ForEach(item.previstos, id: \.self) { Text($0).font(.callout) }
                    Picker("Como esses documentos serão apresentados?", selection: $conferencia) {
                        Text("Selecione").tag(ConferenciaAnexos?.none)
                        ForEach(ConferenciaAnexos.allCases) { Text($0.titulo).tag(ConferenciaAnexos?.some($0)) }
                    }
                    .pickerStyle(.navigationLink)
                }
            }

            Section {
                Button {
                    Task { await enviar(item) }
                } label: {
                    HStack {
                        Spacer()
                        if enviando { ProgressView().tint(.white) } else {
                            Label("Peticionar no eproc", systemImage: "paperplane").labelStyle(.titleAndIcon)
                        }
                        Spacer()
                    }
                }
                .buttonStyle(.borderedProminent)
                .disabled(enviando || consultando || !pronto || evento.isEmpty)
                .listRowInsets(EdgeInsets(top: 8, leading: 16, bottom: 8, trailing: 16))
                .accessibilityIdentifier("confirmarProtocolo")
                if let erro {
                    Label(erro, systemImage: "xmark.octagon.fill").labelStyle(.titleAndIcon)
                        .font(.footnote).foregroundStyle(.red)
                }
            } footer: {
                Text("Ao peticionar, você autoriza o envio dos PDFs pela conta do advogado no eproc"
                     + (item.abrir ? ", a abertura dos prazos das intimações pendentes" : "")
                     + " e o encerramento dos prazos marcados.")
            }
        }
        .disabled(enviando)
        .onChange(of: evento) { _, novo in
            if novo != consultado { Task { await consultar() } }
        }
    }

    private func marcado<T: Hashable>(_ valor: T, em conjunto: Binding<Set<T>>) -> Binding<Bool> {
        Binding(get: { conjunto.wrappedValue.contains(valor) },
                set: { if $0 { conjunto.wrappedValue.insert(valor) } else { conjunto.wrappedValue.remove(valor) } })
    }

    // MARK: servidor

    private func carregar() async {
        guard let api = app.api else { return }
        do {
            let previa = try await api.previaProtocoloEproc(processo.id)
            guard let i = previa.itens.first(where: { $0.id == processo.id }) else {
                carga = .recusado("Processo não encontrado.")
                return
            }
            if let motivo = i.motivo {
                carga = .recusado(motivo)
                return
            }
            item = i
            eventos = previa.eventos
            tipos = previa.tipos
            sigilos = previa.sigilos.isEmpty ? ["Padrão do eproc"] : previa.sigilos
            documentos = i.gerados.map {
                DocumentoEproc(nome: $0.nome, tipo: tipos.contains($0.tipo ?? "") ? ($0.tipo ?? "") : "",
                               sigilo: sigilos[0], sha256: $0.sha256, caminho: $0.caminho)
            }
            evento = i.evento
            carga = .pronto
            await consultar()
        } catch {
            if !Task.isCancelled { carga = .recusado(error.localizedDescription) }
        }
    }

    /// Consulta o evento no eproc. Só vale a resposta da última consulta (o evento pode mudar no meio).
    private func consultar() async {
        guard let api = app.api, let item else { return }
        consulta += 1
        let vez = consulta
        let escolhido = evento
        consultado = escolhido
        pronto = false
        falhaConsulta = false
        elegiveis = []
        prazos = []
        pendentes = []
        substituir = []
        erro = nil
        guard !escolhido.isEmpty else {
            consultando = false
            situacaoConsulta = "Escolha um evento disponível neste processo."
            return
        }
        consultando = true
        situacaoConsulta = nil
        do {
            let r = try await api.opcoesEproc(item.id, versao: item.versao, assinatura: item.assinatura, evento: escolhido)
            guard vez == consulta else { return }
            consultando = false
            eventos = r.eventos
            guard r.eventos.contains(escolhido) else {
                situacaoConsulta = "Escolha um dos eventos oferecidos pelo eproc neste processo."
                consultado = ""
                evento = ""
                return
            }
            obrigatorio = r.obrigatorio
            elegiveis = RegrasEproc.elegiveis(item.prazos, oferecidos: r.prazos)
            if elegiveis.count == 1, let seq = elegiveis[0].seq { prazos = [seq] }
            pendentes = r.pendentes
            tipos = r.tipos
            sigilos = ["Padrão do eproc"] + r.sigilos.filter { $0 != "Padrão do eproc" }
            for i in documentos.indices {
                if documentos[i].ehAnexo { documentos[i].tipo = RegrasEproc.tipoOutros(tipos) ?? ""; continue }
                if !tipos.contains(documentos[i].tipo) { documentos[i].tipo = "" }
                if !sigilos.contains(documentos[i].sigilo) { documentos[i].sigilo = sigilos[0] }
            }
            pronto = !r.tipos.isEmpty && (!obrigatorio || !elegiveis.isEmpty)
            situacaoConsulta = r.tipos.isEmpty ? "Selecione um evento que admita documentos." : nil
        } catch {
            guard vez == consulta else { return }
            consultando = false
            falhaConsulta = true
            situacaoConsulta = error.localizedDescription
        }
    }

    private func anexar(_ urls: [URL]) {
        erro = nil
        for url in urls {
            let acesso = url.startAccessingSecurityScopedResource()
            defer { if acesso { url.stopAccessingSecurityScopedResource() } }
            let nome = url.lastPathComponent
            guard RegrasEproc.nomeValido(nome) else {
                erro = "\(nome): use um PDF com nome terminado em .pdf, sem barras nem aspas."
                continue
            }
            guard !documentos.contains(where: { $0.nome.lowercased() == nome.lowercased() }) else {
                erro = "Já existe um PDF com o nome \(nome) neste processo."
                continue
            }
            guard let dados = try? Data(contentsOf: url), !dados.isEmpty, dados.starts(with: Data("%PDF-".utf8)) else {
                erro = "\(nome): selecione um arquivo PDF com conteúdo."
                continue
            }
            documentos.append(DocumentoEproc(nome: nome, tipo: RegrasEproc.tipoOutros(tipos) ?? "",
                                             sigilo: sigilos.first ?? "Padrão do eproc", conteudo: dados))
        }
    }

    /// Mesmas conferências de web/eproc.js antes de enviar; o servidor confere tudo de novo.
    private func validar(_ item: PreviaEproc.Item) -> String? {
        if obrigatorio && prazos.isEmpty { return "Selecione o prazo a encerrar neste processo." }
        if pendentes.contains(where: { ($0.versao ?? item.versao) < item.versao && !substituir.contains($0.id) }) {
            return "Confirme a substituição do PDF da versão anterior que está na seleção do eproc."
        }
        if documentos.contains(where: { $0.ehAnexo && $0.tipo.isEmpty }) {
            return "O eproc não oferece o tipo OUTROS para documentos neste evento."
        }
        if documentos.contains(where: { $0.tipo.trimmingCharacters(in: .whitespaces).isEmpty }) {
            return "Escolha o tipo de cada documento."
        }
        if documentos.contains(where: { $0.exigeDescricao && $0.observacao.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }) {
            return "Descreva cada documento classificado como OUTROS."
        }
        if !item.previstos.isEmpty && conferencia == nil {
            return "Informe como os documentos indicados na peça serão apresentados."
        }
        if conferencia == .incluidos && documentos.count < 2 { return "Adicione os PDFs indicados para este processo." }
        return nil
    }

    private func enviar(_ item: PreviaEproc.Item) async {
        guard let api = app.api, pronto, !evento.isEmpty else { return }
        if let problema = validar(item) {
            erro = problema
            return
        }
        let anexos = documentos.filter(\.ehAnexo)
        let pedido: [String: Any] = [
            "confirmar": true,
            "assinatura": item.assinatura,
            "versao": item.versao,
            "evento": evento,
            "prazos": prazos.sorted(),
            "substituir": pendentes.filter { substituir.contains($0.id) && $0.versao != nil }.map {
                ["id": $0.id, "sha256": $0.sha256, "nome": $0.nome, "versao": $0.versao ?? 0] as [String: Any]
            },
            "gerados": documentos.filter { !$0.ehAnexo }.map(\.json),
            "anexos": anexos.map(\.json),
            "conferencia_anexos": conferencia.map { $0.rawValue as Any } ?? NSNull(),
        ]
        enviando = true
        erro = nil
        defer { enviando = false }
        do {
            try await api.protocolarEproc(item.id, pedido: pedido,
                                          anexos: anexos.compactMap { d in d.conteudo.map { (nome: d.nome, dados: $0) } })
            concluir("Petição na fila de protocolo do eproc. Acompanhe a situação na página do processo.")
            fechar()
        } catch {
            erro = error.localizedDescription + " Confira a situação do processo antes de tentar novamente."
        }
    }
}
