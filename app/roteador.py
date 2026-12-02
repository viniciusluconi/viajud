"""Escolha automática do modelo do Claude e do nível de raciocínio de cada tarefa (roteamento por complexidade).

O usuário nunca escolhe nem vê o modelo. A cada pedido o Viajud estima a dificuldade pelo próprio pedido e pelo
contexto (tamanho dos autos, arquivos enviados, processos citados, tipo de providência, conversa até ali) e usa o
modelo de melhor custo-benefício que entrega um resultado de qualidade. É o desenho recomendado pelos estudos de
roteamento (RouteLLM, FrugalGPT, RouterBench): um roteador barato antes da chamada, sem treinar modelo, e escalonamento
para o nível de cima quando a resposta falha na conferência (JSON inválido, peça incompleta, erro do modelo).

Níveis (identificadores completos das versões mais recentes de cada família; ao sair uma versão nova, atualize
MODELOS abaixo e rode testes/avaliar_modelos.py antes de trocar):
- rapido:   Haiku (US$ 0,10 / 0,50 por milhão de tokens): consultas e listas do escritório, mensagens curtas,
            classificações.
- padrao:   Sonnet (US$ 2 / 10): perguntas sobre o caso, orientação da peça, regras do Aprendizado e peças simples
            ou comuns.
- avancado: Opus (US$ 4 / 20): análise jurídica, estratégia, riscos e teses, peças complexas (contestação,
            recursos, réplica…) e autos muito grandes.
- maximo:   Fable (US$ 8 / 40): só no escalonamento, quando o avançado falha.

Peças nunca usam o nível rápido (o piso é o Sonnet). Com o roteamento desligado em Configurações
(claude_roteamento = "0"), vale o modelo e o nível fixos escolhidos lá, como antes.
"""
import json
import os
import re
import time
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path

from . import db

ORDEM = ("rapido", "padrao", "avancado", "maximo")
MODELOS = {"rapido": "claude-haiku-5-5", "padrao": "claude-sonnet-5-5", "avancado": "claude-opus-5-5",
           "maximo": "claude-fable-5-2"}
# O cache da conversa é por modelo: trocar de modelo relê a conversa inteira sem cache, mas mudar o nível de raciocínio
# mantém o cache nos modelos 5.5 (documentação do Claude Code, "How Claude Code uses prompt caching"). O chat usa o
# cache de 1 hora (CLAUDE_CODE_PROMPT_CACHE_TTL=1h); dentro dele, a conversa não desce de modelo, só de raciocínio.
CACHE_MIN = 55
# Esforço de raciocínio por tarefa e nível. Conversa e consulta pedem pouco raciocínio; peça complexa, mais.
ESFORCOS = {
    "chat": {"rapido": "low", "padrao": "medium", "avancado": "medium", "maximo": "high"},
    "peca": {"padrao": "medium", "avancado": "high", "maximo": "high"},
    "regra": {"padrao": "low", "avancado": "medium", "maximo": "high"},
    "classificacao": {"rapido": "low", "padrao": "low", "avancado": "medium", "maximo": "high"},
    "teste": {"rapido": "low"},
}
PISO = {"peca": "padrao", "regra": "padrao"}


@dataclass(frozen=True)
class Escolha:
    tarefa: str
    nivel: str
    modelo: str
    esforco: str
    motivo: str = ""

    def args(self):
        """Argumentos do Claude Code para esta escolha."""
        return ([] if not self.modelo else ["--model", self.modelo]) + ([] if not self.esforco else
                                                                        ["--effort", self.esforco])


def automatico():
    return db.cfg_ler("claude_roteamento", "1") != "0"


def _fixo(tarefa, motivo="modelo fixo escolhido em Configurações"):
    return Escolha(tarefa, "fixo", (db.cfg_ler("claude_modelo", "opus") or "").strip(),
                   (db.cfg_ler("claude_esforco", "") or "").strip(), motivo)


def _escolha(tarefa, nivel, motivo, esforco=None):
    if not automatico():
        return _fixo(tarefa)
    piso = PISO.get(tarefa)
    if piso and ORDEM.index(nivel) < ORDEM.index(piso):
        nivel = piso
    forcado = os.environ.get("VIAJUD_FORCAR_NIVEL")     # só para testes/avaliar_modelos.py comparar os níveis (até
    if forcado in ORDEM and forcado != nivel:           # abaixo do piso, para medir se o modelo barato daria conta)
        nivel, motivo, esforco = forcado, f"{motivo} (nível forçado na avaliação)", None
    esforcos = ESFORCOS.get(tarefa, ESFORCOS["chat"])
    return Escolha(tarefa, nivel, MODELOS[nivel], esforco or esforcos.get(nivel) or "low", motivo)


def subir(escolha, motivo="escalonamento: a resposta anterior falhou"):
    """O nível de cima, para repetir uma tarefa que falhou. None se não há como subir."""
    if escolha is None or escolha.nivel not in ORDEM or escolha.nivel == ORDEM[-1]:
        return None
    nivel = ORDEM[ORDEM.index(escolha.nivel) + 1]
    return _escolha(escolha.tarefa, nivel, motivo)


def normalizar(texto):
    sem_acento = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", sem_acento.lower()).strip()


# ------------------------------------------------------------------ chat
# Pedido de análise jurídica: estratégia, riscos, teses, comparação, opinião sobre o caminho a seguir.
ANALISE = re.compile(
    r"\b(analis\w*|estrateg\w*|riscos?|teses?|fundament\w*|jurisprud\w*|precedentes?|sumulas?|compar\w*|"
    r"contradic\w*|contradit\w*|chances?|probabilidad\w*|viabilidad\w*|vale a pena|o que (voce )?(acha|recomenda|sugere)|"
    r"como (devo|posso|podemos) (argumentar|rebater|responder|defender)|contra.?argument\w*|refut\w*|rebat\w*|"
    r"pareceres?|pontos? (fracos?|fortes?)|melhor (caminho|estrategia|alternativa)|alternativas|devo recorrer|"
    r"cabe recurso|vale recorrer|nulidade\w*|prescric\w*|decadencia|inconstitucional\w*|aprofund\w*|detalhad\w*|"
    r"minucios\w*|exaustiv\w*|profund\w*|avali\w*|examin\w*|pondere|parecer)\b")
# Consulta operacional do escritório: listas de intimações, processos e prazos, status, busca, consulta ao tribunal,
# baixar autos. Perguntas sobre o conteúdo do caso ("quais são os pedidos da inicial?") não entram aqui.
CONSULTA = re.compile(
    r"\b(resumo do dia|"
    r"(quais|quantas?|quantos|liste|listar|lista|mostre|mostrar|exiba|tem|ha|existem?)\b.{0,40}?"
    r"\b(intimac\w*|processos?|prazos?|pecas?|audiencias?|protocol\w*|pendenc\w*)|"
    r"prontas? para protocolar|aguardando (o )?cliente|em andamento|sem peca|intimac\w* novas?|novas? intimac\w*|"
    r"(vence|vencem|vencendo|vencid\w*)\b.{0,30}?\b(hoje|amanha|semana|mes|dias)|"
    r"prazos? (da|desta|dessa|de|do) (semana|hoje|amanha|mes)|proximos? (dias|prazos)|"
    r"saiu algo|tem algo novo|ultimos? (andamentos?|movimentos?|eventos?)|movimentac\w*|"
    r"(consulte|consultar|verifique|verificar|veja)\b.{0,30}?\b(projudi|eproc|tribunal)|"
    r"(busque|buscar|procure|procurar|encontre|localize|ache)\b|onde (esta|fica)|qual (e )?o numero|"
    r"situacao (do|deste|desse) processo|status|"
    r"(baixe|baixar|atualize|atualizar)\b.{0,20}?\b(autos|lista|processo))")
# Agradecimento e saudação: resposta curta. Confirmações ("sim", "pode", "ok") herdam o nível da conversa, porque
# podem disparar a peça com a orientação combinada.
SOCIAL = re.compile(r"^(obrigad\w*|muito obrigad\w*|valeu|bom dia|boa tarde|boa noite|oi|ola|tudo bem)\b")
PEDIDO_PECA = re.compile(r"\b(ger(e|ar|a)|redij\w*|redigir|elabor\w*|escrev\w*|minut\w*|faca (a|uma) (peca|peticao|"
                         r"manifestacao)|nova versao)\b")


def para_chat(texto, *, anexos=(), processos_citados=0, nivel_anterior=None, minutos_desde_anterior=None,
              tamanho="concisa"):
    """Nível de um turno do chat. `anexos`: as linhas dos arquivos enviados nesta mensagem (com paginas e
    caracteres); `nivel_anterior`: o nível do turno anterior da conversa (uma continuação curta herda o nível);
    `minutos_desde_anterior`: há quanto tempo veio a resposta anterior (com o cache ainda quente, não desce de
    modelo)."""
    escolha = _decidir_chat(texto, anexos, processos_citados, nivel_anterior, tamanho)
    anterior = "avancado" if nivel_anterior == "maximo" else nivel_anterior
    if (escolha.nivel in ORDEM and anterior in ORDEM and minutos_desde_anterior is not None
            and minutos_desde_anterior < CACHE_MIN and ORDEM.index(escolha.nivel) < ORDEM.index(anterior)):
        return Escolha("chat", anterior, MODELOS[anterior], "low",
                       escolha.motivo + "; mesmo modelo do turno anterior, com menos raciocínio (cache da conversa)")
    return escolha


def _decidir_chat(texto, anexos, processos_citados, nivel_anterior, tamanho):
    t = normalizar(texto)
    palavras = len(t.split())
    caracteres = sum(int(a.get("caracteres") or 0) for a in anexos)
    paginas = sum(int(a.get("paginas") or 0) for a in anexos)
    if caracteres > 60000 or paginas > 40:
        return _escolha("chat", "avancado", "arquivos longos")
    if ANALISE.search(t):
        return _escolha("chat", "avancado", "pedido de análise jurídica")
    if palavras > 150:
        return _escolha("chat", "avancado", "pedido longo")
    if anexos:
        return _escolha("chat", "padrao", "arquivos enviados")
    if processos_citados >= 2:
        return _escolha("chat", "padrao", "vários processos citados")
    if PEDIDO_PECA.search(t):
        return _escolha("chat", "padrao", "pedido de peça (a geração tem roteamento próprio)")
    if palavras <= 6 and SOCIAL.search(t):
        return _escolha("chat", "rapido", "mensagem curta de conversa")
    if CONSULTA.search(t) and palavras <= 30:
        nivel = "padrao" if tamanho == "detalhada" else "rapido"
        return _escolha("chat", nivel, "consulta operacional")
    if palavras <= 12 and nivel_anterior in ORDEM:
        return _escolha("chat", nivel_anterior, "continuação da conversa")
    return _escolha("chat", "padrao", "pergunta sobre o caso")


# ------------------------------------------------------------------ peça
# Providências complexas: defesa, recursos, réplica, cumprimento contestado e as que exigem tese.
PECA_COMPLEXA = re.compile(
    r"\b(contestac\w*|contestar|replica|impugnac\w* a contestacao|apelac\w*|apelar|recurso\w*|recorrer|agravo\w*|"
    r"embargos|contrarraz\w*|recurso especial|extraordinario|memoriais|alegacoes finais|impugnac\w* ao cumprimento|"
    r"excecao de pre.?executividade|mandado de seguranca|rescisori\w*|sentenca|acordao|reconvenc\w*|"
    r"tutela de urgencia|liminar|laudo pericial|pericia)\b")
# Providências simples: ciência, juntada, custas, endereço, audiência, andamento.
PECA_SIMPLES = re.compile(
    r"\b(ciencia|juntad\w*|juntar|custas|preparo|guia|comprova\w*|endereco|audiencia|dar andamento|"
    r"requerer o que (entender|de direito)|arquivamento|desarquivamento|manifestar interesse|indicar bens|"
    r"especificar provas|procurac\w*|substabelec\w*|habilitac\w*|levantamento|alvara)\b")
LIMITE_GRANDE = 400_000          # pacote.md acima disso: autos grandes, leitura mais cuidadosa
LIMITE_PEQUENO = 60_000


def _ato_atual(pacote):
    """O que indica o ato a cumprir: a lista de intimações (antes da capa) e o começo do documento mais recente dos
    autos coletados (o despacho ou a decisão que gerou a intimação). O índice de movimentos fica de fora, porque
    repete a história inteira do processo (contestação, sentença e recursos antigos)."""
    try:
        with open(pacote, encoding="utf-8", errors="replace") as f:
            texto = f.read(600_000)
    except OSError:
        return ""
    intimacoes = texto.split("## Capa e dados do processo", 1)[0][-8000:]
    _, _, documentos = texto.partition("## Documentos coletados (íntegra)")
    return intimacoes + "\n" + documentos[:4000]


def _secao(tarefa, titulo):
    _, _, resto = tarefa.partition(titulo)
    return resto.split("\n## ", 1)[0] if resto else ""


def para_peca(pasta, *, modelo_peca=None, correcao=False):
    """Nível da geração da peça (análise + peça no mesmo pedido). A providência só é decidida pela IA, então o
    roteador olha o que pode indicar a complexidade antes: as intimações e o ato mais recente, a orientação do
    usuário, o modelo do escritório escolhido para a peça, o tamanho dos autos e o ajuste pedido numa nova versão."""
    pasta = Path(pasta)
    pacote = pasta / "pacote.md"
    tamanho = pacote.stat().st_size if pacote.is_file() else 0
    try:
        tarefa = (pasta / "tarefa.md").read_text(encoding="utf-8", errors="replace")
    except OSError:
        tarefa = ""
    orientacao = normalizar(_secao(tarefa, "## ORIENTAÇÃO DO USUÁRIO (prevalece)"))
    ajuste_n = normalizar(_secao(tarefa, "## AJUSTE PEDIDO PELO USUÁRIO NESTA VERSÃO (prevalece)"))
    nome_modelo = normalizar(Path(str(modelo_peca)).stem) if modelo_peca else ""
    pedido = f"{orientacao} {nome_modelo}".strip()
    trecho = normalizar(_ato_atual(pacote)) + " " + pedido
    if ajuste_n:
        if ANALISE.search(ajuste_n) or PECA_COMPLEXA.search(ajuste_n):
            nivel, motivo = "avancado", "ajuste com nova tese ou recurso"
        else:
            nivel, motivo = "padrao", "ajuste de uma nova versão"
    elif pedido and (ANALISE.search(pedido) or PECA_COMPLEXA.search(pedido)):
        nivel, motivo = "avancado", "orientação com peça complexa ou tese"
    elif pedido and PECA_SIMPLES.search(pedido):
        escolha = _escolha("peca", "padrao", "orientação de peça simples", esforco="low")
        return _ajustar_peca(escolha, tamanho, correcao)
    elif PECA_COMPLEXA.search(trecho):
        nivel, motivo = "avancado", "providência complexa (defesa, recurso, decisão de mérito)"
    elif PECA_SIMPLES.search(trecho) and tamanho < LIMITE_PEQUENO:
        escolha = _escolha("peca", "padrao", "providência simples em autos pequenos", esforco="low")
        return _ajustar_peca(escolha, tamanho, correcao)
    else:
        nivel, motivo = "padrao", "providência comum"
    return _ajustar_peca(_escolha("peca", nivel, motivo), tamanho, correcao)


def _ajustar_peca(escolha, tamanho, correcao):
    if escolha.nivel == "fixo":
        return escolha
    if tamanho > LIMITE_GRANDE and escolha.nivel == "padrao":
        escolha = _escolha("peca", "avancado", escolha.motivo + "; autos grandes")
    if correcao:
        escolha = subir(escolha, "correção de uma resposta que falhou na conferência") or escolha
    return escolha


# ------------------------------------------------------------------ tarefas curtas
def para_tarefa(tarefa):
    """Regras do Aprendizado (texto curto, mas que vale para todas as peças) e classificações (escolha numa lista)."""
    if tarefa == "regra":
        return _escolha("regra", "padrao", "redação de regra do Aprendizado")
    if tarefa == "teste":
        return _escolha("teste", "rapido", "teste de conexão")
    return _escolha("classificacao", "rapido", "classificação curta")


# ------------------------------------------------------------------ registro de uso
def registrar(escolha, dados=None, inicio=None, ok=True, ref=""):
    """Guarda o modelo usado, o custo e o tempo de cada chamada (para conferir a economia do roteamento). Não aparece
    para o usuário."""
    if escolha is None:
        return
    dados = dados if isinstance(dados, dict) else {}
    custo = dados.get("total_cost_usd") or dados.get("cost_usd")
    try:
        custo = float(custo) if custo is not None else None
    except (TypeError, ValueError):
        custo = None
    modelos = list((dados.get("modelUsage") or {}).keys())
    try:
        db.executar("INSERT INTO uso_ia(tarefa, nivel, modelo, esforco, motivo, modelo_real, custo_usd, duracao_s, ok, "
                    "ref, criado_em) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (escolha.tarefa, escolha.nivel, escolha.modelo, escolha.esforco, escolha.motivo[:200],
                     ",".join(modelos)[:200], custo, round(time.monotonic() - inicio, 1) if inicio else None,
                     1 if ok else 0, str(ref or "")[:80], db.agora()))
    except Exception:  # noqa: BLE001 - o registro nunca derruba a tarefa
        pass


def resumo_uso(dias=30):
    """Chamadas, custo e falhas por tarefa e nível nos últimos dias (para o administrador conferir a economia)."""
    desde = time.strftime("%Y-%m-%d", time.localtime(time.time() - dias * 86400))
    linhas = db.todos("SELECT tarefa, nivel, COUNT(*) AS chamadas, ROUND(COALESCE(SUM(custo_usd), 0), 4) AS custo_usd, "
                      "SUM(CASE WHEN ok = 0 THEN 1 ELSE 0 END) AS falhas FROM uso_ia WHERE criado_em >= ? "
                      "GROUP BY tarefa, nivel ORDER BY tarefa, nivel", (desde,))
    return {"dias": dias, "linhas": linhas,
            "custo_usd": round(sum(x["custo_usd"] or 0 for x in linhas), 4),
            "chamadas": sum(x["chamadas"] for x in linhas)}


def descrever(escolha):
    return json.dumps({"tarefa": escolha.tarefa, "nivel": escolha.nivel, "modelo": escolha.modelo,
                       "esforco": escolha.esforco, "motivo": escolha.motivo}, ensure_ascii=False)


__all__ = ["Escolha", "para_chat", "para_peca", "para_tarefa", "subir", "registrar", "resumo_uso", "automatico",
           "replace"]
