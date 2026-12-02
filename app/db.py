"""Banco SQLite (um arquivo, sem servidor)."""
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import BANCO

_TRAVA = threading.RLock()

ESQUEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
  id INTEGER PRIMARY KEY, nome TEXT NOT NULL, login TEXT NOT NULL UNIQUE COLLATE NOCASE,
  senha_hash TEXT NOT NULL, admin INTEGER NOT NULL DEFAULT 0, criado_em TEXT,
  ativo INTEGER NOT NULL DEFAULT 1, ultimo_acesso TEXT, chat_respostas TEXT NOT NULL DEFAULT 'concisa');
CREATE TABLE IF NOT EXISTS sessoes (
  token TEXT PRIMARY KEY, usuario_id INTEGER NOT NULL, criado_em TEXT, expira_em TEXT);
CREATE TABLE IF NOT EXISTS config (chave TEXT PRIMARY KEY, valor TEXT);
CREATE TABLE IF NOT EXISTS processos (
  id INTEGER PRIMARY KEY, sistema TEXT NOT NULL, numero TEXT NOT NULL,
  dados TEXT, assinatura TEXT, assinatura_gerada TEXT,
  presente INTEGER NOT NULL DEFAULT 1, arquivado INTEGER NOT NULL DEFAULT 0,
  visto_em TEXT, atualizado_em TEXT,
  status TEXT NOT NULL DEFAULT 'nova', mensagem TEXT,
  bloqueado_por INTEGER, bloqueado_em TEXT,
  orientacao TEXT, resultado TEXT, arquivos TEXT, pasta TEXT, versao INTEGER NOT NULL DEFAULT 0,
  UNIQUE (sistema, numero));
CREATE TABLE IF NOT EXISTS versoes (
  id INTEGER PRIMARY KEY, processo_id INTEGER NOT NULL, versao INTEGER, usuario_id INTEGER,
  adendo TEXT, resultado TEXT, arquivos TEXT, criado_em TEXT);
CREATE TABLE IF NOT EXISTS regras (
  id INTEGER PRIMARY KEY, texto TEXT NOT NULL, escopo TEXT, ativo INTEGER NOT NULL DEFAULT 1,
  usuario_id INTEGER, origem TEXT, criado_em TEXT);
CREATE TABLE IF NOT EXISTS indices (
  serie TEXT NOT NULL, competencia TEXT NOT NULL, valor REAL NOT NULL, fonte TEXT,
  PRIMARY KEY (serie, competencia));
CREATE TABLE IF NOT EXISTS listas (sistema TEXT PRIMARY KEY, atualizado_em TEXT, mensagem TEXT, avisos TEXT);
CREATE TABLE IF NOT EXISTS certificado_projudi (
  id INTEGER PRIMARY KEY CHECK(id=1), segredo TEXT NOT NULL, titular TEXT NOT NULL,
  validade TEXT NOT NULL, digital TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS protocolos_projudi (
  id INTEGER PRIMARY KEY, processo_id INTEGER NOT NULL REFERENCES processos(id), assinatura TEXT NOT NULL,
  versao INTEGER NOT NULL, usuario_id INTEGER NOT NULL, titular TEXT NOT NULL, digital TEXT NOT NULL,
  tipo TEXT NOT NULL, estado TEXT NOT NULL, ciencia INTEGER NOT NULL DEFAULT 0,
  recibo TEXT UNIQUE, mensagem TEXT NOT NULL, atualizado_em TEXT NOT NULL,
  UNIQUE(processo_id, assinatura));
CREATE TABLE IF NOT EXISTS protocolos_eproc (
  id INTEGER PRIMARY KEY, processo_id INTEGER NOT NULL REFERENCES processos(id), assinatura TEXT NOT NULL,
  versao INTEGER NOT NULL, usuario_id INTEGER NOT NULL REFERENCES usuarios(id), evento TEXT NOT NULL,
  prazos TEXT NOT NULL, documentos TEXT NOT NULL, pasta TEXT NOT NULL, estado TEXT NOT NULL,
  recibo TEXT, mensagem TEXT NOT NULL, atualizado_em TEXT NOT NULL,
  UNIQUE(processo_id, assinatura), UNIQUE(processo_id, recibo));
CREATE VIEW IF NOT EXISTS resumo_protocolos AS
  SELECT processo_id, assinatura, estado, ciencia, recibo, mensagem FROM protocolos_projudi
  UNION ALL
  SELECT processo_id, assinatura, estado, 0, recibo, mensagem FROM protocolos_eproc;
CREATE TABLE IF NOT EXISTS renuncias_projudi (
  id INTEGER PRIMARY KEY, processo_id INTEGER NOT NULL REFERENCES processos(id), chave TEXT NOT NULL,
  assinatura TEXT NOT NULL, versao INTEGER NOT NULL, ato TEXT NOT NULL, usuario_id INTEGER NOT NULL,
  estado TEXT NOT NULL, ciencia INTEGER NOT NULL DEFAULT 0, recibo TEXT UNIQUE, mensagem TEXT NOT NULL,
  status_analise TEXT NOT NULL DEFAULT 'sem_peca',
  atualizado_em TEXT NOT NULL, UNIQUE(processo_id, chave));
CREATE TABLE IF NOT EXISTS conversas (
  id INTEGER PRIMARY KEY, usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
  processo_id INTEGER REFERENCES processos(id), titulo TEXT NOT NULL, sessao TEXT,
  criado_em TEXT NOT NULL, atualizado_em TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS conversas_usuario ON conversas(usuario_id, processo_id, atualizado_em);
CREATE TABLE IF NOT EXISTS mensagens (
  id INTEGER PRIMARY KEY, conversa_id INTEGER NOT NULL REFERENCES conversas(id) ON DELETE CASCADE,
  papel TEXT NOT NULL, partes TEXT NOT NULL, criado_em TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS mensagens_conversa ON mensagens(conversa_id, id);
CREATE TABLE IF NOT EXISTS anexos (
  id INTEGER PRIMARY KEY, conversa_id INTEGER NOT NULL REFERENCES conversas(id) ON DELETE CASCADE,
  mensagem_id INTEGER REFERENCES mensagens(id) ON DELETE CASCADE, nome TEXT NOT NULL, arquivo TEXT NOT NULL,
  tipo TEXT NOT NULL, tamanho INTEGER NOT NULL, paginas INTEGER NOT NULL DEFAULT 0,
  caracteres INTEGER NOT NULL DEFAULT 0, ocr INTEGER NOT NULL DEFAULT 0, criado_em TEXT NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS busca USING fts5(
  processo_id UNINDEXED, tipo UNINDEXED, ref UNINDEXED, titulo, conteudo,
  tokenize='unicode61 remove_diacritics 2');
CREATE TABLE IF NOT EXISTS busca_estado (processo_id INTEGER PRIMARY KEY, marca TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS consultas_tribunal (
  id INTEGER PRIMARY KEY, usuario_id INTEGER NOT NULL, conversa_id INTEGER, processo_id INTEGER,
  sistema TEXT NOT NULL, numero TEXT NOT NULL, tipo TEXT NOT NULL, estado TEXT NOT NULL, mensagem TEXT,
  criado_em TEXT NOT NULL, concluido_em TEXT);
CREATE INDEX IF NOT EXISTS consultas_tribunal_hora ON consultas_tribunal(sistema, criado_em);
CREATE TABLE IF NOT EXISTS uso_ia (
  id INTEGER PRIMARY KEY, tarefa TEXT NOT NULL, nivel TEXT, modelo TEXT, esforco TEXT, motivo TEXT, modelo_real TEXT,
  custo_usd REAL, duracao_s REAL, ok INTEGER NOT NULL DEFAULT 1, ref TEXT, criado_em TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS uso_ia_data ON uso_ia(criado_em);
"""


def agora():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _conectar():
    con = sqlite3.connect(str(BANCO), timeout=30, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


@contextmanager
def conexao():
    with _TRAVA:
        con = _conectar()
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()


# Colunas criadas depois da primeira versão: o banco já instalado as recebe na partida, sem perder dados.
COLUNAS_NOVAS = {"usuarios": {"ativo": "INTEGER NOT NULL DEFAULT 1", "ultimo_acesso": "TEXT",
                              "chat_respostas": "TEXT NOT NULL DEFAULT 'concisa'"},
                 "conversas": {"nivel_ia": "TEXT"},
                 "protocolos_projudi": {"urgente": "INTEGER NOT NULL DEFAULT 0",
                                        "anexos": "TEXT NOT NULL DEFAULT '[]'"},   # anexos do computador (tipo Outros)
                 "protocolos_eproc": {"ciencia": "INTEGER NOT NULL DEFAULT 0",
                                      # Renúncia ao prazo (evento sem documentos) e a situação da análise a devolver.
                                      "renuncia": "INTEGER NOT NULL DEFAULT 0", "status_analise": "TEXT"},
                 "renuncias_projudi": {"status_analise": "TEXT NOT NULL DEFAULT 'sem_peca'"}}


def iniciar():
    with conexao() as con:
        con.executescript(ESQUEMA)
        for tabela, colunas in COLUNAS_NOVAS.items():
            existentes = {r["name"] for r in con.execute(f"PRAGMA table_info({tabela})")}
            for nome, tipo in colunas.items():
                if nome not in existentes:
                    con.execute(f"ALTER TABLE {tabela} ADD COLUMN {nome} {tipo}")


def um(sql, params=()):
    with conexao() as con:
        r = con.execute(sql, params).fetchone()
        return dict(r) if r else None


def todos(sql, params=()):
    with conexao() as con:
        return [dict(r) for r in con.execute(sql, params).fetchall()]


def executar(sql, params=()):
    with conexao() as con:
        cur = con.execute(sql, params)
        return cur.lastrowid, cur.rowcount


def json_carregar(texto, padrao=None):
    if not texto:
        return padrao
    try:
        return json.loads(texto)
    except Exception:
        return padrao


def json_texto(obj):
    return json.dumps(obj, ensure_ascii=False)


# --------------------------------------------------------------- configurações
def cfg_ler(chave, padrao=None):
    r = um("SELECT valor FROM config WHERE chave=?", (chave,))
    return r["valor"] if r else padrao


def cfg_int(chave, padrao, minimo, maximo):
    """Número inteiro da configuração, tolerante a valor inválido gravado (cai no padrão e respeita a faixa)."""
    try:
        valor = int(str(cfg_ler(chave, padrao)).strip())
    except (TypeError, ValueError):
        valor = padrao
    return max(minimo, min(maximo, valor))


def cfg_gravar(chave, valor):
    cfg_gravar_varios({chave: valor})


def cfg_gravar_varios(valores):
    with conexao() as c:
        c.executemany("INSERT INTO config(chave, valor) VALUES(?, ?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
                      valores.items())
