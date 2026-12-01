"""Certificado A1 compartilhado e assinatura local dos PDFs pelo assinador do TJPR."""
import base64
import binascii
import json
import os
import secrets
import shutil
import struct
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from cryptography import x509
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from . import cripto, db
from .config import RAIZ

LIMITE_PFX = 1024 * 1024
ASSINADOR = RAIZ.parent / "assinador-tjpr"


class ErroCertificado(ValueError):
    pass


def _abrir(pfx, senha):
    try:
        chave, cert, cadeia = pkcs12.load_key_and_certificates(pfx, senha.encode("utf-8"))
    except (ValueError, UnsupportedAlgorithm):
        raise ErroCertificado("Confira o arquivo .pfx e a senha do certificado.") from None
    if cert is None or not isinstance(chave, rsa.RSAPrivateKey):
        raise ErroCertificado("O .pfx precisa conter o certificado e a chave privada RSA para assinatura no Projudi.")
    agora = datetime.now(timezone.utc)
    if not cert.not_valid_before_utc <= agora <= cert.not_valid_after_utc:
        raise ErroCertificado("O certificado está fora do período de validade.")
    try:
        uso = cert.extensions.get_extension_for_class(x509.KeyUsage).value
        if not (uso.digital_signature or uso.content_commitment):
            raise ErroCertificado("O certificado não permite assinatura de documentos.")
    except x509.ExtensionNotFound:
        pass
    return chave, cert, cadeia


def salvar(dados):
    if not isinstance(dados, dict) or not str(dados.get("nome", "")).lower().endswith(".pfx"):
        raise ErroCertificado("Selecione um arquivo .pfx.")
    senha = dados.get("senha")
    if not isinstance(senha, str) or not senha:
        raise ErroCertificado("Informe a senha do certificado.")
    try:
        pfx = base64.b64decode(dados.get("arquivo", ""), validate=True)
    except (ValueError, TypeError, binascii.Error):
        raise ErroCertificado("Não foi possível ler o arquivo .pfx.") from None
    if not 0 < len(pfx) <= LIMITE_PFX:
        raise ErroCertificado("O .pfx deve ter até 1 MB e conter um certificado.")
    _, cert, _ = _abrir(pfx, senha)
    nome = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    titular = nome[0].value if nome else cert.subject.rfc4514_string()
    segredo = cripto.cifrar(json.dumps([dados["arquivo"], senha]))
    db.executar("INSERT INTO certificado_projudi(id, segredo, titular, validade, digital) VALUES(1,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET segredo=excluded.segredo, titular=excluded.titular, "
                "validade=excluded.validade, digital=excluded.digital",
                (segredo, titular, cert.not_valid_after_utc.isoformat(), cert.fingerprint(hashes.SHA256()).hex()))


def info():
    return db.um("SELECT titular, validade, digital FROM certificado_projudi WHERE id=1")


def assinar(pdfs, destino: Path, digital):
    registro = db.um("SELECT segredo, digital FROM certificado_projudi WHERE id=1")
    if not registro or registro["digital"] != digital:
        raise ErroCertificado("O certificado foi removido ou substituído. Confira o certificado em Configurações.")
    pacote = cripto.decifrar(registro["segredo"])
    if not pacote:
        raise ErroCertificado("O servidor não conseguiu abrir o certificado salvo. Cadastre o .pfx novamente.")
    arquivo, senha = json.loads(pacote)
    chave, cert, cadeia = _abrir(base64.b64decode(arquivo), senha)
    java = shutil.which("java")
    jar = ASSINADOR / "assinadorDesktop-full.jar"
    if not java or not jar.is_file() or not (ASSINADOR / "AssinarProjudi.class").is_file():
        raise ErroCertificado("O assinador do TJPR não está instalado no servidor. Avise o administrador (instalação: assinador/instalar.sh).")
    # O JDK pode recusar senhas PKCS#12 não ASCII. Transfere uma cópia efêmera da
    # mesma chave e cadeia por stdin; nem a senha do advogado nem o .pfx vão para o disco.
    temporaria = secrets.token_hex(24).encode("ascii")
    pacote_java = pkcs12.serialize_key_and_certificates(b"assinatura", chave, cert, cadeia,
                                                      serialization.BestAvailableEncryption(temporaria))
    comando = [java, "-Djava.awt.headless=true", "-cp", os.pathsep.join(map(str, (ASSINADOR, jar))), "AssinarProjudi"]
    assinados = []
    for pdf in pdfs:
        assinado = destino / (pdf.name + ".p7s")
        assinados.append(assinado)
        comando.extend([str(pdf), str(assinado)])
    try:
        subprocess.run(comando, input=struct.pack(">I", len(temporaria)) + temporaria + pacote_java,
                       cwd=destino, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        raise ErroCertificado("O Assinador TJPR não conseguiu assinar e validar os documentos.") from None
    if any(not p.is_file() or not p.stat().st_size for p in assinados):
        raise ErroCertificado("O Assinador TJPR não retornou todos os documentos assinados.")
    return assinados
