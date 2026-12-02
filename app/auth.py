"""Login simples: usuário e senha (mínimo 6 caracteres) com sessão por cookie."""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request

from . import db

COOKIE = "viajud_sessao"
DURACAO_DIAS = 30
SENHA_MINIMA = 6
NOME_MAXIMO = 120
LOGIN_MAXIMO = 60
# Registros que identificam quem fez o quê nos processos. Quem já tem algum deles só pode ser desativado, não excluído.
HISTORICO = ("versoes", "protocolos_projudi", "protocolos_eproc", "renuncias_projudi")


def hash_senha(senha):
    sal = secrets.token_bytes(16)
    it = 240_000
    h = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), sal, it)
    return f"pbkdf2${it}${sal.hex()}${h.hex()}"


def conferir_senha(senha, guardado):
    try:
        _, it, sal, h = guardado.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), bytes.fromhex(sal), int(it))
        return hmac.compare_digest(calc.hex(), h)
    except Exception:
        return False


def validar_nome(nome):
    nome = " ".join(str(nome or "").split())
    if not nome:
        raise HTTPException(400, "Informe o nome.")
    if len(nome) > NOME_MAXIMO:
        raise HTTPException(400, f"O nome pode ter até {NOME_MAXIMO} caracteres.")
    return nome


def validar_login(login, ignorar_id=None):
    login = str(login or "").strip()
    if not login:
        raise HTTPException(400, "Informe o usuário.")
    if len(login) > LOGIN_MAXIMO or any(c.isspace() for c in login):
        raise HTTPException(400, f"O usuário deve ser uma palavra só, sem espaços, com até {LOGIN_MAXIMO} caracteres.")
    existente = db.um("SELECT id FROM usuarios WHERE login=?", (login,))
    if existente and existente["id"] != ignorar_id:
        raise HTTPException(400, "Já existe um usuário com esse login.")
    return login


def validar_senha(senha):
    if not isinstance(senha, str) or len(senha) < SENHA_MINIMA:
        raise HTTPException(400, f"A senha precisa ter pelo menos {SENHA_MINIMA} caracteres.")
    return senha


def validar_cadastro(nome, login, senha):
    nome = validar_nome(nome)
    login = validar_login(login)
    validar_senha(senha)
    return nome, login


def criar_usuario(nome, login, senha, admin=False):
    nome, login = validar_cadastro(nome, login, senha)
    uid, _ = db.executar("INSERT INTO usuarios(nome, login, senha_hash, admin, criado_em) VALUES(?,?,?,?,?)",
                         (nome, login, hash_senha(senha), 1 if admin else 0, db.agora()))
    return uid


def existe_usuario():
    return bool(db.um("SELECT id FROM usuarios LIMIT 1"))


def criar_sessao(usuario_id):
    token = secrets.token_urlsafe(32)
    expira = (datetime.now(timezone.utc) + timedelta(days=DURACAO_DIAS)).strftime("%Y-%m-%d %H:%M:%S")
    db.executar("INSERT INTO sessoes(token, usuario_id, criado_em, expira_em) VALUES(?,?,?,?)",
                (token, usuario_id, db.agora(), expira))
    return token


def encerrar_sessao(token):
    db.executar("DELETE FROM sessoes WHERE token=?", (token,))


def encerrar_sessoes(usuario_id, exceto=None):
    """Encerra as sessões do usuário (menos a indicada) e devolve quantas foram encerradas."""
    _, n = db.executar("DELETE FROM sessoes WHERE usuario_id=? AND token IS NOT ?", (usuario_id, exceto))
    return n


def sessoes_abertas(usuario_id):
    return db.um("SELECT COUNT(*) AS n FROM sessoes WHERE usuario_id=? AND expira_em > ?", (usuario_id, db.agora()))["n"]


def registrar_acesso(usuario_id):
    db.executar("UPDATE usuarios SET ultimo_acesso=? WHERE id=?", (db.agora(), usuario_id))


def tem_historico(usuario_id):
    return any(db.um(f"SELECT 1 FROM {tabela} WHERE usuario_id=? LIMIT 1", (usuario_id,)) for tabela in HISTORICO)


def usuario_da_requisicao(request: Request):
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    r = db.um("""SELECT u.id, u.nome, u.login, u.admin, u.chat_respostas, s.expira_em FROM sessoes s
                 JOIN usuarios u ON u.id = s.usuario_id WHERE s.token=? AND u.ativo=1""", (token,))
    if not r or r["expira_em"] < db.agora():
        return None
    return {"id": r["id"], "nome": r["nome"], "login": r["login"], "admin": bool(r["admin"]),
            "chat_respostas": r["chat_respostas"] or "concisa"}


def exigir_usuario(request: Request):
    u = usuario_da_requisicao(request)
    if not u:
        raise HTTPException(401, "Faça login para continuar.")
    return u


def exigir_admin(request: Request):
    u = exigir_usuario(request)
    if not u["admin"]:
        raise HTTPException(403, "Somente o administrador pode fazer isso.")
    return u
