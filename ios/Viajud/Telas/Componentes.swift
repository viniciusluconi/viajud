import PDFKit
import SwiftUI
import UIKit

extension Tom {
    var cor: Color {
        switch self {
        case .neutro: .secondary
        case .andamento: .blue
        case .sucesso: .green
        case .atencao: .orange
        case .erro: .red
        case .novo: .indigo
        }
    }
}

/// Selo da situação do processo, como na versão web.
struct SeloSituacao: View {
    let estado: String

    var body: some View {
        let tom = Situacao.tom(estado)
        HStack(spacing: 4) {
            if tom == .andamento {
                ProgressView().controlSize(.mini)
            }
            Text(Situacao.rotulo(estado))
        }
        .font(.caption.weight(.medium))
        .padding(.horizontal, 8)
        .padding(.vertical, 3)
        .foregroundStyle(tom.cor)
        .background(tom.cor.opacity(0.12), in: Capsule())
        .accessibilityIdentifier("situacao")
    }
}

struct BotaoCopiar: View {
    let texto: String
    var rotulo = "Copiar"
    @State private var copiado = false

    var body: some View {
        Button {
            UIPasteboard.general.string = texto
            copiado = true
            Task {
                try? await Task.sleep(for: .seconds(2))
                copiado = false
            }
        } label: {
            Label(copiado ? "Copiado" : rotulo, systemImage: copiado ? "checkmark" : "doc.on.doc")
        }
        .sensoryFeedback(.success, trigger: copiado)
    }
}

/// Linha "rótulo: valor" das fichas.
struct LinhaInfo: View {
    let rotulo: String
    let valor: String?

    var body: some View {
        if let valor, !valor.isEmpty {
            LabeledContent(rotulo) {
                Text(valor).multilineTextAlignment(.trailing).textSelection(.enabled)
            }
        }
    }
}

struct PDFKitView: UIViewRepresentable {
    let documento: PDFDocument

    func makeUIView(context: Context) -> PDFView {
        let v = PDFView()
        v.autoScales = true
        v.displayMode = .singlePageContinuous
        v.displayDirection = .vertical
        v.backgroundColor = .secondarySystemBackground
        v.document = documento
        v.accessibilityIdentifier = "visualizadorPDF"
        return v
    }

    func updateUIView(_ v: PDFView, context: Context) {
        if v.document !== documento {
            v.document = documento
        }
    }
}

/// Baixa um arquivo do servidor (com a sessão do app) e o mostra: PDF no PDFKit, texto na tela, e o restante para
/// abrir ou compartilhar com outro aplicativo.
struct ArquivoView: View {
    @Environment(AppModel.self) private var modelo
    let titulo: String
    let nome: String
    let endereco: URL
    var embutido = false

    @State private var estado: Estado = .carregando

    enum Estado {
        case carregando
        case pdf(PDFDocument, URL)
        case texto(String, URL)
        case outro(URL)
        case erro(String)
    }

    var body: some View {
        Group {
            switch estado {
            case .carregando:
                ProgressView("Baixando \(nome)…").frame(maxWidth: .infinity, maxHeight: .infinity)
            case let .pdf(doc, _):
                PDFKitView(documento: doc)
            case let .texto(t, _):
                ScrollView {
                    Text(t)
                        .font(.callout)
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding()
                }
            case let .outro(url):
                ContentUnavailableView {
                    Label(nome, systemImage: "doc")
                } description: {
                    Text("Este arquivo abre em outro aplicativo.")
                } actions: {
                    ShareLink("Abrir ou compartilhar", item: url)
                }
            case let .erro(msg):
                ContentUnavailableView {
                    Label("Não foi possível abrir", systemImage: "exclamationmark.triangle")
                } description: {
                    Text(msg)
                } actions: {
                    Button("Tentar de novo") { Task { await carregar() } }
                }
            }
        }
        .navigationTitle(embutido ? "" : titulo)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            if !embutido, let url = arquivoLocal {
                ToolbarItem(placement: .topBarTrailing) {
                    ShareLink(item: url) { Label("Compartilhar", systemImage: "square.and.arrow.up") }
                }
            }
        }
        .task(id: endereco) { await carregar() }
    }

    private var arquivoLocal: URL? {
        switch estado {
        case let .pdf(_, u), let .texto(_, u), let .outro(u): u
        default: nil
        }
    }

    private func carregar() async {
        guard let api = modelo.api else { return }
        estado = .carregando
        do {
            let dados = try await api.baixar(endereco)
            let pasta = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
            try FileManager.default.createDirectory(at: pasta, withIntermediateDirectories: true)
            let local = pasta.appendingPathComponent(nome.isEmpty ? "arquivo" : nome)
            try dados.write(to: local)
            let ext = local.pathExtension.lowercased()
            if let doc = PDFDocument(data: dados), ext == "pdf" || dados.starts(with: Array("%PDF".utf8)) {
                estado = .pdf(doc, local)
            } else if ["md", "txt"].contains(ext), let t = String(data: dados, encoding: .utf8) {
                estado = .texto(t, local)
            } else {
                estado = .outro(local)
            }
        } catch {
            estado = .erro(error.localizedDescription)
        }
    }
}
