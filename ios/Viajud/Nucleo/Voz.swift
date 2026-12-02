import AVFoundation
import Foundation
import Observation
import Speech

/// Ditado da mensagem do chat, transcrito no próprio iPhone pelo reconhecimento de fala da Apple em português.
/// O áudio não sai do aparelho: o pedido exige o reconhecimento local (`requiresOnDeviceRecognition`) e, quando o
/// aparelho não o oferece, o ditado não começa. O texto vai aparecendo no campo para a pessoa conferir antes de enviar.
@MainActor
@Observable
final class Ditado {
    private(set) var gravando = false
    var erro: String?

    @ObservationIgnored private var motor: AVAudioEngine?
    @ObservationIgnored private var pedido: SFSpeechAudioBufferRecognitionRequest?
    @ObservationIgnored private var tarefa: SFSpeechRecognitionTask?
    @ObservationIgnored private var reconhecedor: SFSpeechRecognizer?
    @ObservationIgnored private var aoReconhecer: ((String) -> Void)?
    /// Número do ditado atual: resultados atrasados de um ditado anterior são descartados.
    @ObservationIgnored private var rodada = 0

    /// Toque no microfone: começa a ditar ou para.
    func alternar(textoAtual: String, aoReconhecer: @escaping (String) -> Void) async {
        if gravando {
            parar()
        } else {
            await comecar(textoAtual: textoAtual, aoReconhecer: aoReconhecer)
        }
    }

    func comecar(textoAtual: String, aoReconhecer: @escaping (String) -> Void) async {
        guard !gravando else { return }
        erro = nil
        guard await Self.permissaoFala() else {
            erro = "Para ditar, permita o reconhecimento de fala em Ajustes › Viajud."
            return
        }
        guard await AVAudioApplication.requestRecordPermission() else {
            erro = "Para ditar, permita o uso do microfone em Ajustes › Viajud."
            return
        }
        guard let r = SFSpeechRecognizer(locale: Locale(identifier: "pt-BR")) else {
            erro = "O reconhecimento de fala em português não está disponível neste aparelho."
            return
        }
        guard r.supportsOnDeviceRecognition else {
            erro = "O reconhecimento de fala no próprio aparelho não está disponível para português neste iPhone "
                + "(confira o idioma do Ditado em Ajustes › Geral › Teclado). O Viajud não envia o áudio para "
                + "servidor nenhum; digite a mensagem."
            return
        }
        guard r.isAvailable else {
            erro = "O reconhecimento de fala está indisponível no momento. Tente de novo em instantes."
            return
        }

        let pedido = SFSpeechAudioBufferRecognitionRequest()
        pedido.requiresOnDeviceRecognition = true
        pedido.shouldReportPartialResults = true
        pedido.addsPunctuation = true
        pedido.taskHint = .dictation

        let motor = AVAudioEngine()
        do {
            let sessao = AVAudioSession.sharedInstance()
            try sessao.setCategory(.record, mode: .measurement, options: .duckOthers)
            try sessao.setActive(true, options: .notifyOthersOnDeactivation)
            guard Self.escutar(motor.inputNode, pedido: pedido) else {
                try? sessao.setActive(false, options: .notifyOthersOnDeactivation)
                erro = "Nenhum microfone disponível."
                return
            }
            motor.prepare()
            try motor.start()
        } catch {
            motor.inputNode.removeTap(onBus: 0)
            try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
            erro = "Não foi possível usar o microfone: \(error.localizedDescription)"
            return
        }

        rodada += 1
        let numero = rodada
        let base = textoAtual.trimmingCharacters(in: .whitespacesAndNewlines)
        let prefixo = base.isEmpty ? "" : base + " "
        self.motor = motor
        self.pedido = pedido
        self.reconhecedor = r
        self.aoReconhecer = aoReconhecer
        gravando = true
        tarefa = Self.reconhecer(r, pedido: pedido) { [weak self] texto, terminou in
            Task { @MainActor in
                self?.receber(texto, terminou: terminou, rodada: numero, prefixo: prefixo)
            }
        }
    }

    /// Para de ouvir. O reconhecedor ainda entrega o resultado final do que já foi dito.
    func parar() {
        guard gravando || motor != nil else { return }
        motor?.stop()
        motor?.inputNode.removeTap(onBus: 0)
        pedido?.endAudio()
        motor = nil
        pedido = nil
        gravando = false
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
    }

    /// Ao sair da tela: para e descarta o que ainda não foi reconhecido.
    func cancelar() {
        parar()
        tarefa?.cancel()
        tarefa = nil
        aoReconhecer = nil
        rodada += 1
    }

    private func receber(_ texto: String?, terminou: Bool, rodada numero: Int, prefixo: String) {
        guard numero == rodada else { return }
        if let texto, !texto.isEmpty { aoReconhecer?(prefixo + texto) }
        if terminou {
            parar()
            tarefa = nil
            reconhecedor = nil
        }
    }

    // As funções abaixo criam closures que rodam fora da thread principal (áudio e reconhecimento): ficam fora do
    // MainActor para não herdarem o isolamento da classe.

    nonisolated private static func permissaoFala() async -> Bool {
        switch SFSpeechRecognizer.authorizationStatus() {
        case .authorized: return true
        case .notDetermined:
            return await withCheckedContinuation { continuacao in
                SFSpeechRecognizer.requestAuthorization { status in
                    continuacao.resume(returning: status == .authorized)
                }
            }
        default: return false
        }
    }

    /// Liga o microfone ao pedido de reconhecimento. Falso quando não há entrada de áudio (ex.: simulador sem microfone).
    nonisolated private static func escutar(_ entrada: AVAudioInputNode, pedido: SFSpeechAudioBufferRecognitionRequest) -> Bool {
        let formato = entrada.outputFormat(forBus: 0)
        guard formato.channelCount > 0, formato.sampleRate > 0 else { return false }
        entrada.installTap(onBus: 0, bufferSize: 1024, format: formato) { buffer, _ in
            pedido.append(buffer)
        }
        return true
    }

    nonisolated private static func reconhecer(_ r: SFSpeechRecognizer, pedido: SFSpeechAudioBufferRecognitionRequest,
                                               resultado: @escaping @Sendable (String?, Bool) -> Void) -> SFSpeechRecognitionTask {
        r.recognitionTask(with: pedido) { res, erro in
            resultado(res?.bestTranscription.formattedString, (res?.isFinal ?? false) || erro != nil)
        }
    }
}
