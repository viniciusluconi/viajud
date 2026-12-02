import SwiftUI
import UIKit
import VisionKit

// Partes da tela do chat: mensagens, grupo de consultas, cartão da peça, resumo do dia, sugestões do @ e o
// escaneamento de documentos.

// MARK: - Mensagens

/// Mensagem do usuário: balão à direita, com as menções e os anexos como etiquetas.
struct MensagemUsuarioView: View {
    let mensagem: MensagemChat
    let conversa: Int?

    var body: some View {
        let etiquetas = mensagem.partes.filter { $0.tipo == "mencao" || $0.tipo == "anexo" }
        let texto = mensagem.texto
        VStack(alignment: .trailing, spacing: 6) {
            if !etiquetas.isEmpty {
                EtiquetasLayout(espaco: 6) {
                    ForEach(Array(etiquetas.enumerated()), id: \.offset) { _, p in
                        EtiquetaParteView(parte: p, conversa: conversa)
                    }
                }
            }
            if !texto.isEmpty {
                Text(texto)
                    .font(.subheadline)
                    .textSelection(.enabled)
                    .padding(.horizontal, 12)
                    .padding(.vertical, 8)
                    .background(Color(.secondarySystemBackground), in: RoundedRectangle(cornerRadius: 18, style: .continuous))
                    .accessibilityIdentifier("mensagemUsuario")
            }
        }
        .frame(maxWidth: .infinity, alignment: .trailing)
        .padding(.leading, 40)
    }
}

/// Resposta da IA: texto corrido (Markdown simples), consultas agrupadas, o cartão da peça por último (depois do
/// relatório), erros e avisos. Texto compacto (15 pt), como o da web.
struct MensagemAssistenteView: View {
    let mensagem: MensagemChat
    let respondendo: Bool
    let conversa: Int?

    var body: some View {
        let blocos = BlocoChat.agrupar(mensagem.partes)
        VStack(alignment: .leading, spacing: 8) {
            ForEach(blocos) { b in
                bloco(b, ultimo: b.id == blocos.last?.id)
            }
            if respondendo && blocos.isEmpty {
                HStack(spacing: 8) {
                    ProgressView().controlSize(.small)
                    Text("Pensando…").font(.footnote).foregroundStyle(.secondary)
                }
                .accessibilityIdentifier("pensando")
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    @ViewBuilder
    private func bloco(_ b: BlocoChat, ultimo: Bool) -> some View {
        switch b.tipo {
        case let .texto(t):
            Text(TextoChat.markdown(t))
                .font(.subheadline)
                .textSelection(.enabled)
                .frame(maxWidth: .infinity, alignment: .leading)
        case let .atividades(itens):
            GrupoAtividadesView(itens: itens, ativo: respondendo && ultimo)
        case let .peca(p):
            CartaoPecaView(parte: p)
        case let .anexo(p), let .mencao(p):
            EtiquetaParteView(parte: p, conversa: conversa)
        case let .erro(t):
            Label(t, systemImage: "exclamationmark.triangle.fill")
                .font(.footnote)
                .foregroundStyle(.red)
        case let .aviso(t):
            Label(t, systemImage: "info.circle")
                .font(.footnote)
                .foregroundStyle(.orange)
        case let .regra(p):
            CartaoRegraView(parte: p, conversa: conversa)
        case let .proposta(resumo):
            Label("Proposta de peça: \(resumo)", systemImage: "doc.badge.ellipsis")
                .font(.footnote)
                .foregroundStyle(.secondary)
        }
    }
}

/// Etiqueta de uma menção (processo ou sistema) ou de um anexo (abre o arquivo).
struct EtiquetaParteView: View {
    @Environment(AppModel.self) private var app
    let parte: ParteChat
    let conversa: Int?

    var body: some View {
        if parte.tipo == "anexo" {
            if let api = app.api, let conversa, let id = parte.id.flatMap({ Int($0) }) {
                let nome = parte.nome ?? "Anexo"
                NavigationLink {
                    ArquivoView(titulo: nome, nome: nome, endereco: api.urlAnexoChat(conversa: conversa, anexo: id))
                } label: {
                    rotulo(nome, icone: AnexoChat.icone(parte.anexoTipo), cor: .secondary)
                }
                .buttonStyle(.plain)
            } else {
                rotulo(parte.nome ?? "Anexo", icone: AnexoChat.icone(parte.anexoTipo), cor: .secondary)
            }
        } else {
            rotulo(parte.rotulo ?? parte.id ?? "", icone: parte.alvo == "sistema" ? "building.columns" : "folder",
                   cor: .accentColor)
                .accessibilityIdentifier("etiquetaMencao")
        }
    }

    private func rotulo(_ texto: String, icone: String, cor: Color) -> some View {
        Label(texto, systemImage: icone)
            .font(.caption.weight(.medium))
            .lineLimit(1)
            .frame(maxWidth: 220)
            .padding(.horizontal, 9)
            .padding(.vertical, 5)
            .foregroundStyle(cor)
            .background(cor.opacity(0.12), in: Capsule())
    }
}

/// Passos da IA (consultas aos processos e às ferramentas) numa linha expansível.
struct GrupoAtividadesView: View {
    let itens: [String]
    let ativo: Bool
    @State private var aberto = false

    var body: some View {
        DisclosureGroup(isExpanded: $aberto) {
            VStack(alignment: .leading, spacing: 4) {
                ForEach(Array(itens.enumerated()), id: \.offset) { _, t in
                    Label(t, systemImage: "checkmark.circle")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.top, 4)
        } label: {
            HStack(spacing: 6) {
                if ativo {
                    ProgressView().controlSize(.mini)
                } else {
                    Image(systemName: "text.magnifyingglass")
                }
                Text(itens.count == 1 ? "1 consulta" : "\(itens.count) consultas")
            }
            .font(.footnote)
            .foregroundStyle(.secondary)
        }
        .tint(Color.secondary)
        .accessibilityIdentifier("grupoConsultas")
    }
}

// MARK: - Próximos passos

/// Próximos passos que a IA sugeriu no fim da última resposta: um toque põe o pedido na caixa de mensagem.
struct SugestoesIAView: View {
    let itens: [String]
    let escolher: (String) -> Void

    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach(itens, id: \.self) { texto in
                    Button {
                        escolher(texto)
                    } label: {
                        Label(texto, systemImage: "arrow.turn.down.right")
                            .font(.footnote)
                            .lineLimit(1)
                            .padding(.horizontal, 10)
                            .padding(.vertical, 6)
                            .background(Color(.secondarySystemFill), in: Capsule())
                    }
                    .buttonStyle(.plain)
                }
            }
        }
        .accessibilityIdentifier("sugestoesIA")
    }
}

// MARK: - Regra

/// Regra que a IA propôs para o Aprendizado: só vale para as próximas peças depois de salva aqui (ou na web).
struct CartaoRegraView: View {
    @Environment(AppModel.self) private var app
    let parte: ParteChat
    let conversa: Int?

    @State private var estado: String?
    @State private var erro: String?
    @State private var enviando = false

    var body: some View {
        let atual = estado ?? parte.estado ?? "proposta"
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: atual == "salva" ? "checkmark.circle.fill" : "bookmark")
                .foregroundStyle(atual == "descartada" ? Color.secondary : Color.accentColor)
                .frame(width: 32, height: 32)
                .background(Color.accentColor.opacity(atual == "descartada" ? 0.05 : 0.12),
                            in: RoundedRectangle(cornerRadius: 8, style: .continuous))
            VStack(alignment: .leading, spacing: 4) {
                Text(parte.texto ?? "").font(.footnote.weight(.medium))
                Text(atual == "salva" ? "Salva no Aprendizado: vale para as próximas peças"
                     : atual == "descartada" ? "Regra descartada" : "Regra para as próximas peças · \(parte.escopo ?? "Geral")")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                if atual == "proposta", conversa != nil {
                    HStack(spacing: 8) {
                        Button("Salvar") { Task { await agir("salvar") } }
                            .buttonStyle(.borderedProminent)
                            .accessibilityIdentifier("salvarRegraChat")
                        Button("Descartar") { Task { await agir("descartar") } }
                            .buttonStyle(.bordered)
                    }
                    .controlSize(.small)
                    .disabled(enviando)
                    .padding(.top, 2)
                }
                if let erro {
                    Text(erro).font(.caption).foregroundStyle(.red)
                }
            }
            Spacer(minLength: 0)
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color(.secondarySystemBackground), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
    }

    private func agir(_ acao: String) async {
        guard let api = app.api, let conversa, let id = parte.id else { return }
        enviando = true
        defer { enviando = false }
        do {
            let r = try await api.regraChat(conversa: conversa, regra: id, acao: acao)
            estado = r.estado
            erro = nil
        } catch {
            erro = error.localizedDescription
        }
    }
}

// MARK: - Peça

/// Peça pedida pelo chat: acompanha a geração no processo (a cada 4 s) e mostra o PDF e o Word quando a versão
/// esperada fica pronta. A geração é a mesma do botão das intimações.
struct CartaoPecaView: View {
    @Environment(AppModel.self) private var app
    let parte: ParteChat

    @State private var detalhe: DetalheProcesso?
    @State private var erroCarga: String?

    private enum Estado {
        case carregando
        case gerando(String)
        case arquivos(versao: Int, pdf: Arquivo?, docx: Arquivo?)
        case aviso(String)
        case erro(String)
    }

    /// Nome da peça no cartão: a frase que a IA escreveu sobre ela.
    private var nome: String {
        if let resumo = parte.resumo, !resumo.isEmpty { return resumo }
        return parte.modo == "nova_versao" ? "Nova versão da peça" : "Peça"
    }

    private var estado: Estado {
        if parte.estado == "erro" { return .erro(parte.erro ?? "A geração não começou.") }
        guard parte.processoId != nil else { return .aviso("Abra o processo para ver a peça.") }
        guard let d = detalhe else { return .carregando }
        let p = d.processo
        let andamento = Situacao.andamento.contains(p.status)
        let alvo = parte.versaoEsperada ?? (andamento ? nil : p.versao)
        if let alvo {
            if let v = d.versoes.first(where: { $0.versao == alvo }) {
                let pdf = v.arquivos.first { $0.tipo == "peca_pdf" }
                let docx = v.arquivos.first { $0.tipo == "peca_docx" }
                if pdf != nil || docx != nil { return .arquivos(versao: alvo, pdf: pdf, docx: docx) }
                let motivo = alvo == p.versao ? (d.resultado.motivoSemPeca ?? "") : ""
                return .aviso(motivo.isEmpty ? "Sem peça a protocolar." : "Sem peça a protocolar: \(motivo)")
            }
            if alvo == p.versao, !andamento, let pdf = p.peca {
                return .arquivos(versao: alvo, pdf: pdf, docx: p.arquivos.first { $0.tipo == "peca_docx" })
            }
        }
        if andamento { return .gerando(p.mensagem) }
        if p.status == "erro" { return .erro("A geração falhou: " + (p.mensagem.isEmpty ? "tente de novo." : p.mensagem)) }
        if p.status == "cancelado" { return .aviso("A geração foi cancelada.") }
        return .gerando("")
    }

    private var terminou: Bool {
        switch estado {
        case .carregando, .gerando: return false
        default: return true
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 10) {
                icone
                VStack(alignment: .leading, spacing: 1) {
                    Text(nome).font(.subheadline.weight(.semibold)).lineLimit(2)
                    situacao
                }
                Spacer(minLength: 4)
                if let pid = parte.processoId {
                    NavigationLink {
                        ProcessoView(id: pid)
                    } label: {
                        Image(systemName: "arrow.up.right.square").foregroundStyle(.secondary)
                    }
                    .accessibilityLabel("Abrir o processo")
                }
            }
            arquivos
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color(.secondarySystemBackground), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
        .task(id: parte) { await acompanhar() }
    }

    private func quadro<C: View>(_ fundo: Color, @ViewBuilder _ conteudo: () -> C) -> some View {
        conteudo()
            .frame(width: 32, height: 32)
            .background(fundo, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
    }

    @ViewBuilder
    private var icone: some View {
        switch estado {
        case .carregando, .gerando:
            quadro(Color(.tertiarySystemFill)) { ProgressView().controlSize(.small) }
        case let .arquivos(_, pdf, _):
            quadro(pdf != nil ? Color.red : Color.blue) {
                Text(pdf != nil ? "PDF" : "DOCX").font(.system(size: 9, weight: .bold)).foregroundStyle(.white)
            }
        case .aviso:
            quadro(Color(.tertiarySystemFill)) { Image(systemName: "doc.text").foregroundStyle(.secondary) }
        case .erro:
            quadro(Color.red.opacity(0.12)) { Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.red) }
        }
    }

    @ViewBuilder
    private var situacao: some View {
        let numero = parte.numero ?? detalhe?.processo.numero ?? ""
        let versao = parte.versaoEsperada.map { "Peça v\($0)" } ?? "Peça"
        switch estado {
        case .carregando:
            Text(erroCarga ?? "Consultando o processo…").font(.caption).foregroundStyle(.secondary).lineLimit(2)
        case let .gerando(mensagem):
            Text(mensagem.isEmpty ? "Gerando a peça…" : "Gerando a peça · \(mensagem)")
                .font(.caption)
                .foregroundStyle(.secondary)
                .lineLimit(2)
                .accessibilityIdentifier("pecaGerando")
        case .arquivos:
            Text(([versao, numero].filter { !$0.isEmpty } + ["pronta"]).joined(separator: " · "))
                .font(.caption.monospacedDigit())
                .foregroundStyle(.secondary)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
        case let .aviso(texto):
            Text(texto).font(.caption).foregroundStyle(.secondary).lineLimit(3)
        case let .erro(texto):
            Text(texto).font(.caption).foregroundStyle(.red).lineLimit(4)
        }
    }

    @ViewBuilder
    private var arquivos: some View {
        switch estado {
        case let .arquivos(versao, pdf, docx):
            if let api = app.api {
                HStack(spacing: 8) {
                    if let pdf {
                        NavigationLink {
                            ArquivoView(titulo: "Peça · versão \(versao)", nome: pdf.nome, endereco: api.urlArquivo(pdf.caminho))
                        } label: {
                            botaoArquivo("PDF", icone: "doc.richtext")
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("abrirPecaChat")
                    }
                    if let docx {
                        NavigationLink {
                            ArquivoView(titulo: "Peça · versão \(versao) (Word)", nome: docx.nome,
                                        endereco: api.urlArquivo(docx.caminho))
                        } label: {
                            botaoArquivo("Word", icone: "doc")
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("abrirWordChat")
                    }
                }
                .padding(.leading, 42)
            }
        default:
            EmptyView()
        }
    }

    private func botaoArquivo(_ tipo: String, icone: String) -> some View {
        Label(tipo, systemImage: icone)
            .font(.footnote.weight(.medium))
            .padding(.horizontal, 10)
            .padding(.vertical, 5)
            .foregroundStyle(Color.accentColor)
            .background(Color.accentColor.opacity(0.12), in: Capsule())
    }

    private func acompanhar() async {
        guard parte.estado != "erro", let pid = parte.processoId, let api = app.api else { return }
        while !Task.isCancelled {
            do {
                detalhe = try await api.processo(pid)
                erroCarga = nil
            } catch {
                if Task.isCancelled { return }
                erroCarga = error.localizedDescription
            }
            if terminou { return }
            try? await Task.sleep(for: .seconds(4))
        }
    }
}

// MARK: - Resumo do dia

/// Estado vazio do chat: intimações novas, prazos e peças prontas. Tocar num item abre o processo.
struct ResumoDiaView: View {
    let resumo: ResumoDia

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text(resumo.data.map { "Resumo de \($0)" } ?? "Resumo do dia").font(.headline)
            if resumo.vazio {
                Text("Nenhuma intimação nova, prazo próximo ou peça pronta para conferir.")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
            } else {
                grupo("Intimações novas", icone: "tray.and.arrow.down", resumo.novas)
                grupo("Prazos", icone: "calendar", resumo.prazos)
                grupo("Peças prontas", icone: "doc.text", resumo.prontas)
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color(.secondarySystemBackground), in: RoundedRectangle(cornerRadius: 16, style: .continuous))
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("resumoDia")
    }

    @ViewBuilder
    private func grupo(_ titulo: String, icone: String, _ g: ResumoDia.Grupo) -> some View {
        if g.total > 0 {
            let mostrados = Array(g.itens.prefix(5))
            VStack(alignment: .leading, spacing: 8) {
                Label("\(titulo) · \(g.total)", systemImage: icone).font(.subheadline.weight(.semibold))
                ForEach(mostrados, id: \.self) { item in
                    NavigationLink {
                        ProcessoView(id: item.id)
                    } label: {
                        HStack(alignment: .firstTextBaseline, spacing: 8) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(item.numero).font(.footnote.monospacedDigit().weight(.medium))
                                if let d = item.detalhe, !d.isEmpty {
                                    Text(d).font(.caption).foregroundStyle(.secondary).lineLimit(2)
                                }
                            }
                            .multilineTextAlignment(.leading)
                            Spacer(minLength: 4)
                            if let prazo = item.prazo, !prazo.isEmpty {
                                Text(prazo).font(.caption.weight(.medium)).foregroundStyle(.orange)
                            }
                            Image(systemName: "chevron.right").font(.caption2).foregroundStyle(.tertiary)
                        }
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("resumo-\(item.numero)")
                }
                if g.total > mostrados.count {
                    Text("e mais \(g.total - mostrados.count)").font(.caption).foregroundStyle(.secondary)
                }
            }
        }
    }
}

// MARK: - Sugestões do @

struct ListaMencoesView: View {
    let itens: [ItemMencao]
    let escolher: (ItemMencao) -> Void

    var body: some View {
        VStack(spacing: 0) {
            ForEach(itens) { item in
                Button {
                    escolher(item)
                } label: {
                    HStack(spacing: 10) {
                        Image(systemName: item.tipo == "sistema" ? "building.columns" : "folder")
                            .foregroundStyle(Color.accentColor)
                            .frame(width: 22)
                        VStack(alignment: .leading, spacing: 1) {
                            Text(item.rotulo).font(.subheadline.weight(.medium)).lineLimit(1)
                            if let d = item.detalhe, !d.isEmpty {
                                Text(d).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                            }
                        }
                        Spacer(minLength: 0)
                    }
                    .padding(.horizontal, 12)
                    .padding(.vertical, 8)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("mencao-\(item.rotulo)")
                if item.id != itens.last?.id {
                    Divider().padding(.leading, 44)
                }
            }
        }
        .background(Color(.systemBackground), in: RoundedRectangle(cornerRadius: 14, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: 14, style: .continuous).stroke(Color(.separator), lineWidth: 0.5)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("sugestoesMencao")
    }
}

/// Etiquetas em linhas que quebram, alinhadas à direita (como as do balão do usuário).
struct EtiquetasLayout: Layout {
    var espaco: CGFloat = 6

    private struct Linha {
        var indices: [Int] = []
        var largura: CGFloat = 0
        var altura: CGFloat = 0
    }

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let linhas = organizar(largura: proposal.width ?? .infinity, subviews: subviews)
        let largura = linhas.map(\.largura).max() ?? 0
        let altura = linhas.map(\.altura).reduce(0, +) + espaco * CGFloat(max(linhas.count - 1, 0))
        return CGSize(width: largura, height: altura)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        var y = bounds.minY
        for linha in organizar(largura: bounds.width, subviews: subviews) {
            var x = bounds.maxX - linha.largura
            for i in linha.indices {
                let t = subviews[i].sizeThatFits(.unspecified)
                let largura = min(t.width, bounds.width)
                subviews[i].place(at: CGPoint(x: x, y: y), proposal: ProposedViewSize(width: largura, height: t.height))
                x += largura + espaco
            }
            y += linha.altura + espaco
        }
    }

    private func organizar(largura: CGFloat, subviews: Subviews) -> [Linha] {
        var linhas: [Linha] = []
        var atual = Linha()
        for i in subviews.indices {
            let t = subviews[i].sizeThatFits(.unspecified)
            let w = min(t.width, largura)
            if !atual.indices.isEmpty && atual.largura + espaco + w > largura {
                linhas.append(atual)
                atual = Linha()
            }
            atual.largura += (atual.indices.isEmpty ? 0 : espaco) + w
            atual.altura = max(atual.altura, t.height)
            atual.indices.append(i)
        }
        if !atual.indices.isEmpty { linhas.append(atual) }
        return linhas
    }
}

// MARK: - Escaneamento de documentos

/// Câmera de documentos do iOS (VisionKit). As páginas viram um PDF ("Documento escaneado.pdf").
struct ScannerDocumentos: UIViewControllerRepresentable {
    let concluir: ([UIImage]) -> Void
    let cancelar: () -> Void

    func makeCoordinator() -> Coordenador { Coordenador(concluir: concluir, cancelar: cancelar) }

    func makeUIViewController(context: Context) -> VNDocumentCameraViewController {
        let c = VNDocumentCameraViewController()
        c.delegate = context.coordinator
        return c
    }

    func updateUIViewController(_ controller: VNDocumentCameraViewController, context: Context) {}

    @MainActor
    final class Coordenador: NSObject, VNDocumentCameraViewControllerDelegate {
        let concluir: ([UIImage]) -> Void
        let cancelar: () -> Void

        init(concluir: @escaping ([UIImage]) -> Void, cancelar: @escaping () -> Void) {
            self.concluir = concluir
            self.cancelar = cancelar
        }

        func documentCameraViewController(_ controller: VNDocumentCameraViewController, didFinishWith scan: VNDocumentCameraScan) {
            concluir((0..<scan.pageCount).map { scan.imageOfPage(at: $0) })
        }

        func documentCameraViewControllerDidCancel(_ controller: VNDocumentCameraViewController) {
            cancelar()
        }

        func documentCameraViewController(_ controller: VNDocumentCameraViewController, didFailWithError error: Error) {
            cancelar()
        }
    }
}

/// Fotos e páginas escaneadas preparadas para o envio (fora da thread principal).
enum ImagensChat {
    /// Foto da galeria em JPEG, com no máximo 2.400 px no lado maior.
    static func jpeg(_ dados: Data) -> Data? {
        guard let imagem = UIImage(data: dados) else { return nil }
        return reduzir(imagem, lado: 2400).jpegData(compressionQuality: 0.8)
    }

    /// PDF com uma página por imagem, na largura de uma folha A4 (595 pt).
    static func pdf(_ paginas: [UIImage]) -> Data {
        let largura: CGFloat = 595
        let renderizador = UIGraphicsPDFRenderer(bounds: CGRect(x: 0, y: 0, width: largura, height: 842))
        return renderizador.pdfData { contexto in
            for pagina in paginas {
                var imagem = reduzir(pagina, lado: 2000)
                if let jpeg = imagem.jpegData(compressionQuality: 0.7), let comprimida = UIImage(data: jpeg) {
                    imagem = comprimida
                }
                let altura = largura * imagem.size.height / max(imagem.size.width, 1)
                let area = CGRect(x: 0, y: 0, width: largura, height: altura)
                contexto.beginPage(withBounds: area, pageInfo: [:])
                imagem.draw(in: area)
            }
        }
    }

    static func reduzir(_ imagem: UIImage, lado: CGFloat) -> UIImage {
        let maior = max(imagem.size.width, imagem.size.height)
        guard maior > lado, maior > 0 else { return imagem }
        let escala = lado / maior
        let tamanho = CGSize(width: (imagem.size.width * escala).rounded(), height: (imagem.size.height * escala).rounded())
        let formato = UIGraphicsImageRendererFormat.default()
        formato.scale = 1
        return UIGraphicsImageRenderer(size: tamanho, format: formato).image { _ in
            imagem.draw(in: CGRect(origin: .zero, size: tamanho))
        }
    }
}
