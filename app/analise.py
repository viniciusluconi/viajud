"""Preparo dos autos e análise com o provedor de IA escolhido pela equipe."""
import asyncio
import base64
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import aprendizado, cripto, db, exportacao, horario, ocr, openai_ia, roteador
from .config import MOTOR, NOME_SISTEMA, TRABALHO, eh_eproc

MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]
DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]

_TEXTO = {"type": "string"}
_LISTA = {"type": "array", "items": {"type": "string"}}
TRIAGEM_SEM_PECA = ("mera_ciencia", "ato_atendido", "sem_medida_cabivel")
SCHEMA = {
    "type": "object",
    "properties": {
        "numero": _TEXTO, "cliente": _TEXTO, "polo_cliente": _TEXTO, "parte_contraria": _TEXTO, "fase": _TEXTO,
        "ato_pendente": _TEXTO, "providencia": _TEXTO, "justificativa": _TEXTO, "gerar_peca": {"type": "boolean"},
        "motivo_sem_peca": _TEXTO, "depende_do_cliente": {"type": "boolean"}, "nome_arquivo": _TEXTO,
        "situacao_sem_peca": {"type": "string", "enum": [*TRIAGEM_SEM_PECA, "dispensa_expressa"]},
        "modelo_utilizado": _TEXTO,
        "tipo_peticao_projudi": {"type": "string", "enum": ["alvara", "cancelamento_audiencia", "manifestacao"]},
        "prazo": {"type": "object", "properties": {"base_legal": _TEXTO, "contagem": _TEXTO,
                                                    "termo_final_estimado": _TEXTO, "observacao": _TEXTO}},
        "calculo": {
            "type": "object",
            "properties": {
                "necessario": {"type": "boolean"},
                "criterio": {"type": "string", "enum": ["legal", "titulo", "contratual", "correcao"]},
                "indice": {"type": "string", "enum": ["ipca15", "ipca", "inpc"]},
                "indice_anterior": _TEXTO,
                "taxa_anterior": {"type": "number"}, "taxa_posterior": {"type": "number"},
                "data_calculo": _TEXTO, "credor": _TEXTO, "devedor": _TEXTO,
                "parcelas": {"type": "array", "items": {"type": "object", "properties": {
                    "descricao": _TEXTO, "valor": {"type": "number"}, "data": _TEXTO, "juros_desde": _TEXTO},
                    "required": ["descricao", "valor", "data"]}},
                "abatimentos": {"type": "array", "items": {"type": "object", "properties": {
                    "descricao": _TEXTO, "valor": {"type": "number"}, "data": _TEXTO},
                    "required": ["valor", "data"]}},
                "acrescimos": {"type": "array", "items": {"type": "object", "properties": {
                    "descricao": _TEXTO, "percentual": {"type": "number"}}, "required": ["descricao", "percentual"]}},
                "fontes": _LISTA,
            },
        },
        "documentos_anexar": _LISTA, "riscos": _LISTA, "observacoes": _LISTA,
        "mensagem_cliente": _TEXTO, "regra_sugerida": _TEXTO, "peca": _TEXTO,
    },
    "required": ["numero", "ato_pendente", "providencia", "justificativa", "gerar_peca", "prazo", "peca"],
}

LIMITE_PACOTE_DIRETO = 400_000       # bytes do pacote.md enviados na própria mensagem ao Claude
_PROCS = {}
_TAREFAS = {}
_TRAVA = threading.Lock()


class Cancelado(Exception):
    pass


class ErroAnalise(RuntimeError):
    pass


def hoje():
    return horario.hoje()


def data_extenso(d=None):
    d = d or hoje()
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def limpar_nome(s, maximo=150):
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", str(s or "")).strip(" .")
    return re.sub(r"\s+", " ", s)[:maximo].strip() or "Documento"


def slug_processo(sistema, numero):
    return f"{sistema}_{re.sub(r'[^0-9A-Za-z]+', '_', numero or 'sem_numero').strip('_')}"


def texto_pdf(dados):
    return ler_pdf(dados)[0]


def ler_pdf(dados):
    """Texto (página a página) e número de páginas de um PDF."""
    try:
        from pypdf import PdfReader
        paginas = PdfReader(io.BytesIO(dados)).pages
        partes = []
        for pagina in paginas:
            try:
                t = pagina.extract_text() or ""
            except Exception:
                t = ""
            if t.strip():
                partes.append(t.strip())
        return "\n\n".join(partes), len(paginas)
    except Exception:
        return "", 0


# ----------------------------------------------------------------------- pacote
def salvar_pacote(pac, pasta: Path, progresso=None, cancelado=None):
    """Grava documentos (PDF + texto), pacote.json e pacote.md. Devolve o pacote sem os binários.

    `progresso` também serve de ponto de parada: quem chama pode interromper (cancelamento) levantando uma exceção."""
    if pasta.exists():
        # Primeiro o pacote: se algo falhar no meio, não fica um pacote antigo apontando para documentos novos.
        for nome in ("pacote.json", "pacote.md"):
            (pasta / nome).unlink(missing_ok=True)
        shutil.rmtree(pasta / "documentos", ignore_errors=True)
    (pasta / "documentos").mkdir(parents=True, exist_ok=True)
    docs, textos = [], {}
    for i, d in enumerate(pac.get("documentos") or [], 1):
        base_nome = limpar_nome(f"{i:02d} {d.get('ref', '')} {d.get('rotulo', '')}", 90)
        arquivo = None
        paginas = d.get("paginas") or 0
        bruto = d.get("pdf") or (base64.b64decode(d["b64"]) if d.get("b64") else None)
        if bruto:
            arquivo = f"{base_nome}.pdf"
            (pasta / "documentos" / arquivo).write_bytes(bruto)
            if d.get("origem") == "exportação":        # texto já separado e sem os carimbos de cada página
                texto, sem_texto = d.get("texto") or "", bool(d.get("sem_texto"))
            else:
                bruto_texto, paginas = ler_pdf(bruto)
                # O carimbo do tribunal em cada página não é conteúdo: um escaneado só com ele fica "sem texto".
                sem_texto = exportacao.sem_texto(bruto_texto, paginas)
                texto, carimbos = exportacao.limpar_texto(bruto_texto)
                if carimbos:
                    texto = (texto + "\n\n" + "\n".join(f"[{c}]" for c in carimbos[:3])).strip()
        else:
            texto = d.get("texto") or ""
            sem_texto = not texto.strip()
        (pasta / "documentos" / f"{base_nome}.txt").write_text(texto, encoding="utf-8")
        meta = {k: v for k, v in d.items() if k not in ("b64", "texto", "pdf")}
        meta.update({"arquivo": arquivo, "txt": f"{base_nome}.txt", "caracteres": len(texto),
                     "sem_texto": sem_texto, "paginas": paginas})
        docs.append(meta)
        textos[i] = texto
    if db.cfg_ler("ocr_ativo", "1") == "1":
        # Páginas escaneadas (só o carimbo do tribunal como texto) passam pelo OCR antes da seleção.
        lidos, avisos_ocr = ocr.aplicar([(m, textos[i]) for i, m in enumerate(docs, 1)], pasta / "documentos",
                                        db.cfg_int("ocr_max_paginas", 300, 0, 2000), progresso, cancelado)
        textos.update(enumerate(lidos, 1))
        if avisos_ocr:
            pac["avisos"] = list(pac.get("avisos") or []) + avisos_ocr
    if progresso:
        progresso("Separando os documentos mais relevantes para a análise…")
    if pac.get("origem") == "exportacao":
        # Autos inteiros no servidor: vão na íntegra os documentos prioritários; os demais ficam em arquivo.
        com_texto = [{**m, "texto": textos[i]} for i, m in enumerate(docs, 1)]
        integra = exportacao.selecionar(com_texto, pac.get("eventos") or [],
                                        max_docs=db.cfg_int("max_docs", 40, 5, 40),
                                        max_chars=db.cfg_int("max_chars_pacote", 200000, 20000, 400000),
                                        max_chars_doc=db.cfg_int("max_chars_documento", 40000, 10, 400000))
        for m in docs:
            m["integra"] = m.get("id") in integra
            m["motivo"] = integra.get(m.get("id")) or m.get("motivo") or "texto em arquivo"
    else:
        for m in docs:
            m["integra"] = True
    salvo = {k: v for k, v in pac.items() if k != "documentos"}
    if salvo.get("coletado_em"):
        salvo["coletado_em"] = horario.iso_local(salvo["coletado_em"])
    salvo["documentos"] = docs
    (pasta / "pacote.json").write_text(json.dumps(salvo, ensure_ascii=False, indent=1), encoding="utf-8")
    (pasta / "pacote.md").write_text(montar_pacote_md(salvo, pasta), encoding="utf-8")
    return salvo


def pacote_historico_local(alvo):
    """Apresenta o horário dos pacotes antigos, preservando os documentos e o arquivo de origem."""
    if alvo.parent.name != "Pacotes" or alvo.suffix.lower() != ".md":
        return None
    with alvo.open("rb") as arquivo:
        cabecalho = [arquivo.readline(512) for _ in range(4)]
        if not cabecalho[0].startswith(b"# Pacote do processo "):
            return None
        linha = cabecalho[3].decode("utf-8", errors="replace")
        m = re.fullmatch(r"(- Coletado em: )([^\r\n]+?)( \(navegador do servidor, sem IA\)\r?\n)", linha)
        if not m or not horario.instante(m[2]):
            return None
        cabecalho[3] = (m[1] + horario.formatar(m[2]) + m[3]).encode("utf-8")
        return b"".join(cabecalho) + arquivo.read()


def montar_pacote_md(pac, pasta):
    sistema = pac.get("sistema", "")
    ref = "mov. 203.1" if sistema == "projudi" else "evento 13 / evento 8, DESPADEC1"
    limite = db.cfg_int("max_chars_documento", 40000, 10, 400000)
    L = [f"# Pacote do processo {pac.get('numero', '')}", ""]
    L.append(f"- Sistema: {NOME_SISTEMA.get(sistema, sistema)}")
    L.append(f"- Coletado em: {horario.formatar(pac.get('coletado_em'))} (navegador do servidor, sem IA)")
    L.append(f"- Forma de citar os autos: {ref}")
    todos = pac.get("documentos") or []
    integra = [d for d in todos if d.get("integra", True)]
    if pac.get("origem") == "exportacao":
        exp = pac.get("exportacao") or {}
        funcao = "Exportar Processo › Tudo" if sistema == "projudi" else "Download Completo"
        L.append(f"- Coleta: exportação completa pelo próprio sistema ({funcao}), {exp.get('paginas', '?')} páginas. "
                 f"Os {len(todos)} documentos dos autos estão em documentos/ (PDF original e texto). "
                 f"{len(integra)} vão na íntegra abaixo; os demais estão listados com o arquivo de texto.")
    L.append("")
    L.append("## Intimações pendentes nesta lista")
    intimacoes = pac.get("intimacoes") or []
    if sistema == "projudi":
        L.append("Origem: Projudi › Mesa do Advogado › Intimações. Situação de cada uma:")
        L.append("- aguardando ciência: a intimação NÃO foi aberta (a ciência ocorre na consulta ou, sem consulta, no "
                 "'último dia' indicado, 10 dias corridos após o envio);")
        L.append("- aguardando cumprimento: a intimação JÁ FOI ABERTA (ciência confirmada) e o prazo está correndo, do "
                 "'início prazo' ao 'final prazo' indicados.")
    elif eh_eproc(sistema):
        L.append("Origem: eproc › Painel do Advogado › Citações/Intimações. Situação de cada uma:")
        L.append("- pendente de citação/intimação: a intimação NÃO foi aberta (a ciência ocorre na consulta ou, sem "
                 "consulta, 10 dias corridos após a disponibilização);")
        L.append("- prazo em aberto: a intimação JÁ FOI ABERTA e o prazo está correndo, do início ao final indicados. "
                 "Sem situação indicada, a intimação veio da lista de prazo em aberto.")
    if not intimacoes:
        L.append("- (sem dados da lista de intimações)")
    rotulos = ({"ciencia": "pendente de citação/intimação", "cumprimento": "prazo em aberto (já aberta, prazo correndo)"}
               if eh_eproc(sistema) else
               {"ciencia": "aguardando ciência", "cumprimento": "aguardando cumprimento (já aberta, prazo correndo)"})
    for it in intimacoes:
        campos = {**({"situacao": rotulos.get(it["situacao"], it["situacao"])} if it.get("situacao") else {}),
                  **{k: v for k, v in it.items() if k != "situacao"}}
        L.append("- " + " | ".join(f"{k.replace('_', ' ')}: {v}" for k, v in campos.items() if v))
    L += ["", "## Capa e dados do processo", "```text", (pac.get("cabecalho") or "(não coletada)").strip(), "```", ""]
    L.append("## Índice completo de movimentos/eventos (do mais recente ao mais antigo)")
    for e in sorted(pac.get("eventos") or [], key=lambda x: -(x.get("seq") or 0)):
        docs = e.get("documentos") or []
        sufixo = f"  [documentos: {'; '.join(docs)}]" if docs else ""
        L.append(f"- {e.get('seq')} | {e.get('data', '')} | {e.get('descricao', '')}{sufixo}")
    L += ["", "## Documentos coletados (íntegra)"]
    if pac.get("origem") == "exportacao":       # do mais recente ao mais antigo, como o índice
        integra = sorted(integra, key=lambda d: -(d.get("evento") or 0))
    for d in integra:
        L.append(f"### {d.get('ref', '')} · {d.get('rotulo', '')} · {d.get('data', '')}")
        info = [f"motivo da seleção: {d.get('motivo', '')}"]
        if d.get("tipo") and d.get("tipo") != d.get("rotulo"):
            info.insert(0, f"tipo: {d['tipo']}")
        if d.get("ocr"):
            info.append("texto de página escaneada obtido por OCR")
        if d.get("arquivo"):
            info.append(f"PDF original: documentos/{d['arquivo']}")
        L += ["_" + " | ".join(info) + "_", ""]
        txt_path = pasta / "documentos" / d["txt"]
        texto = txt_path.read_text(encoding="utf-8") if txt_path.exists() else ""
        if d.get("sem_texto"):
            if texto.strip():
                L.append(texto.strip())
            if d.get("arquivo"):
                L.append("[Extração de texto insuficiente. Consulte o PDF indicado se precisar desse conteúdo.]")
            elif not texto.strip():
                L.append("[Conteúdo indisponível na coleta. Use os elementos identificados nos demais autos.]")
        elif len(texto) > limite:
            L += [texto[:limite], f"\n[Texto truncado em {limite} caracteres; íntegra em documentos/{d['txt']}]"]
        else:
            L.append(texto)
        L.append("")
    demais = [d for d in todos if not d.get("integra", True)]
    if demais:
        L += ["## Demais documentos dos autos (íntegra em arquivo)",
              "Texto em documentos/<arquivo>.txt e original em .pdf, na mesma pasta do pacote. Consulte quando o "
              "documento for necessário para decidir ou fundamentar o pedido."]
        for d in sorted(demais, key=lambda d: -(d.get("evento") or 0)):
            partes = [d.get("ref"), d.get("rotulo"), d.get("data"),
                      f"tipo: {d['tipo']}" if d.get("tipo") and d.get("tipo") != d.get("rotulo") else "",
                      f"{d['paginas']} pág." if d.get("paginas") else "",
                      "só imagem" if d.get("sem_texto") else ("texto por OCR" if d.get("ocr") else ""),
                      f"documentos/{d['txt']}"]
            L.append("- " + " · ".join(str(x) for x in partes if x))
        L.append("")
    nao = pac.get("nao_coletados") or []
    if nao:
        L += ["## Documentos existentes nos autos e não coletados"] + [f"- {x}" for x in nao] + [""]
    avisos = pac.get("avisos") or []
    if avisos:
        L += ["## Avisos da coleta"] + [f"- {x}" for x in avisos]
    return "\n".join(L) + "\n"


PASTA_ESCRITORIO = "escritorio"     # documentos enviados pelo escritório no chat (fora de documentos/, que a coleta refaz)


def documentos_do_escritorio(pasta: Path):
    """Seção da tarefa com os documentos que o escritório enviou pelo chat para a peça. Vale para todos os provedores,
    porque o texto vai na própria tarefa."""
    pasta_docs = pasta / PASTA_ESCRITORIO
    textos = sorted(pasta_docs.glob("*.txt")) if pasta_docs.is_dir() else []
    if not textos:
        return ""
    limite = db.cfg_int("max_chars_documento", 40000, 10, 400000)
    L = ["## DOCUMENTOS ENVIADOS PELO ESCRITÓRIO (não constam dos autos)",
         "Enviados pelo usuário no chat do Viajud para esta peça. Use-os como fonte de fatos informada pelo escritório "
         "e não os cite como movimento ou evento dos autos."]
    for txt in textos:
        texto = txt.read_text(encoding="utf-8", errors="replace").strip()
        L += ["", f"### {txt.stem}"]
        if len(texto) > limite:
            L += [texto[:limite], f"[Texto truncado em {limite} caracteres; íntegra em {PASTA_ESCRITORIO}/{txt.name}]"]
        else:
            L.append(texto or "[Sem texto extraído. Consulte o arquivo original na mesma pasta, se acessível.]")
    return "\n".join(L) + "\n"


def escrever_tarefa(pasta: Path, numero, sistema, orientacao="", adendo="", anterior=None):
    d = hoje()
    web = db.cfg_ler("pesquisa_web", "0") == "1"
    partes = [f"""# Tarefa: análise automática de intimação

- Processo: {numero}
- Sistema: {NOME_SISTEMA.get(sistema, sistema)}
- Pasta do processo: {pasta}
- Data de hoje: {data_extenso(d)} ({DIAS[d.weekday()]})
- Pesquisa na web: {'liberada (somente fontes oficiais)' if web else 'NÃO liberada'}

## O que fazer
1. Leia as instruções do escritório e o pacote do processo. Use a íntegra já fornecida. Quando a tarefa indicar um arquivo adicional acessível, consulte-o se precisar do conteúdo para decidir ou fundamentar o pedido.
2. Identifique o cliente (OAB/PR 76.850 e 94.049), a fase, o ato e o prazo. Selecione pela matriz 02 o texto-base que corresponde à orientação e aos autos.
3. Para peça ou ajuste solicitado, entregue o texto integral mesmo se faltar documento ou confirmação do cliente. Registre no relatório apenas a conferência específica. Com dados de cálculo suficientes, preencha `calculo` e use os marcadores próprios.
4. Devolva apenas o objeto JSON do motor. Na triagem sem providência, classifique a situação como `mera_ciencia`, `ato_atendido` ou `sem_medida_cabivel`. Use `dispensa_expressa` somente com a transcrição da instrução explícita do usuário em `motivo_sem_peca`.
"""]
    if orientacao.strip():
        partes.append(f"## ORIENTAÇÃO DO USUÁRIO (prevalece)\n\n{orientacao.strip()}\n")
    if sistema == "projudi" or eh_eproc(sistema):
        partes.append("Preencha depende_do_cliente. Quando gerar_peca e depende_do_cliente forem false, o aplicativo "
                      "oferece ao usuário a renúncia ao prazo das intimações atuais. Confira os comandos do ato, "
                      "eventual recurso, valores e outras providências pendentes: se alguma depender de decisão "
                      "do cliente, ou diante de dúvida, use depende_do_cliente true. A decisão de efetivar a "
                      "renúncia cabe ao usuário.")
    if sistema == "projudi":
        partes.append("Preencha tipo_peticao_projudi pelos pedidos efetivamente formulados na peça final. "
                      "Use alvara quando pedir alvará de levantamento de valores, inclusive se houver outros pedidos. "
                      "Em seguida, use cancelamento_audiencia quando pedir cancelamento de audiência. "
                      "Nos demais casos use manifestacao. Desconsidere referências históricas a esses atos.")
    if adendo.strip():
        partes.append(f"## AJUSTE PEDIDO PELO USUÁRIO NESTA VERSÃO (prevalece)\n\n{adendo.strip()}\n")
    enviados = documentos_do_escritorio(pasta)
    if enviados:
        partes.append(enviados)
    partes.append("## Releitura obrigatória antes de redigir\n\n"
                  "Releia no contexto a orientação vigente, o 07, as regras aprendidas aplicáveis e a redação do "
                  "modelo escolhido. Confira o polo, o ato e cada pedido com os dados destes autos. Em peça simples, "
                  "passe diretamente à redação. Em peça elaborada, confira também se cada fundamento controvertido "
                  "recebeu resposta com suporte específico.")
    partes.append("Use a lista vigente de regras aprendidas para esta versão, inclusive ao retomar uma sessão.\n\n"
                  + (aprendizado.regras_vigentes() or "Nenhuma regra aprendida ativa."))
    tarefa_atual = "\n\n".join(partes)
    tarefa_completa = tarefa_atual
    if adendo.strip() and anterior:
        tarefa_completa += ("\n\n## VERSÃO ANTERIOR (histórico para aplicar o ajuste)\n\n```json\n"
                            + json.dumps(anterior, ensure_ascii=False, indent=1) + "\n```\n")
    (pasta / "tarefa.md").write_text(tarefa_completa, encoding="utf-8")
    return tarefa_atual


# ----------------------------------------------------------------------- Claude
def achar_claude():
    cfg = (db.cfg_ler("claude_caminho", "") or "").strip()
    candidatos = [cfg] if cfg else []
    candidatos += [shutil.which("claude") or "", str(Path.home() / ".local" / "bin" / "claude"),
                   "/usr/local/bin/claude", "/usr/bin/claude"]
    for c in candidatos:
        if c and Path(c).exists():
            return c
    return None


def programa(exe):
    """Prefixo de comando para o executável indicado.

    No Windows não dá para executar um .py diretamente (o CreateProcess não usa
    as associações de arquivo), então um caminho terminado em .py é chamado pelo
    interpretador atual. No Linux o shebang resolve e nada muda.
    """
    return [sys.executable, str(exe)] if str(exe).lower().endswith(".py") else [str(exe)]


def ambiente():
    env = os.environ.copy()
    modo = db.cfg_ler("claude_modo", "assinatura")
    if modo == "api":
        chave = cripto.segredo_ler("claude_api_key")
        if not chave:
            raise ErroAnalise("Modo 'chave de API' selecionado, mas nenhuma chave foi salva em Configurações.")
        env["ANTHROPIC_API_KEY"] = chave
        env.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
    else:
        env.pop("ANTHROPIC_API_KEY", None)     # em -p, a chave teria prioridade sobre a assinatura
        token = cripto.segredo_ler("claude_token")
        if token:
            env["CLAUDE_CODE_OAUTH_TOKEN"] = token
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env["DISABLE_AUTOUPDATER"] = "1"
    return env


def ler_json(texto):
    texto = (texto or "").strip()
    if not texto:
        return None
    try:
        return json.loads(texto)
    except Exception:
        pass
    for linha in reversed(texto.splitlines()):
        linha = linha.strip()
        if linha.startswith("{"):
            try:
                return json.loads(linha)
            except Exception:
                continue
    sem_cerca = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto)
    ini, fim = sem_cerca.find("{"), sem_cerca.rfind("}")
    if ini >= 0 and fim > ini:
        try:
            return json.loads(sem_cerca[ini:fim + 1])
        except Exception:
            return None
    return None


def erro_conta_claude(detalhe):
    """Mensagem para falhas da conta do Claude (créditos da API esgotados ou login), ou None se a falha é outra."""
    detalhe = (detalhe or "").strip()
    if re.search(r"credit balance|insufficient.{0,12}(credit|fund)|billing", detalhe, re.I):
        return ("A conta da API da Anthropic usada pelo Viajud está sem créditos. Recarregue os créditos no console "
                "da Anthropic (Billing) ou conecte a assinatura do Claude em Configurações. Detalhe: " + detalhe[-300:])
    if re.search(r"log ?in|auth|token|401", detalhe, re.I):
        return ("O Claude Code não está autenticado no servidor. Conecte a assinatura do Claude (botão em Configurações) ou cole a "
                "chave da API. Detalhe: " + detalhe[-300:])
    return None


def rodar_claude(prompt, pasta: Path, chave_job, sessao=None, schema=True, timeout_min=None, esquema=None,
                 sem_ferramentas=False, escolha=None):
    """`esquema`: o JSON Schema da resposta (padrão: o da análise da intimação). `escolha`: o modelo e o nível de
    raciocínio escolhidos pelo roteador (roteador.py); sem ela, valem os fixos de Configurações."""
    exe = achar_claude()
    if not exe:
        raise ErroAnalise("Claude Code não encontrado no servidor (veja o LEIA-ME: instalar.sh instala o Claude Code).")
    ferramentas = "Read,Glob,Grep" + (",WebSearch,WebFetch" if db.cfg_ler("pesquisa_web", "0") == "1" else "")
    args = [*programa(exe), "-p", "--output-format", "json", "--allowedTools", ferramentas,
            "--add-dir", str(pasta)]
    if sem_ferramentas:
        args += ["--tools", ""]
    escolha = escolha or roteador._fixo("peca")
    args += escolha.args()                    # sem --effort: nível padrão do modelo
    inicio = time.monotonic()
    usar_schema = schema and db.cfg_ler("usar_json_schema", "1") == "1"
    if usar_schema:
        args += ["--json-schema", json.dumps(esquema or SCHEMA, separators=(",", ":"), ensure_ascii=True)]
    if sessao:
        args += ["--resume", sessao]
    timeout = int(timeout_min or db.cfg_ler("claude_timeout_min", "25") or 25) * 60
    proc = subprocess.Popen(args, cwd=str(MOTOR), env=ambiente(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                            start_new_session=True)
    with _TRAVA:
        _PROCS[chave_job] = proc
    try:
        out, err = proc.communicate(prompt, timeout=timeout)
    except subprocess.TimeoutExpired:
        _matar(proc)
        proc.communicate()
        raise ErroAnalise("O Claude não respondeu dentro do tempo limite.")
    finally:
        with _TRAVA:
            _PROCS.pop(chave_job, None)
    if chave_job in _CANCELADOS:
        raise Cancelado()
    if proc.returncode != 0 and usar_schema and "json-schema" in (err or "").lower():
        db.cfg_gravar("usar_json_schema", "0")   # versão antiga do Claude Code
        return rodar_claude(prompt, pasta, chave_job, sessao, schema=False, timeout_min=timeout_min, esquema=esquema,
                            sem_ferramentas=sem_ferramentas, escolha=escolha)
    dados = ler_json(out)
    roteador.registrar(escolha, dados, inicio, ok=isinstance(dados, dict) and not dados.get("is_error"),
                       ref=chave_job)
    if not isinstance(dados, dict):
        detalhe = (err or out or "").strip()[-700:]
        conta = erro_conta_claude(detalhe)
        if conta:
            raise ErroAnalise(conta)
        raise ErroAnalise(f"Saída inesperada do Claude Code: {detalhe or 'vazia'}")
    if dados.get("is_error"):
        detalhe = str(dados.get("result") or dados.get("subtype") or "erro")[:700]
        raise ErroAnalise(erro_conta_claude(detalhe) or f"Claude Code: {detalhe}")
    return dados


_CANCELADOS = set()


def _matar(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def cancelar(chave_job):
    with _TRAVA:
        _CANCELADOS.add(chave_job)
        proc = _PROCS.get(chave_job)
        tarefa = _TAREFAS.get(chave_job)
        if tarefa:
            tarefa.get_loop().call_soon_threadsafe(tarefa.cancel)
    if proc:
        _matar(proc)
        return True
    return tarefa is not None


def limpar_cancelamento(chave_job):
    with _TRAVA:
        _CANCELADOS.discard(chave_job)


async def _analisar_openai(pasta, chave_job, provedor, modelo, correcao, anterior, modelo_peca):
    with _TRAVA:
        if chave_job in _CANCELADOS:
            raise Cancelado()
        _TAREFAS[chave_job] = asyncio.current_task()
    try:
        limite = db.cfg_int("claude_timeout_min", 25, 5, 90) * 60
        chamada = openai_ia.analisar(provedor, pasta, SCHEMA, modelo, correcao, anterior, modelo_peca)
        resultado = await asyncio.wait_for(chamada, limite)
        return resultado, None
    except asyncio.CancelledError:
        raise Cancelado() from None
    except TimeoutError:
        raise ErroAnalise("O provedor de IA excedeu o tempo limite da análise.") from None
    except openai_ia.ErroIntegracao as e:
        raise ErroAnalise(str(e)) from None
    finally:
        with _TRAVA:
            _TAREFAS.pop(chave_job, None)


def analisar(prompt, pasta, chave_job, sessao=None, *, provedor="claude", modelo=None, correcao=None,
             anterior=None, modelo_peca=None):
    if provedor in ("codex", "openai"):
        return asyncio.run(_analisar_openai(pasta, chave_job, provedor, modelo, correcao, anterior, modelo_peca))
    if provedor != "claude":
        raise ErroAnalise("Provedor de IA desconhecido. Confira as Configurações.")
    entrada = []
    if not sessao:
        pacote = pasta / "pacote.md"
        # O pacote leva na íntegra só os documentos prioritários (os demais ficam em documentos/), então em geral
        # cabe na primeira mensagem e a IA o lê inteiro. Acima do limite, o Claude lê por trecho.
        if pacote.stat().st_size <= LIMITE_PACOTE_DIRETO:
            entrada.append(pacote.read_text(encoding="utf-8"))
        else:
            entrada.append(f"Leia o índice e, por inteiro, os documentos da seção 'Documentos coletados (íntegra)' "
                           f"em {pacote}. Os demais documentos dos autos estão em {pasta / 'documentos'}.")
        entrada.append((pasta / "tarefa.md").read_text(encoding="utf-8"))
        if correcao:
            entrada.extend(["## Resposta a corrigir", json.dumps(anterior, ensure_ascii=False)])
    if modelo_peca and (not sessao or not correcao):
        entrada.extend([f"## Modelo do escritório · {modelo_peca.name}", modelo_peca.read_text(encoding="utf-8")])
    entrada.append(prompt)
    # O roteador escolhe o modelo pela complexidade da providência; uma resposta fora do formato sobe um nível.
    escolha = roteador.para_peca(pasta, modelo_peca=modelo_peca, correcao=bool(correcao))
    while True:
        try:
            dados = rodar_claude("\n\n".join(entrada), pasta, chave_job, sessao=sessao, escolha=escolha)
            res = dados.get("structured_output")
            if not isinstance(res, dict):
                res = ler_json(dados.get("result") or "")
            if not isinstance(res, dict):
                raise ErroAnalise("O Claude não devolveu o JSON esperado. Resposta: "
                                  + str(dados.get("result") or "")[:400])
            break
        except ErroAnalise as e:
            # Sobe um nível quando a resposta veio fora do formato ou o modelo falhou; conta sem crédito e tempo
            # esgotado não melhoram com outro modelo.
            texto = str(e)
            acima = None if erro_conta_claude(texto) or "tempo limite" in texto else roteador.subir(escolha)
            if not acima or chave_job in _CANCELADOS:
                raise
            escolha = acima
    custo = dados.get("total_cost_usd") or dados.get("cost_usd")
    if custo:
        res["_custo_usd"] = custo
    return res, dados.get("session_id") or sessao


def versao_claude():
    exe = achar_claude()
    if not exe:
        return None
    try:
        p = subprocess.run([*programa(exe), "--version"], capture_output=True, text=True, timeout=30, env=ambiente())
        return (p.stdout or p.stderr).strip()[:80]
    except Exception:
        return None


def testar_claude():
    """Chamada mínima para conferir instalação e autenticação."""
    exe = achar_claude()
    if not exe:
        return {"ok": False, "erro": "Claude Code não encontrado no servidor."}
    try:
        p = subprocess.run([*programa(exe), "-p", "Responda apenas: OK", "--output-format", "json", "--max-turns", "1",
                            *roteador.para_tarefa("teste").args()],
                           capture_output=True, text=True, timeout=180, env=ambiente(), cwd=str(TRABALHO))
        dados = ler_json(p.stdout)
        if isinstance(dados, dict) and not dados.get("is_error"):
            return {"ok": True, "resposta": str(dados.get("result", ""))[:100], "versao": versao_claude()}
        return {"ok": False, "erro": ((p.stderr or "") + (p.stdout or "")).strip()[-500:] or "sem resposta"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "erro": str(e)[:300]}
