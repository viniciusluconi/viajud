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
                    .textSelection(.enabled)
                    .padding(.horizontal, 14)
                    .padding(.vertical, 10)
                    .background(Color(.secondarySystemBackground), in: RoundedRectangle(cornerRadius: 18, style: .continuous))
                    .accessibilityIdentifier("mensagemUsuario")
            }
        }
        .frame(maxWidth: .infinity, alignment: .trailing)
        .padding(.leading, 40)
    }
}

/// Resposta da IA: texto corrido (Markdown simples), consultas agrupadas, cartão da peça, erros e avisos.
struct MensagemAssistenteView: View {
    let mensagem: MensagemChat
    let respondendo: Bool
    let conversa: Int?

    var body: some View {
        let blocos = BlocoChat.agrupar(mensagem.partes)
        VStack(alignment: .leading, spacing: 10) {
            ForEach(blocos) { b in
                bloco(b, ultimo: b.id == blocos.last?.id)
            }
            if respondendo && blocos.isEmpty {
                HStack(spacing: 8) {
                    ProgressView().controlSize(.small)
                    Text("Pensando…").font(.subheadline).foregroundStyle(.secondary)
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
                .font(.callout)
                .foregroundStyle(.red)
        case let .aviso(t):
            Label(t, systemImage: "info.circle")
                .font(.callout)
                .foregroundStyle(.orange)
        case let .proposta(resumo):
            Label("Proposta de peça: \(resumo)", systemImage: "doc.badge.ellipsis")
                .font(.callout)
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

    private var titulo: String {
        if parte.modo == "nova_versao", let n = parte.versaoEsperada { return "Peça · versão \(n)" }
        return "Peça"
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
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 8) {
                Image(systemName: "doc.text.fill").foregroundStyle(Color.accentColor)
                Text(titulo).font(.subheadline.weight(.semibold))
                Spacer(minLength: 4)
                if let numero = parte.numero ?? detalhe?.processo.numero, !numero.isEmpty {
                    Text(numero)
                        .font(.caption.monospacedDigit())
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                        .minimumScaleFactor(0.8)
                }
            }
            if let resumo = parte.resumo, !resumo.isEmpty {
                Text(resumo).font(.callout)
            }
            conteudo
            if let pid = parte.processoId {
                NavigationLink {
                    ProcessoView(id: pid)
                } label: {
                    Label("Abrir o processo", systemImage: "arrow.up.right.square").font(.footnote)
                }
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color(.secondarySystemBackground), in: RoundedRectangle(cornerRadius: 14, style: .continuous))
        .task(id: parte) { await acompanhar() }
    }

    @ViewBuilder
    private var conteudo: some View {
        switch estado {
        case .carregando:
            HStack(spacing: 6) {
                ProgressView().controlSize(.small)
                Text(erroCarga ?? "Consultando o processo…")
            }
            .font(.footnote)
            .foregroundStyle(.secondary)
        case let .gerando(mensagem):
            HStack(alignment: .top, spacing: 8) {
                ProgressView().controlSize(.small)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Gerando a peça…").font(.footnote.weight(.medium))
                    if !mensagem.isEmpty {
                        Text(mensagem).font(.caption).foregroundStyle(.secondary)
                    }
                }
            }
            .accessibilityIdentifier("pecaGerando")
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
            }
        case let .aviso(texto):
            Text(texto).font(.footnote).foregroundStyle(.secondary)
        case let .erro(texto):
            Label(texto, systemImage: "exclamationmark.triangle.fill")
                .font(.footnote)
                .foregroundStyle(.red)
        }
    }

    private func botaoArquivo(_ tipo: String, icone: String) -> some View {
        Label(tipo, systemImage: icone)
            .font(.subheadline.weight(.medium))
            .padding(.horizontal, 12)
            .padding(.vertical, 7)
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
