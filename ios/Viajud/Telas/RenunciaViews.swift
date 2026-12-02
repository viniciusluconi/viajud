import SwiftUI

/// Renúncia de prazo pelo app, com a mesma confirmação da versão web. Projudi: uma intimação por vez (`chave`).
/// eproc (`chave` nil): todos os prazos do processo, pelo evento "Renúncia ao Prazo" (ou "Ciência, com Renúncia ao
/// Prazo", no DJEN). Quem abre o tribunal e lança a renúncia é o servidor.
struct RenunciaView: View {
    @Environment(AppModel.self) private var app
    @Environment(\.dismiss) private var fechar
    let processo: Processo
    let chave: String?
    /// Recebe o aviso para a página do processo depois que o pedido entrou na fila.
    let concluir: (String) -> Void

    @State private var previa: PreviaRenuncia?
    @State private var recusa: String?
    @State private var cientePendencia = false
    @State private var enviando = false
    @State private var erro: String?

    private var eproc: Bool { chave == nil }

    var body: some View {
        NavigationStack {
            Group {
                if let recusa {
                    ContentUnavailableView {
                        Label("Renúncia indisponível", systemImage: "exclamationmark.triangle")
                    } description: {
                        Text(processo.numero).font(.callout.monospacedDigit())
                        Text(recusa)
                    }
                } else if let previa {
                    formulario(previa)
                } else {
                    VStack(spacing: 12) {
                        ProgressView()
                        Text(eproc ? "Conferindo os prazos…" : "Conferindo a intimação…").foregroundStyle(.secondary)
                    }
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                }
            }
            .navigationTitle(eproc ? "Renunciar prazo no eproc" : "Renunciar prazo no Projudi")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancelar") { fechar() }.disabled(enviando) }
            }
            .interactiveDismissDisabled(enviando)
            .task { await carregar() }
        }
    }

    private func formulario(_ p: PreviaRenuncia) -> some View {
        let varios = p.prazos.count > 1
        return Form {
            Section {
                Text(p.numero ?? processo.numero).font(.headline.monospacedDigit())
                if let ato = p.ato {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(ato.evento ?? "(sem descrição)").font(.subheadline.weight(.semibold))
                        if let partes = ato.partes { Text(partes).font(.footnote) }
                        Group {
                            LinhaInfo(rotulo: "Enviada em", valor: Datas.dia(ato.dataEnvio))
                            LinhaInfo(rotulo: "Destinatário", valor: ato.destino)
                        }
                        .font(.footnote)
                    }
                }
                ForEach(p.prazos, id: \.seq) { prazo in
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Evento \(prazo.seq.map(String.init) ?? "?")" + (prazo.pendente ? " · ainda não aberta" : ""))
                            .font(.subheadline.weight(.medium))
                        if !prazo.detalhe.isEmpty { Text(prazo.detalhe).font(.caption).foregroundStyle(.secondary) }
                    }
                }
                if !p.justificativa.isEmpty { Text(p.justificativa).font(.callout) }
            } header: {
                Text(eproc ? (varios ? "Prazos a renunciar (todos os \(p.prazos.count) deste processo)" : "Prazo a renunciar")
                           : "Intimação")
            }

            if p.restantes > 0 || p.outrasSemCiencia > 0 || p.abrir {
                Section {
                    if p.restantes > 0 {
                        Text("Este processo tem mais \(p.restantes) \(p.restantes == 1 ? "intimação" : "intimações"). Cada prazo é renunciado separadamente.")
                            .font(.footnote)
                    }
                    if p.outrasSemCiencia > 0 {
                        aviso("Ao abrir esta intimação, o Projudi pode dar ciência também de \(p.outrasSemCiencia == 1 ? "outra intimação" : "outras \(p.outrasSemCiencia) intimações") deste processo. O prazo passa a correr.")
                    }
                    if p.abrir {
                        aviso("Há intimação que ainda não foi aberta no eproc. O sistema abre o prazo e, em seguida, lança a renúncia. Se o eproc não permitir abrir (DJEN), usa o evento “Ciência, com Renúncia ao Prazo”; se o formulário não mostrar o prazo, nada é enviado.")
                    }
                }
            }

            if p.conferirCliente {
                Section {
                    aviso(p.dependeDoCliente ? "A análise indicou que ainda há uma decisão ou informação pendente do cliente."
                                             : "A análise não registrou se ainda há pendência do cliente.")
                    Toggle("Conferi essa pendência e confirmo que posso renunciar \(varios ? "a estes prazos" : "a este prazo").",
                           isOn: $cientePendencia)
                        .accessibilityIdentifier("cientePendencia")
                }
            }

            Section {
                Button {
                    Task { await enviar(p) }
                } label: {
                    HStack {
                        Spacer()
                        if enviando { ProgressView().tint(.white) } else {
                            Label(varios ? "Confirmar renúncia dos prazos" : "Confirmar renúncia deste prazo",
                                  systemImage: "calendar.badge.minus").labelStyle(.titleAndIcon)
                        }
                        Spacer()
                    }
                }
                .buttonStyle(.borderedProminent)
                .disabled(enviando || (p.conferirCliente && !cientePendencia))
                .listRowInsets(EdgeInsets(top: 8, leading: 16, bottom: 8, trailing: 16))
                .accessibilityIdentifier("confirmarRenuncia")
                if let erro {
                    Label(erro, systemImage: "xmark.octagon.fill").labelStyle(.titleAndIcon).font(.footnote).foregroundStyle(.red)
                }
            } footer: {
                Text(eproc
                     ? "Ao confirmar, você autoriza lançar no eproc, pela conta do advogado, o evento “Renúncia ao Prazo”, sem documentos, encerrando \(varios ? "os prazos acima" : "o prazo acima")." + (p.temPeca ? " A peça gerada ficará disponível para consulta, mas não será protocolada." : "")
                     : "Ao confirmar, você autoriza abrir esta intimação no Projudi e encerrar o prazo dela." + (p.temPeca ? " A peça gerada ficará disponível para consulta." : ""))
            }
        }
        .disabled(enviando)
    }

    private func aviso(_ texto: String) -> some View {
        Label(texto, systemImage: "exclamationmark.triangle.fill")
            .labelStyle(.titleAndIcon)
            .font(.footnote)
            .foregroundStyle(.orange)
    }

    private func carregar() async {
        guard let api = app.api else { return }
        do {
            let p: PreviaRenuncia
            if let chave {
                p = try await api.previaRenunciaProjudi(processo.id, chave: chave)
            } else {
                p = try await api.previaRenunciaEproc(processo.id)
            }
            if let motivo = p.motivo { recusa = motivo } else { previa = p }
        } catch {
            if !Task.isCancelled { recusa = error.localizedDescription }
        }
    }

    private func enviar(_ p: PreviaRenuncia) async {
        guard let api = app.api else { return }
        enviando = true
        erro = nil
        defer { enviando = false }
        do {
            if eproc {
                try await api.renunciarEproc(p, confirmarPendencia: cientePendencia)
            } else {
                try await api.renunciarProjudi(p, confirmarPendencia: cientePendencia)
            }
            concluir("Renúncia na fila. Acompanhe a situação na página do processo.")
            fechar()
        } catch {
            erro = error.localizedDescription + " Confira a situação do processo antes de tentar novamente."
        }
    }
}

/// Resultado incerto (a conexão caiu depois do envio): registrar o número do protocolo/evento conferido no tribunal ou
/// liberar um novo envio depois de conferir que nada entrou. Mesmas rotas da versão web.
struct ConferenciaView: View {
    @Environment(AppModel.self) private var app
    @Environment(\.dismiss) private var fechar
    let processo: Processo
    let registro: RegistroProtocolo
    /// Renúncia do Projudi (rota própria); no eproc, a renúncia usa a rota dos protocolos.
    let renunciaProjudi: Bool
    let concluir: (String) -> Void

    @State private var numero = ""
    @State private var enviando = false
    @State private var confirmandoLiberar = false
    @State private var erro: String?

    private var eproc: Bool { Sistemas.ehEproc(processo.sistema) }
    private var ehRenuncia: Bool { renunciaProjudi || registro.renuncia }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Text(processo.numero).font(.headline.monospacedDigit())
                    if let m = registro.mensagem, !m.isEmpty { Text(m).font(.callout) }
                } footer: {
                    Text("Abra o processo no \(eproc ? "eproc" : "Projudi") e confira se \(ehRenuncia ? "a renúncia" : "o movimento") foi registrad\(ehRenuncia ? "a" : "o").")
                }
                Section {
                    TextField(eproc ? "Número do evento nos autos" : "Número do protocolo ou a mensagem do Projudi", text: $numero,
                              axis: .vertical)
                        .keyboardType(eproc ? .numberPad : .default)
                        .accessibilityIdentifier("numeroConferido")
                    Button {
                        Task { await registrar(numero) }
                    } label: {
                        Label("Registrar", systemImage: "checkmark.seal").labelStyle(.titleAndIcon)
                    }
                    .disabled(enviando || numero.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                } header: {
                    Text(eproc ? "Registrar o evento \(ehRenuncia ? "da renúncia" : "da petição")" : "Registrar o protocolo do Projudi")
                }
                Section {
                    Button(role: .destructive) {
                        confirmandoLiberar = true
                    } label: {
                        Label(ehRenuncia ? "Conferi: a renúncia não foi feita" : "Conferi: o movimento não foi feito",
                              systemImage: "arrow.uturn.backward").labelStyle(.titleAndIcon)
                    }
                    .disabled(enviando)
                } footer: {
                    Text("Isso libera um novo envio.")
                }
                if let erro {
                    Label(erro, systemImage: "xmark.octagon.fill").labelStyle(.titleAndIcon).font(.footnote).foregroundStyle(.red)
                }
            }
            .navigationTitle(ehRenuncia ? "Conferir renúncia" : "Conferir protocolo")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Fechar") { fechar() }.disabled(enviando) }
            }
            .confirmationDialog("Você abriu o processo no tribunal e confirmou que \(ehRenuncia ? "a renúncia não foi registrada" : "o movimento não foi concluído")?",
                                isPresented: $confirmandoLiberar, titleVisibility: .visible) {
                Button("Liberar novo envio", role: .destructive) { Task { await registrar(nil) } }
            }
        }
    }

    private func registrar(_ confirmacao: String?) async {
        guard let api = app.api else { return }
        enviando = true
        erro = nil
        defer { enviando = false }
        do {
            try await api.conferirRegistro(processo: processo.id, registro: registro.id, renunciaProjudi: renunciaProjudi,
                                           confirmacao: confirmacao?.trimmingCharacters(in: .whitespacesAndNewlines))
            concluir("Conferência registrada.")
            fechar()
        } catch {
            erro = error.localizedDescription
        }
    }
}
