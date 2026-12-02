"""Busca no escritório para o chat de IA (fase 2): índice SQLite FTS5, menções com `@`, intimações e resumo do dia.

O índice (`busca`) guarda, por processo, uma linha com os dados do processo (número, partes, juízo, intimações e a
análise) e uma linha por documento coletado (texto integral). Ele é atualizado sem depender de quem muda os processos:
antes de cada busca, `sincronizar` compara uma marca de cada processo (atualização, versão, situação e a data do
pacote dos autos) com a da última indexação e reindexa só o que mudou. A primeira busca indexa tudo o que já existe.

Acentos e maiúsculas não contam (tokenizador unicode61 com remove_diacritics). O número do processo é procurado só
pelos dígitos, com ou sem a máscara do CNJ.
"""
import re
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

from . import analise, db, pipeline, sistemas
from .config import NOME_SISTEMA, SISTEMAS, eh_eproc

LIMITE_DOCUMENTO = 300_000          # caracteres de cada documento no índice
_TRAVA = threading.Lock()
_DIGITOS = re.compile(r"\D+")


def digitos(texto):
    return _DIGITOS.sub("", str(texto or ""))


def _j(texto, padrao=None):
    return db.json_carregar(texto, padrao)


def _pacote(r):
    pasta = Path(r["pasta"]) if r.get("pasta") else None
    arq = pasta / "pacote.json" if pasta else None
    return (pasta, arq) if arq and arq.is_file() else (pasta, None)


def _marca(r):
    _, arq = _pacote(r)
    try:
        mtime = int(arq.stat().st_mtime) if arq else 0
    except OSError:
        mtime = 0
    return f"{r.get('atualizado_em') or ''}|{r.get('versao') or 0}|{r.get('status') or ''}|{mtime}"


def partes_do_processo(r):
    """Cliente e parte contrária (da análise) ou, sem análise, as linhas da intimação (parte e juízo)."""
    res = _j(r.get("resultado"), {}) or {}
    res = res if isinstance(res, dict) else {}
    cliente, contraria = str(res.get("cliente") or "").strip(), str(res.get("parte_contraria") or "").strip()
    if cliente or contraria:
        return " × ".join(x for x in (cliente, contraria) if x)
    atos = (_j(r.get("dados"), {}) or {}).get("intimacoes") or []
    for a in atos:
        if isinstance(a, dict) and (a.get("parte_juizo") or a.get("partes")):
            return str(a.get("parte_juizo") or a.get("partes"))[:120]
    return ""


def _texto_processo(r):
    dados = _j(r.get("dados"), {}) or {}
    res = _j(r.get("resultado"), {}) or {}
    res = res if isinstance(res, dict) else {}
    L = [r["numero"], digitos(r["numero"]), NOME_SISTEMA.get(r["sistema"], r["sistema"])]
    for a in dados.get("intimacoes") or []:
        if isinstance(a, dict):
            L += [str(v) for k, v in a.items() if isinstance(v, str) and k not in ("url",)]
            L += [str(x) for x in a.get("linhas") or [] if isinstance(x, str)]
    for k in ("cliente", "parte_contraria", "polo_cliente", "fase", "ato_pendente", "providencia", "justificativa",
              "modelo_utilizado"):
        if isinstance(res.get(k), str):
            L.append(res[k])
    return "\n".join(x for x in L if x)


def _indexar(con, r, marca):
    con.execute("DELETE FROM busca WHERE processo_id=?", (r["id"],))
    con.execute("INSERT INTO busca(processo_id, tipo, ref, titulo, conteudo) VALUES(?,?,?,?,?)",
                (r["id"], "processo", "", f"{r['numero']} {partes_do_processo(r)}", _texto_processo(r)))
    pasta, arq = _pacote(r)
    if arq:
        pac = _j(arq.read_text(encoding="utf-8", errors="replace"), {}) or {}
        for d in pac.get("documentos") or []:
            txt = pasta / "documentos" / str(d.get("txt") or "")
            if not d.get("txt") or not txt.is_file():
                continue
            try:
                conteudo = txt.read_text(encoding="utf-8", errors="replace")[:LIMITE_DOCUMENTO]
            except OSError:
                continue
            con.execute("INSERT INTO busca(processo_id, tipo, ref, titulo, conteudo) VALUES(?,?,?,?,?)",
                        (r["id"], "documento", str(d.get("ref") or ""), f"{d.get('ref') or ''} {d.get('rotulo') or ''}",
                         conteudo))
    con.execute("INSERT INTO busca_estado(processo_id, marca) VALUES(?,?) ON CONFLICT(processo_id) "
                "DO UPDATE SET marca=excluded.marca", (r["id"], marca))


def sincronizar():
    """Reindexa os processos que mudaram desde a última indexação (e tira do índice os que saíram do banco)."""
    with _TRAVA:
        estados = {e["processo_id"]: e["marca"] for e in db.todos("SELECT processo_id, marca FROM busca_estado")}
        processos = db.todos("SELECT id, sistema, numero, dados, resultado, pasta, versao, status, atualizado_em "
                             "FROM processos")
        mudaram = [(r, m) for r in processos if estados.get(r["id"]) != (m := _marca(r))]
        sairam = set(estados) - {r["id"] for r in processos}
        if not mudaram and not sairam:
            return 0
        with db.conexao() as con:
            for r, marca in mudaram:
                _indexar(con, r, marca)
            for pid in sairam:
                con.execute("DELETE FROM busca WHERE processo_id=?", (pid,))
                con.execute("DELETE FROM busca_estado WHERE processo_id=?", (pid,))
        return len(mudaram)


def sincronizar_em_segundo_plano():
    threading.Thread(target=lambda: _seguro(sincronizar), daemon=True, name="indice-busca").start()


def _seguro(funcao):
    try:
        funcao()
    except Exception:  # noqa: BLE001 - o índice se refaz na próxima busca
        pass


def consulta_fts(texto):
    """Expressão FTS5 a partir do texto livre: cada palavra entre aspas (sem operadores), a última como prefixo."""
    palavras = [p for p in re.findall(r"\w+", str(texto or ""), flags=re.UNICODE) if p]
    if not palavras:
        return ""
    termos = [f'"{p}"' for p in palavras[:12]]
    termos[-1] += "*"
    return " ".join(termos)


def _processos_por_numero(texto, limite=20):
    alvo = digitos(texto)
    if len(alvo) < 4:
        return []
    return [r for r in db.todos("SELECT * FROM processos ORDER BY atualizado_em DESC") if alvo in digitos(r["numero"])][:limite]


def _parece_numero(texto):
    t = str(texto or "").strip()
    return len(digitos(t)) >= 7 and not re.search(r"[A-Za-zÀ-ÿ]{3,}", t)


def resumo_processo(r):
    """Linha de um processo para a IA e para as menções: número, sistema, partes, situação e o prazo mais próximo."""
    p = prazo_do_processo(r)
    return {"id": r["id"], "numero": r["numero"], "sistema": r["sistema"],
            "sistema_nome": NOME_SISTEMA.get(r["sistema"], r["sistema"]), "partes": partes_do_processo(r),
            "situacao": r.get("status"), "versao_da_peca": r.get("versao") or 0,
            "na_lista_de_intimacoes": bool(r.get("presente")), "prazo": p.strftime("%d/%m/%Y") if p else None,
            "link": f"#processo/{r['id']}/chat"}


def buscar(texto, sistema=None, limite=15):
    """Processos que casam com o texto (número, partes, juízo, intimação, análise ou texto dos documentos coletados),
    do mais relevante ao menos, com os trechos onde o texto aparece."""
    texto = str(texto or "").strip()
    if not texto:
        return []
    sincronizar()
    limite = max(1, min(int(limite or 15), 40))
    achados = {}
    if _parece_numero(texto):
        for r in _processos_por_numero(texto, limite):
            achados[r["id"]] = {"r": r, "onde": [{"tipo": "processo", "trecho": "número do processo"}]}
    consulta = consulta_fts(texto)
    if consulta and len(achados) < limite:
        try:
            linhas = db.todos("SELECT processo_id, tipo, ref, titulo, snippet(busca, 4, '«', '»', '…', 14) AS trecho "
                              "FROM busca WHERE busca MATCH ? ORDER BY bm25(busca, 0, 0, 0, 4.0, 1.0) LIMIT 200",
                              (consulta,))
        except Exception:  # noqa: BLE001 - expressão que o FTS5 não aceita: sem resultado, sem erro para a IA
            linhas = []
        for l in linhas:
            item = achados.get(l["processo_id"])
            if item is None:
                if len(achados) >= limite:
                    continue
                r = db.um("SELECT * FROM processos WHERE id=?", (l["processo_id"],))
                if not r:
                    continue
                item = achados[l["processo_id"]] = {"r": r, "onde": []}
            if len(item["onde"]) < 4:
                item["onde"].append({"tipo": l["tipo"], "ref": l["ref"] or None, "titulo": l["titulo"],
                                     "trecho": re.sub(r"\s+", " ", l["trecho"] or "").strip()})
    out = []
    for item in achados.values():
        r = item["r"]
        if sistema and r["sistema"] != sistema:
            continue
        out.append({**resumo_processo(r), "encontrado_em": item["onde"]})
    return out


def achar_processo(ref):
    """Processo pelo id do Viajud ou pelo número (com ou sem máscara). None se não houver."""
    texto = str(ref or "").strip()
    if not texto:
        return None
    if texto.isdigit() and len(texto) < 10:
        r = db.um("SELECT * FROM processos WHERE id=?", (int(texto),))
        if r:
            return r
    alvo = digitos(texto)
    if len(alvo) >= 7:
        candidatos = [r for r in db.todos("SELECT * FROM processos") if digitos(r["numero"]) == alvo]
        if len(candidatos) == 1:
            return candidatos[0]
        if candidatos:                       # o mesmo número em dois sistemas (origem e 2º grau): o da lista primeiro
            return sorted(candidatos, key=lambda r: (not r.get("presente"), r["id"]))[0]
    return None


# ------------------------------------------------------------------ menções com @
def mencoes(q, limite=8):
    """Sugestões do `@`: processos (pelo número, partes, juízo ou intimação) e sistemas judiciais cadastrados."""
    q = str(q or "").strip()
    itens = []
    vistos = set()

    def processo(r):
        if r["id"] in vistos or len(vistos) >= limite:
            return
        vistos.add(r["id"])
        partes = partes_do_processo(r)
        itens.append({"tipo": "processo", "id": r["id"], "rotulo": r["numero"], "sistema": r["sistema"],
                      "detalhe": " · ".join(x for x in (partes, NOME_SISTEMA.get(r["sistema"], r["sistema"])) if x)})

    if not q:
        for r in db.todos("SELECT * FROM processos WHERE presente=1 ORDER BY atualizado_em DESC, id DESC LIMIT ?",
                          (limite,)):
            processo(r)
    else:
        if len(digitos(q)) >= 4 and not re.search(r"[A-Za-zÀ-ÿ]", q):
            for r in _processos_por_numero(q, limite):
                processo(r)
        consulta = consulta_fts(q)
        if consulta and len(vistos) < limite:
            sincronizar()
            try:
                linhas = db.todos("SELECT processo_id FROM busca WHERE busca MATCH ? AND tipo='processo' "
                                  "ORDER BY bm25(busca, 0, 0, 0, 4.0, 1.0) LIMIT ?", (consulta, limite * 2))
            except Exception:  # noqa: BLE001
                linhas = []
            for l in linhas:
                r = db.um("SELECT * FROM processos WHERE id=?", (l["processo_id"],))
                if r:
                    processo(r)
    alvo = analise_texto(q)
    for s in SISTEMAS:
        nome = NOME_SISTEMA.get(s, s)
        if not sistemas.configurado(s):
            continue
        if alvo and alvo not in analise_texto(f"{s} {nome}"):
            continue
        itens.append({"tipo": "sistema", "id": s, "rotulo": nome, "detalhe": "Sistema judicial cadastrado"})
    return itens


def analise_texto(t):
    """Texto para comparar sem acento e sem maiúsculas."""
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", str(t or "").casefold()) if unicodedata.category(c) != "Mn")


def contexto_mencao(m):
    """Texto que acompanha a mensagem para a IA sobre um item citado com @ (já conferido no servidor)."""
    if m.get("alvo") == "processo":
        r = db.um("SELECT * FROM processos WHERE id=?", (int(m["id"]),))
        if not r:
            return f"- @{m.get('rotulo')}: processo não encontrado no Viajud."
        info = resumo_processo(r)
        pasta, arq = _pacote(r)
        autos = (f"autos baixados em {pasta} (pacote.md e documentos/; abra com Read)" if arq
                 else "autos ainda não baixados no Viajud")
        res = _j(r.get("resultado"), {}) or {}
        prov = f"; última providência analisada: {res.get('providencia')}" if isinstance(res, dict) and res.get("providencia") else ""
        return (f"- @{r['numero']}: processo id {r['id']} no Viajud, {info['sistema_nome']}, {info['partes'] or 'partes não lidas'}; "
                f"situação {info['situacao']}, versão da peça {info['versao_da_peca']}, prazo {info['prazo'] or 'não identificado'}; "
                f"{autos}{prov}. Use processo=\"{r['id']}\" nas ferramentas.")
    if m.get("alvo") == "sistema":
        s = m.get("id")
        est = sistemas.estado(s) if s in SISTEMAS else {}
        login = ("login suspenso: " + est["suspenso"]["mensagem"]) if est.get("suspenso") else (
            "conectado" if est.get("logado") else "sem sessão aberta no momento")
        n = (db.um("SELECT COUNT(*) AS n FROM processos WHERE sistema=? AND presente=1", (s,)) or {}).get("n", 0)
        return f"- @{NOME_SISTEMA.get(s, s)}: sistema \"{s}\", {n} processo(s) na lista de intimações, {login}."
    return ""


def validar_mencoes(lista):
    """Menções enviadas pela tela: só processos que existem e sistemas cadastrados; devolve as partes da mensagem."""
    out, vistos = [], set()
    for m in lista or []:
        if not isinstance(m, dict):
            continue
        tipo, ident = m.get("tipo"), m.get("id")
        if tipo == "processo":
            try:
                r = db.um("SELECT id, numero FROM processos WHERE id=?", (int(ident),))
            except (TypeError, ValueError):
                r = None
            if r and ("processo", r["id"]) not in vistos:
                vistos.add(("processo", r["id"]))
                out.append({"tipo": "mencao", "alvo": "processo", "id": r["id"], "rotulo": r["numero"]})
        elif tipo == "sistema" and ident in SISTEMAS and ("sistema", ident) not in vistos:
            vistos.add(("sistema", ident))
            out.append({"tipo": "mencao", "alvo": "sistema", "id": ident, "rotulo": NOME_SISTEMA.get(ident, ident)})
        if len(out) >= 10:
            break
    return out


# ------------------------------------------------------------------ intimações e resumo do dia
def _data(valor):
    m = re.search(r"(\d{2})/(\d{2})/(\d{4})", str(valor or ""))
    if not m:
        return None
    try:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def prazo_do_processo(r, item=None):
    """Prazo mais próximo do processo: o fim do prazo das intimações (no Projudi, o último dia da ciência enquanto o
    prazo não começou), como na lista de intimações; sem ele, o termo final estimado pela análise."""
    atos = (item or {}).get("intimacoes") if item else (_j(r.get("dados"), {}) or {}).get("intimacoes")
    datas = []
    for a in atos or []:
        if not isinstance(a, dict):
            continue
        d = _data(a.get("final_prazo"))
        if not d and not eh_eproc(r["sistema"]):
            d = _data(a.get("ultimo_dia_ciencia"))
        if d:
            datas.append(d)
    if not datas:
        res = _j(r.get("resultado"), {}) or {}
        prazo = res.get("prazo") if isinstance(res, dict) and isinstance(res.get("prazo"), dict) else {}
        d = _data(prazo.get("termo_final_estimado"))
        if d:
            datas.append(d)
    return min(datas) if datas else None


def pronta_para_protocolar(i):
    """Mesma regra do botão de protocolo da tela (podeProtocolar em web/app.js)."""
    return (not i.get("somente_lista") and not i.get("somente_leitura") and i.get("status") == "concluido"
            and i.get("analise_atual") and not (eh_eproc(i["sistema"]) and i.get("tem_protocolo_incerto"))
            and (i.get("presente") or i.get("ciencia_protocolo")) and not i.get("protocolo")
            and i.get("estado_protocolo") in (None, "", "falhou")
            and i.get("estado_renuncia") in (None, "", "falhou") and not i.get("recibos_renuncia")
            and not i.get("renuncia_na_versao") and any(a.get("tipo") == "peca_pdf" for a in i.get("arquivos") or []))


def _itens_fila(sistema=None):
    alvo = [sistema] if sistema in SISTEMAS else list(SISTEMAS)
    return [i for s in alvo for i in pipeline.listar_fila(s)]


def _linha(i, prazo=None):
    partes = ""
    res = i.get("resumo") or {}
    if res.get("cliente"):
        partes = res["cliente"]
    elif i.get("intimacoes"):
        a = i["intimacoes"][0] if isinstance(i["intimacoes"][0], dict) else {}
        partes = str(a.get("parte_juizo") or a.get("partes") or "")[:120]
    atos = [a for a in i.get("intimacoes") or [] if isinstance(a, dict)]
    return {"id": i["id"], "numero": i["numero"], "sistema": i["sistema"],
            "detalhe": " · ".join(x for x in (partes, NOME_SISTEMA.get(i["sistema"], i["sistema"])) if x),
            "prazo": prazo.strftime("%d/%m/%Y") if prazo else None,
            "situacao": i.get("status"), "versao_da_peca": i.get("versao") or 0,
            "providencia": res.get("providencia") or None,
            "intimacao": str(atos[0].get("evento") or "")[:300] if atos else None,
            "link": f"#processo/{i['id']}/chat"}


FILTROS = ("todas", "novas", "prazo", "sem_peca", "aguardando_cliente", "prontas", "em_andamento")


def listar_intimacoes(filtro="todas", sistema=None, dias=7, limite=50):
    """Intimações da lista do tribunal (a mesma da tela Intimações), com o prazo mais próximo de cada processo.

    filtro: todas · novas (sem análise ou com intimação nova) · prazo (vence em até `dias` dias, ou já venceu) ·
    sem_peca (sem peça para a intimação atual) · aguardando_cliente · prontas (peça pronta para protocolar) ·
    em_andamento (na fila, coletando, analisando ou gerando)."""
    filtro = filtro if filtro in FILTROS else "todas"
    hoje = analise.hoje()
    dias = max(0, min(int(dias if dias is not None else 7), 120))
    out = []
    for i in _itens_fila(sistema):
        r = {"sistema": i["sistema"], "dados": db.json_texto({"intimacoes": i.get("intimacoes") or []}),
             "resultado": None}
        prazo = prazo_do_processo(r) or _data((i.get("resumo") or {}).get("termo"))
        res = i.get("resumo") or {}
        if filtro == "novas" and not (i["status"] == "nova" or i.get("nova_intimacao")):
            continue
        if filtro == "prazo" and not (prazo and prazo <= hoje + timedelta(days=dias)):
            continue
        if filtro == "sem_peca" and (i.get("analise_atual") and (i.get("versao") or 0) > 0):
            continue
        if filtro == "aguardando_cliente" and not res.get("depende_do_cliente"):
            continue
        if filtro == "prontas" and not pronta_para_protocolar(i):
            continue
        if filtro == "em_andamento" and i["status"] not in pipeline.EM_ANDAMENTO:
            continue
        out.append((prazo or date.max, _linha(i, prazo)))
    out.sort(key=lambda x: (x[0], x[1]["numero"]))
    return {"filtro": filtro, "hoje": hoje.strftime("%d/%m/%Y"), "total": len(out),
            "intimacoes": [x[1] for x in out[:max(1, min(int(limite or 50), 200))]]}


def resumo_do_dia(dias_prazo=3, por_grupo=5):
    """Página inicial do chat: intimações novas, prazos dos próximos dias (e vencidos) e peças prontas para protocolar."""
    hoje = analise.hoje()
    novas, prazos, prontas = [], [], []
    for i in _itens_fila():
        r = {"sistema": i["sistema"], "dados": db.json_texto({"intimacoes": i.get("intimacoes") or []}),
             "resultado": None}
        prazo = prazo_do_processo(r) or _data((i.get("resumo") or {}).get("termo"))
        linha = _linha(i, prazo)
        if i["status"] == "nova" or i.get("nova_intimacao"):
            novas.append(linha)
        if prazo and prazo <= hoje + timedelta(days=dias_prazo) and not i.get("protocolo"):
            prazos.append((prazo, linha))
        if pronta_para_protocolar(i):
            prontas.append(linha)
    prazos.sort(key=lambda x: x[0])
    grupo = lambda itens: {"total": len(itens), "itens": itens[:por_grupo]}  # noqa: E731
    return {"data": hoje.strftime("%d/%m/%Y"), "atualizado_em": datetime.now().strftime("%H:%M"),
            "novas": grupo(novas), "prazos": grupo([l for _, l in prazos]), "prontas": grupo(prontas)}
