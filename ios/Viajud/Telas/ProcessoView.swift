import SwiftUI

enum AbaProcesso: String, CaseIterable, Identifiable {
    case analise, peca, intimacoes, autos

    var id: String { rawValue }

    var titulo: String {
        switch self {
        case .analise: "Análise"
        case .peca: "Peça"
        case .intimacoes: "Intimações"
        case .autos: "Autos"
        }
    }
}

struct ProcessoView: View {
    @Environment(AppModel.self) private var app
    @Environment(\.openURL) private var abrirURL
    let id: Int

    @State private var detalhe: DetalheProcesso?
    @State private var erro: String?
    @State private var aba: AbaProcesso = .analise
    @State private var aviso: String?
    @State private var ajustando = false
    @State private var editandoOrientacao = false
    @State private var protocolando = false
    /// Aviso do protocolo, mostrado depois que a folha fecha (dois alertas/folhas ao mesmo tempo se perdem).
    @State private var avisoProtocolo: String?
    @State private var alvoRenuncia: AlvoRenuncia?
    @State private var alvoConferencia: AlvoConferencia?
    @State private var ocupado = false

    /// Renúncia a abrir: a intimação do Projudi (`chave`) ou, no eproc (nil), todos os prazos do processo.
    private struct AlvoRenuncia: Identifiable {
        let id = UUID()
        let chave: String?
    }

    private struct AlvoConferencia: Identifiable {
        let id = UUID()
        let registro: RegistroProtocolo
        let renunciaProjudi: Bool
    }

    var body: some View {
        Group {
            if let d = detalhe {
                conteudo(d)
            } else if let erro {
                ContentUnavailableView {
                    Label("Não foi possível abrir o processo", systemImage: "exclamationmark.triangle")
                } description: {
                    Text(erro)
                } actions: {
                    Button("Tentar de novo") { Task { await carregar() } }
                }
            } else {
                ProgressView("Carregando o processo…")
            }
        }
        .navigationTitle(detalhe?.processo.numero ?? "Processo")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                if let d = detalhe { menuAcoes(d) }
            }
        }
        .task { await acompanhar() }
        .sheet(isPresented: $ajustando) {
            if let d = detalhe {
                AjusteView(processo: d.processo) { adendo, regra in
                    await executar { api in
                        let r = try await api.ajustar(d.processo.id, adendo: adendo, salvarRegra: regra)
                        if r.enfileirados.isEmpty { aviso = r.resumo }
                    }
                }
            }
        }
        .sheet(isPresented: $editandoOrientacao) {
            if let d = detalhe {
                OrientacaoView(texto: d.orientacao) { texto in
                    await executar { api in try await api.salvarOrientacao(d.processo.id, texto: texto) }
                }
            }
        }
        .sheet(isPresented: $protocolando, onDismiss: {
            if let mensagem = avisoProtocolo {
                avisoProtocolo = nil
                aviso = mensagem
                Task { await carregar() }
            }
        }) {
            if let d = detalhe {
                ProtocoloView(processo: d.processo) { mensagem in avisoProtocolo = mensagem }
                .environment(app)
            }
        }
        .sheet(item: $alvoRenuncia, onDismiss: mostrarAvisoDaFolha) { alvo in
            if let d = detalhe {
                RenunciaView(processo: d.processo, chave: alvo.chave) { mensagem in avisoProtocolo = mensagem }
                    .environment(app)
            }
        }
        .sheet(item: $alvoConferencia, onDismiss: mostrarAvisoDaFolha) { alvo in
            if let d = detalhe {
                ConferenciaView(processo: d.processo, registro: alvo.registro, renunciaProjudi: alvo.renunciaProjudi) { mensagem in
                    avisoProtocolo = mensagem
                }
                .environment(app)
            }
        }
        .alert("Viajud", isPresented: Binding(get: { aviso != nil }, set: { if !$0 { aviso = nil } })) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(aviso ?? "")
        }
    }

    private func mostrarAvisoDaFolha() {
        if let mensagem = avisoProtocolo {
            avisoProtocolo = nil
            aviso = mensagem
        }
        Task { await carregar() }
    }

    // MARK: conteúdo

    private func conteudo(_ d: DetalheProcesso) -> some View {
        List {
            cabecalho(d)
            Section {
                Picker("Aba", selection: $aba) {
                    ForEach(AbaProcesso.allCases) { a in Text(a.titulo).tag(a) }
                }
                .pickerStyle(.segmented)
                .accessibilityIdentifier("abasProcesso")
                .listRowBackground(Color.clear)
                .listRowInsets(EdgeInsets())
            }
            switch aba {
            case .analise: AnaliseSecoes(detalhe: d, editarOrientacao: { editandoOrientacao = true })
            case .peca: PecaSecoes(detalhe: d, ajustar: { ajustando = true }, podeAjustar: podeMexer(d.processo))
            case .intimacoes:
                IntimacoesSecoes(detalhe: d, podeMexer: podeMexer(d.processo) && !Situacao.emAndamento(d.processo),
                                 eu: app.usuario, renunciar: { chave in alvoRenuncia = AlvoRenuncia(chave: chave) },
                                 conferir: { registro, renunciaProjudi in
                                     alvoConferencia = AlvoConferencia(registro: registro, renunciaProjudi: renunciaProjudi)
                                 })
            case .autos: AutosSecoes(detalhe: d)
            }
        }
        .listStyle(.insetGrouped)
        .refreshable { await carregar() }
    }

    private func cabecalho(_ d: DetalheProcesso) -> some View {
        let p = d.processo
        let estado = Situacao.estado(p)
        return Section {
            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    Text(p.numero)
                        .font(.title3.monospacedDigit().weight(.semibold))
                        .textSelection(.enabled)
                        .accessibilityIdentifier("numeroProcesso")
                    Spacer()
                    BotaoCopiar(texto: p.numero, rotulo: "Copiar número").labelStyle(.iconOnly)
                }
                if let partes = partes(d) {
                    Text(partes).font(.subheadline)
                }
                let classeJuizo = [p.classeExibida, p.juizoExibido].filter { !$0.isEmpty }
                if !classeJuizo.isEmpty {
                    Text(classeJuizo.joined(separator: " · ")).font(.footnote).foregroundStyle(.secondary)
                }
                HStack {
                    SeloSituacao(estado: estado)
                    Text(Sistemas.nome(p.sistema)).font(.caption).foregroundStyle(.secondary)
                    Spacer()
                }
                if estado == "erro" || estado == "falhou", !p.mensagem.isEmpty {
                    Label(p.mensagem, systemImage: "xmark.octagon.fill").font(.footnote).foregroundStyle(.red)
                } else if Situacao.emAndamento(p), !p.mensagem.isEmpty {
                    Text(p.mensagem).font(.footnote).foregroundStyle(.secondary)
                }
                if let protocolo = p.protocolo {
                    Label("Protocolo \(protocolo)", systemImage: "checkmark.seal.fill").font(.footnote).foregroundStyle(.green)
                }
                if p.prazoCorrendo {
                    Label("Prazo correndo: a intimação foi aberta e o protocolo ou a renúncia não terminaram.",
                          systemImage: "exclamationmark.triangle.fill")
                        .font(.footnote).foregroundStyle(.orange)
                }
                responsavel(p)
            }
            .padding(.vertical, 4)
            if let acao = proximaAcao(p) {
                Button(action: acao.executar) {
                    Label(acao.titulo, systemImage: acao.icone)
                        .labelStyle(.titleAndIcon)
                        .frame(maxWidth: .infinity)
                }
                // Botão com borda dentro da lista: no estilo automático o iOS mostra só o texto do Label.
                .buttonStyle(.borderedProminent)
                .disabled(ocupado)
                .listRowInsets(EdgeInsets(top: 8, leading: 16, bottom: 8, trailing: 16))
                .accessibilityIdentifier("acaoPrincipal")
            }
        }
    }

    @ViewBuilder
    private func responsavel(_ p: Processo) -> some View {
        let eu = app.usuario?.id
        HStack {
            if let nome = p.bloqueadoNome {
                Label(p.bloqueadoPor == eu ? "Com você" : "Com \(nome)", systemImage: "lock.fill")
                    .foregroundStyle(p.bloqueadoPor == eu ? Color.accentColor : Color.orange)
            } else {
                Label("Livre para a equipe", systemImage: "lock.open").foregroundStyle(.secondary)
            }
            Spacer()
            if !Situacao.emAndamento(p) {
                if p.bloqueadoPor != nil && p.bloqueadoPor == eu {
                    Button("Liberar") { Task { await executar { try await $0.liberar(p.id, responsavelEsperado: p.bloqueadoPor) } } }
                        .accessibilityIdentifier("botaoLiberar")
                } else if p.bloqueadoPor == nil || app.usuario?.admin == true {
                    Button("Ficar com ele") { Task { await executar { try await $0.assumir(p.id, responsavelEsperado: p.bloqueadoPor) } } }
                        .accessibilityIdentifier("botaoAssumir")
                }
            }
        }
        .font(.footnote)
        .buttonStyle(.borderless)
    }

    private func menuAcoes(_ d: DetalheProcesso) -> some View {
        let p = d.processo
        return Menu {
            if podeMexer(p) && !Situacao.emAndamento(p) {
                Button {
                    Task { await processar(p, modo: "gerar") }
                } label: {
                    Label(p.versao > 0 ? "Gerar de novo (baixa os autos)" : "Gerar peça", systemImage: "wand.and.stars")
                }
                Button {
                    Task { await processar(p, modo: "coletar") }
                } label: {
                    Label("Só baixar os autos", systemImage: "arrow.down.doc")
                }
                Button {
                    editandoOrientacao = true
                } label: {
                    Label("Orientação para a IA", systemImage: "text.bubble")
                }
            }
            if Situacao.emAndamento(p) && p.status != "protocolando" {
                Button(role: .destructive) {
                    Task { await executar { try await $0.cancelar(p.id) } }
                } label: {
                    Label("Cancelar", systemImage: "xmark.circle")
                }
            }
            if podeProtocolar(p) {
                Divider()
                Button {
                    protocolando = true
                } label: {
                    Label(Sistemas.ehEproc(p.sistema) ? "Protocolar no eproc" : "Assinar e protocolar no Projudi",
                          systemImage: "signature")
                }
            }
            if let renuncia = opcaoRenuncia(p) {
                Button {
                    renuncia.executar()
                } label: {
                    Label(renuncia.titulo, systemImage: renuncia.icone)
                }
            }
            if let servidor = app.servidor {
                Divider()
                Button {
                    abrirURL(Servidor.web(servidor, fragmento: "processo/\(p.id)"))
                } label: {
                    Label("Abrir na versão web", systemImage: "safari")
                }
            }
        } label: {
            Label("Mais ações", systemImage: "ellipsis.circle")
        }
        .accessibilityIdentifier("menuAcoes")
    }

    // MARK: regras

    private struct Acao {
        let titulo: String
        let icone: String
        let executar: () -> Void
    }

    private func proximaAcao(_ p: Processo) -> Acao? {
        // Resultado incerto: a conferência vem antes de qualquer outra ação (como na web).
        if p.temProtocoloIncerto || p.temRenunciaIncerta {
            let renuncia = p.temRenunciaIncerta || (p.renunciaEproc?.atual == true && p.estadoProtocolo == "incerto")
            return Acao(titulo: renuncia ? "Conferir renúncia" : "Conferir protocolo", icone: "checklist") {
                aba = .intimacoes
            }
        }
        guard podeMexer(p), !Situacao.emAndamento(p), p.protocolo == nil else { return nil }
        let estado = Situacao.estado(p)
        if p.versao == 0 || ["nova", "erro", "cancelado"].contains(estado) {
            return Acao(titulo: p.versao > 0 ? "Gerar de novo" : "Gerar peça", icone: "wand.and.stars") {
                Task { await processar(p, modo: "gerar") }
            }
        }
        if podeProtocolar(p) {
            return Acao(titulo: Sistemas.ehEproc(p.sistema) ? "Protocolar no eproc" : "Assinar e protocolar no Projudi",
                        icone: "signature") {
                protocolando = true
            }
        }
        return opcaoRenuncia(p)
    }

    /// Renúncia disponível (mesma regra de acoesDoProcesso em web/app.js). Projudi com uma intimação: renuncia; com
    /// várias, leva à aba Intimações, onde cada prazo tem o próprio botão. eproc: todos os prazos de uma vez.
    private func opcaoRenuncia(_ p: Processo) -> Acao? {
        guard podeMexer(p), !Situacao.emAndamento(p) else { return nil }
        if Sistemas.ehEproc(p.sistema) {
            guard p.renunciaEproc?.pode == true else { return nil }
            return Acao(titulo: p.intimacoes.count > 1 ? "Renunciar prazos" : "Renunciar prazo", icone: "calendar.badge.minus") {
                alvoRenuncia = AlvoRenuncia(chave: nil)
            }
        }
        let disponiveis = p.renunciaAtos.filter(\.pode)
        guard !disponiveis.isEmpty else { return nil }
        if p.intimacoes.count == 1, let ato = disponiveis.first {
            return Acao(titulo: "Renunciar prazo", icone: "calendar.badge.minus") {
                alvoRenuncia = AlvoRenuncia(chave: ato.chave)
            }
        }
        return Acao(titulo: disponiveis.count > 1 ? "Renunciar prazos" : "Renunciar prazo", icone: "calendar.badge.minus") {
            aba = .intimacoes
        }
    }

    /// Peça pronta e sem protocolo (ou com protocolo que falhou). As demais regras ficam com o servidor, que responde
    /// na conferência com o motivo quando o processo não pode ser protocolado.
    private func podeProtocolar(_ p: Processo) -> Bool {
        let estado = Situacao.estado(p)
        return podeMexer(p) && !Situacao.emAndamento(p) && p.protocolo == nil && p.peca != nil
            && ["concluido", "falhou"].contains(estado)
            && !(Sistemas.ehEproc(p.sistema) && p.temProtocoloIncerto)
    }

    private func podeMexer(_ p: Processo) -> Bool {
        !p.somenteLista && (p.bloqueadoPor == nil || p.bloqueadoPor == app.usuario?.id)
    }

    private func partes(_ d: DetalheProcesso) -> String? {
        let r = d.resultado
        if let cliente = r.cliente, !cliente.isEmpty {
            var t = cliente
            if let polo = r.poloCliente, !polo.isEmpty { t += " (\(polo))" }
            if let contra = r.parteContraria, !contra.isEmpty { t += " × \(contra)" }
            return t
        }
        return d.processo.partes
    }

    // MARK: servidor

    private func acompanhar() async {
        while !Task.isCancelled {
            await carregar()
            let andamento = detalhe.map { Situacao.emAndamento($0.processo) } ?? false
            try? await Task.sleep(for: .seconds(andamento ? 3 : 30))
        }
    }

    private func carregar() async {
        guard let api = app.api else { return }
        do {
            let d = try await api.processo(id)
            detalhe = d
            erro = nil
        } catch {
            if !Task.isCancelled && detalhe == nil { erro = error.localizedDescription }
        }
    }

    private func processar(_ p: Processo, modo: String) async {
        await executar { api in
            let r = try await api.processar(ids: [p.id], modo: modo)
            if r.enfileirados.isEmpty { aviso = r.resumo }
        }
    }

    private func executar(_ acao: (APIClient) async throws -> Void) async {
        guard let api = app.api else { return }
        ocupado = true
        defer { ocupado = false }
        do {
            try await acao(api)
        } catch {
            aviso = error.localizedDescription
        }
        await carregar()
    }
}

// MARK: - Abas

private struct ListaTextos: View {
    let titulo: String
    let itens: [String]

    var body: some View {
        if !itens.isEmpty {
            Section(titulo) {
                ForEach(itens, id: \.self) { Text($0).textSelection(.enabled) }
            }
        }
    }
}

struct AnaliseSecoes: View {
    let detalhe: DetalheProcesso
    let editarOrientacao: () -> Void

    var body: some View {
        let r = detalhe.resultado
        if r.vazio {
            Section {
                ContentUnavailableView("Sem análise", systemImage: "doc.text.magnifyingglass",
                                       description: Text("Gere a peça para que a IA analise os autos."))
            }
        } else {
            Section("Providência") {
                Text(r.providencia ?? "—").font(.headline).textSelection(.enabled).accessibilityIdentifier("providencia")
                if let j = r.justificativa, !j.isEmpty { Text(j).textSelection(.enabled) }
                if let termo = r.prazo?.termoFinalEstimado, !termo.isEmpty {
                    LabeledContent("Prazo estimado", value: termo)
                    Text("Confirme sempre o prazo no sistema do tribunal.").font(.caption).foregroundStyle(.secondary)
                }
                if let motivo = r.motivoSemPeca, !motivo.isEmpty {
                    LabeledContent("Sem peça", value: motivo)
                }
                if r.dependeDoCliente == true {
                    Label("Depende de decisão do cliente", systemImage: "person.fill.questionmark").foregroundStyle(.orange)
                }
            }
            Section("Ficha do processo") {
                LinhaInfo(rotulo: "Cliente", valor: [r.cliente, r.poloCliente.map { "(\($0))" }].compactMap { $0 }.joined(separator: " "))
                LinhaInfo(rotulo: "Parte contrária", valor: r.parteContraria)
                LinhaInfo(rotulo: "Fase", valor: r.fase)
                LinhaInfo(rotulo: "Modelo usado", valor: r.modeloUtilizado)
            }
            ListaTextos(titulo: "Documentos a anexar", itens: r.documentosAnexar)
            ListaTextos(titulo: "Riscos", itens: r.riscos)
            ListaTextos(titulo: "Observações", itens: r.observacoes)
            if let msg = r.mensagemCliente?.trimmingCharacters(in: .whitespacesAndNewlines), !msg.isEmpty {
                Section("Mensagem para o cliente") {
                    Text(msg).textSelection(.enabled).accessibilityIdentifier("mensagemCliente")
                    HStack {
                        BotaoCopiar(texto: msg)
                        Spacer()
                        ShareLink(item: msg) { Label("Enviar", systemImage: "square.and.arrow.up") }
                    }
                    .buttonStyle(.borderless)
                }
            }
            if let regra = r.regraSugerida, !regra.isEmpty {
                Section("Regra sugerida") { Text(regra).textSelection(.enabled) }
            }
        }
        Section {
            Text(detalhe.orientacao.isEmpty ? "Nenhuma orientação. Escreva antes de gerar para direcionar a peça." : detalhe.orientacao)
                .foregroundStyle(detalhe.orientacao.isEmpty ? .secondary : .primary)
            Button("Editar orientação", action: editarOrientacao)
        } header: {
            Text("Orientação para a IA")
        }
    }
}

struct PecaSecoes: View {
    @Environment(AppModel.self) private var app
    let detalhe: DetalheProcesso
    let ajustar: () -> Void
    let podeAjustar: Bool

    var body: some View {
        let p = detalhe.processo
        if let peca = p.peca, let api = app.api {
            Section {
                NavigationLink {
                    ArquivoView(titulo: "Peça · versão \(p.versao)", nome: peca.nome, endereco: api.urlArquivo(peca.caminho))
                } label: {
                    Label {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Abrir a peça").font(.headline)
                            Text(peca.nome).font(.caption).foregroundStyle(.secondary).lineLimit(2)
                        }
                    } icon: {
                        Image(systemName: "doc.richtext").font(.title2)
                    }
                    .padding(.vertical, 6)
                }
                .accessibilityIdentifier("abrirPeca")
            } header: {
                Text("Peça · versão \(p.versao)")
            }
        } else {
            Section {
                ContentUnavailableView("Sem peça", systemImage: "doc",
                                       description: Text(Situacao.emAndamento(p) ? p.mensagem : "Nenhuma peça gerada para este processo."))
            }
        }
        if podeAjustar && p.versao > 0 && !Situacao.emAndamento(p) {
            Section {
                Button(action: ajustar) { Label("Ajustar a peça", systemImage: "pencil.and.outline") }
                    .accessibilityIdentifier("botaoAjustar")
            } footer: {
                Text("Descreva a mudança e a IA gera uma nova versão. As versões anteriores ficam guardadas.")
            }
        }
        if let api = app.api, !p.arquivos.isEmpty {
            Section("Arquivos") {
                ForEach(p.arquivos) { a in
                    NavigationLink {
                        ArquivoView(titulo: a.rotulo ?? a.nome, nome: a.nome, endereco: api.urlArquivo(a.caminho))
                    } label: {
                        Label {
                            VStack(alignment: .leading) {
                                Text(a.rotulo ?? a.nome)
                                Text(a.nome).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                            }
                        } icon: {
                            Image(systemName: a.ehPDF ? "doc.richtext" : "doc")
                        }
                    }
                }
            }
        }
        if detalhe.versoes.count > 1, let api = app.api {
            Section("Versões") {
                ForEach(detalhe.versoes) { v in
                    let pdf = v.arquivos.first(where: \.ehPeca)
                    NavigationLink {
                        if let pdf {
                            ArquivoView(titulo: "Versão \(v.versao)", nome: pdf.nome, endereco: api.urlArquivo(pdf.caminho))
                        } else {
                            Text("Versão sem PDF.")
                        }
                    } label: {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Versão \(v.versao)").font(.subheadline.weight(.medium))
                            Text([v.usuario, Datas.instante(v.criadoEm)].compactMap { $0 }.joined(separator: " · "))
                                .font(.caption).foregroundStyle(.secondary)
                            if let adendo = v.adendo, !adendo.isEmpty {
                                Text(adendo).font(.caption).lineLimit(2)
                            }
                        }
                    }
                }
            }
        }
    }
}

struct IntimacoesSecoes: View {
    let detalhe: DetalheProcesso
    var podeMexer = false
    var eu: Usuario?
    var renunciar: (String) -> Void = { _ in }
    var conferir: (RegistroProtocolo, Bool) -> Void = { _, _ in }

    var body: some View {
        let p = detalhe.processo
        let projudi = !Sistemas.ehEproc(p.sistema)
        Section("Intimações") {
            if p.intimacoes.isEmpty {
                Text("Nenhuma intimação na lista do tribunal.").foregroundStyle(.secondary)
            }
            ForEach(Array(p.intimacoes.enumerated()), id: \.offset) { k, it in
                VStack(alignment: .leading, spacing: 6) {
                    Text(it.evento ?? "(sem descrição)").font(.subheadline.weight(.semibold))
                    if projudi, let partes = it.partes { Text(partes).font(.footnote) }
                    Group {
                        LinhaInfo(rotulo: "Situação", valor: situacao(it, projudi: projudi, p: p))
                        LinhaInfo(rotulo: "Enviada em", valor: Datas.dia(it.dataEnvio))
                        LinhaInfo(rotulo: "Ciência até", valor: Datas.dia(it.ultimoDiaCiencia))
                        LinhaInfo(rotulo: "Prazo", valor: it.prazo)
                        LinhaInfo(rotulo: "Início do prazo", valor: Datas.dia(it.inicioPrazo))
                        LinhaInfo(rotulo: "Final do prazo", valor: Datas.dia(it.finalPrazo))
                        LinhaInfo(rotulo: "Destinatário", valor: it.destino)
                        LinhaInfo(rotulo: "Classe", valor: it.classe.map { Formatacao.capitalizar($0) })
                        LinhaInfo(rotulo: "Assunto", valor: it.assunto)
                        LinhaInfo(rotulo: "Juízo", valor: projudi ? nil : p.juizoExibido)
                    }
                    .font(.footnote)
                    if projudi, k < p.renunciaAtos.count {
                        renunciaDoAto(p.renunciaAtos[k], varias: p.intimacoes.count > 1)
                    }
                }
                .padding(.vertical, 2)
            }
        }
        let renunciasProjudi = detalhe.renuncias.filter { $0.estado != nil }
        let registros = detalhe.protocolos.map { ($0, false) } + renunciasProjudi.map { ($0, true) }
        if !registros.isEmpty {
            Section("Protocolos e renúncias") {
                ForEach(Array(registros.enumerated()), id: \.offset) { _, par in
                    let (t, renunciaProjudi) = par
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text(titulo(t, renunciaProjudi: renunciaProjudi)).font(.subheadline.weight(.medium))
                            Spacer()
                            if let v = t.versao { Text("v\(v)").font(.caption).foregroundStyle(.secondary) }
                        }
                        if let e = t.evento, !e.isEmpty, !projudi { Text(e).font(.caption).foregroundStyle(.secondary) }
                        if let m = t.mensagem, !m.isEmpty { Text(m).font(.footnote) }
                        Text([t.usuario, Datas.instante(t.atualizadoEm)].compactMap { $0 }.joined(separator: " · "))
                            .font(.caption).foregroundStyle(.secondary)
                        if t.estado == "incerto" && (t.usuarioId == nil || t.usuarioId == eu?.id || eu?.admin == true) {
                            Button {
                                conferir(t, renunciaProjudi)
                            } label: {
                                Label(renunciaProjudi || t.renuncia ? "Conferir renúncia" : "Conferir protocolo",
                                      systemImage: "checklist").labelStyle(.titleAndIcon)
                            }
                            .buttonStyle(.bordered)
                            .accessibilityIdentifier("conferirRegistro")
                        }
                    }
                }
            }
        }
    }

    private func titulo(_ t: RegistroProtocolo, renunciaProjudi: Bool) -> String {
        if let recibo = t.recibo {
            if renunciaProjudi { return "Prazo renunciado · protocolo \(recibo)" }
            return t.renuncia ? "\(recibo) no eproc · prazo renunciado" : "Protocolo \(recibo)"
        }
        switch t.estado {
        case "incerto": return renunciaProjudi || t.renuncia ? "Conferir renúncia" : "Conferir protocolo"
        case "falhou": return renunciaProjudi || t.renuncia ? "Falha na renúncia" : "Falha no protocolo"
        case "preparando", "enviando": return renunciaProjudi || t.renuncia ? "Renúncia em andamento" : "Protocolo em andamento"
        default: return t.estado ?? ""
        }
    }

    @ViewBuilder
    private func renunciaDoAto(_ ato: AtoRenuncia, varias: Bool) -> some View {
        if let recibo = ato.recibo {
            Label("Prazo renunciado · protocolo \(recibo)", systemImage: "checkmark.seal.fill")
                .font(.footnote).foregroundStyle(.green)
        } else if ato.estado == "preparando" || ato.estado == "enviando" {
            Label(ato.mensagem ?? "Renúncia em andamento.", systemImage: "hourglass").font(.footnote).foregroundStyle(.secondary)
        } else if ato.pode && podeMexer && varias {
            Button {
                renunciar(ato.chave)
            } label: {
                Label("Renunciar este prazo", systemImage: "calendar.badge.minus").labelStyle(.titleAndIcon)
            }
            .buttonStyle(.bordered)
            .accessibilityIdentifier("renunciarEstePrazo")
        }
    }

    private func situacao(_ it: Intimacao, projudi: Bool, p: Processo) -> String {
        if projudi {
            let aberta = it.situacao == "cumprimento" || p.prazoCorrendo
            return aberta ? "Aguardando cumprimento (já aberta)" : "Aguardando ciência"
        }
        return it.situacao == "ciencia" ? "Pendente de citação/intimação" : "Com prazo em aberto"
    }
}

struct AutosSecoes: View {
    @Environment(AppModel.self) private var app
    let detalhe: DetalheProcesso

    var body: some View {
        if let c = detalhe.coleta, let api = app.api {
            Section {
                LinhaInfo(rotulo: "Baixados em", valor: Datas.instante(c.coletadoEm))
                LinhaInfo(rotulo: "Origem", valor: c.origem == "exportacao" ? "Processo completo do tribunal" : "Documento a documento")
                LinhaInfo(rotulo: "Movimentos", valor: c.eventos.map(String.init))
                LinhaInfo(rotulo: "Páginas", valor: c.paginas.map(String.init))
                ForEach(c.avisos, id: \.self) { Label($0, systemImage: "exclamationmark.triangle").font(.footnote).foregroundStyle(.orange) }
            }
            let integra = c.documentos.filter(\.integra)
            let demais = c.documentos.filter { !$0.integra }
            secao("Lidos por inteiro pela IA", integra, api)
            secao("Demais documentos", demais, api)
        } else {
            Section {
                ContentUnavailableView("Autos não baixados", systemImage: "folder",
                                       description: Text("Use \"Só baixar os autos\" ou \"Gerar peça\" no menu do processo."))
            }
        }
    }

    @ViewBuilder
    private func secao(_ titulo: String, _ docs: [DocumentoColetado], _ api: APIClient) -> some View {
        if !docs.isEmpty {
            Section(titulo) {
                ForEach(docs) { d in
                    let rotulo = [d.ref, d.rotulo].compactMap { $0 }.joined(separator: " · ")
                    if let arquivo = d.arquivo {
                        NavigationLink {
                            ArquivoView(titulo: rotulo, nome: arquivo,
                                        endereco: api.urlDocumento(processo: detalhe.processo.id, nome: arquivo))
                        } label: {
                            linha(d, rotulo)
                        }
                    } else {
                        linha(d, rotulo)
                    }
                }
            }
        }
    }

    private func linha(_ d: DocumentoColetado, _ rotulo: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(rotulo.isEmpty ? "Documento" : rotulo).font(.subheadline)
            Text([Datas.dia(d.data), d.motivo, d.ocr ? "lido por OCR" : nil].compactMap { $0 }.joined(separator: " · "))
                .font(.caption).foregroundStyle(.secondary)
        }
    }
}

// MARK: - Folhas

struct AjusteView: View {
    @Environment(\.dismiss) private var fechar
    let processo: Processo
    let enviar: (String, Bool) async -> Void
    @State private var adendo = ""
    @State private var salvarRegra = false
    @State private var enviando = false

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextEditor(text: $adendo)
                        .frame(minHeight: 160)
                        .accessibilityIdentifier("campoAjuste")
                } header: {
                    Text("O que mudar na peça")
                } footer: {
                    Text("Ex.: \"incluir pedido de RENAJUD\" ou \"retirar o parágrafo sobre honorários\".")
                }
                Section {
                    Toggle("Usar também nas próximas peças", isOn: $salvarRegra)
                } footer: {
                    Text("A IA redige uma regra a partir deste ajuste depois da nova versão.")
                }
            }
            .navigationTitle("Ajustar a peça")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancelar") { fechar() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Gerar nova versão") {
                        enviando = true
                        Task {
                            await enviar(adendo, salvarRegra)
                            enviando = false
                            fechar()
                        }
                    }
                    .disabled(adendo.trimmingCharacters(in: .whitespacesAndNewlines).count < 3 || enviando)
                }
            }
        }
    }
}

struct OrientacaoView: View {
    @Environment(\.dismiss) private var fechar
    @State var texto: String
    let salvar: (String) async -> Void

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextEditor(text: $texto).frame(minHeight: 160)
                } footer: {
                    Text("Prevalece sobre as instruções padrão e vale para todas as gerações deste processo. Ex.: \"pedir RENAJUD\".")
                }
            }
            .navigationTitle("Orientação para a IA")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancelar") { fechar() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Salvar") {
                        Task {
                            await salvar(texto)
                            fechar()
                        }
                    }
                }
            }
        }
    }
}
