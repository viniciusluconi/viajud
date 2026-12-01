"""Criptografia dos segredos guardados no banco (senhas dos sistemas, TOTP, token do Claude)."""
import os
import tempfile

from cryptography.fernet import Fernet, InvalidToken

from . import db
from .config import CHAVE


def _fernet():
    if not CHAVE.exists():
        # Criação atômica, inclusive se duas credenciais forem salvas pela primeira vez em paralelo.
        with tempfile.NamedTemporaryFile(dir=CHAVE.parent) as temporario:
            temporario.write(Fernet.generate_key())
            temporario.flush()
            try:
                os.link(temporario.name, CHAVE)
            except FileExistsError:
                pass
    return Fernet(CHAVE.read_bytes().strip())


def cifrar(texto):
    return _fernet().encrypt((texto or "").encode("utf-8")).decode("ascii")


def decifrar(texto):
    if not texto:
        return ""
    try:
        return _fernet().decrypt(texto.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        return ""


def segredo_gravar(chave, valor):
    db.cfg_gravar(chave, cifrar(valor))


def segredo_ler(chave):
    return decifrar(db.cfg_ler(chave, ""))


def segredo_definido(chave):
    return bool(db.cfg_ler(chave, ""))
