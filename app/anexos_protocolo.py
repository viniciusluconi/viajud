"""Anexos do computador para o protocolo do Projudi (além da peça e do demonstrativo gerados).

O PDF sobe quando a pessoa o escolhe na confirmação e fica guardado com um token (do usuário e do processo). Ao
protocolar, o pedido traz o token e a descrição digitada; o executor assina o anexo com o certificado da equipe junto
com a peça, com o nome da descrição, e o inclui no Projudi com o tipo «Outros» (projudi_protocolo.Tela.incluir).
"""
import hashlib
import json
import re
import secrets
import time
import unicodedata

from . import db
from .config import DADOS

PASTA = DADOS / "anexos-protocolo"
LIMITE_BYTES = 30 * 1024 * 1024
LIMITE_ANEXOS = 10
VALIDADE_S = 3 * 24 * 3600


class ErroAnexo(ValueError):
    pass


def _limpar_antigos():
    agora = time.time()
    for arq in PASTA.glob("*"):
        try:
            if agora - arq.stat().st_mtime > VALIDADE_S:
                arq.unlink(missing_ok=True)
        except OSError:
            pass


def receber(pid, nome, conteudo, usuario):
    """Guarda o PDF enviado e devolve o token que o pedido de protocolo usa."""
    if not db.um("SELECT 1 FROM processos WHERE id=? AND sistema='projudi'", (pid,)):
        raise ErroAnexo("Processo do Projudi não encontrado.")
    nome = (nome or "").strip()
    if not re.fullmatch(r"[^/\\\x00-\x1f\x7f]{1,200}\.pdf", nome, re.I):
        raise ErroAnexo("Envie um arquivo PDF com nome válido.")
    if not conteudo or len(conteudo) > LIMITE_BYTES:
        raise ErroAnexo("O anexo precisa ter conteúdo e no máximo 30 MB.")
    if conteudo[:5] != b"%PDF-":
        raise ErroAnexo(f"“{nome}” não é um PDF válido.")
    PASTA.mkdir(mode=0o700, parents=True, exist_ok=True)
    _limpar_antigos()
    token = secrets.token_hex(16)
    (PASTA / f"{token}.pdf").write_bytes(conteudo)
    meta = {"processo_id": pid, "usuario_id": usuario["id"], "nome": nome, "bytes": len(conteudo),
            "sha256": hashlib.sha256(conteudo).hexdigest()}
    (PASTA / f"{token}.json").write_text(json.dumps(meta), encoding="utf-8")
    return {"token": token, "nome": nome, "bytes": len(conteudo)}


def nome_da_descricao(descricao):
    """O nome do arquivo no Projudi: a descrição, sem acentos nem caracteres que o portal recusa."""
    texto = unicodedata.normalize("NFKD", descricao).encode("ascii", "ignore").decode()
    texto = re.sub(r"[^\w .,()-]+", " ", texto)
    return re.sub(r"\s+", " ", texto).strip(" .")[:80]


def validar(pid, usuario, pedidos, ocupados=()):
    """Confere os anexos do pedido: tokens deste usuário e processo, descrição preenchida e nomes distintos.
    Devolve a lista que fica gravada no protocolo."""
    if pedidos in (None, []):
        return []
    if not isinstance(pedidos, list) or len(pedidos) > LIMITE_ANEXOS:
        raise ErroAnexo(f"Envie até {LIMITE_ANEXOS} anexos por processo.")
    nomes = {n.casefold() for n in ocupados}
    saida = []
    for a in pedidos:
        if not isinstance(a, dict) or set(a) - {"token", "descricao"}:
            raise ErroAnexo("Confira os anexos do protocolo.")
        token, descricao = str(a.get("token") or ""), " ".join(str(a.get("descricao") or "").split())
        if not re.fullmatch(r"[0-9a-f]{32}", token):
            raise ErroAnexo("Confira os anexos do protocolo.")
        if len(descricao) < 3 or len(descricao) > 120:
            raise ErroAnexo("Descreva cada anexo (de 3 a 120 caracteres).")
        try:
            meta = json.loads((PASTA / f"{token}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ErroAnexo("Um anexo expirou ou não foi recebido. Adicione o arquivo de novo.") from None
        if meta["processo_id"] != pid or meta["usuario_id"] != usuario["id"] or not (PASTA / f"{token}.pdf").is_file():
            raise ErroAnexo("Um anexo não pertence a este processo. Adicione o arquivo de novo.")
        nome = nome_da_descricao(descricao)
        if len(nome) < 3 or f"{nome}.pdf".casefold() in nomes:
            raise ErroAnexo("Use descrições diferentes para cada anexo (e diferentes do nome da peça).")
        nomes.add(f"{nome}.pdf".casefold())
        saida.append({"token": token, "descricao": descricao, "arquivo": f"{nome}.pdf", "original": meta["nome"],
                      "sha256": meta["sha256"]})
    return saida


def arquivo(anexo):
    caminho = PASTA / f"{anexo['token']}.pdf"
    if not caminho.is_file() or hashlib.sha256(caminho.read_bytes()).hexdigest() != anexo["sha256"]:
        raise ErroAnexo("Um anexo confirmado não está mais disponível no servidor. Adicione o arquivo de novo.")
    return caminho


def apagar(anexos):
    for a in anexos or []:
        for ext in ("pdf", "json"):
            (PASTA / f"{a['token']}.{ext}").unlink(missing_ok=True)
