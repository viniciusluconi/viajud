"""Conexão da equipe pelo protocolo oficial do Codex CLI em stdio."""
import json
import os
import shutil
import sys
import signal
import subprocess
import tempfile
import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .config import DADOS

PERFIL = DADOS / "codex"
ENDERECO_DEVICE = "https://auth.openai.com/codex/device"
DURACAO_LOGIN = 15 * 60
_PENDENTE = {"iniciando", "aguardando"}
_trava = threading.RLock()
_usos = 0


@dataclass
class Tentativa:
    id: str
    usuario: int
    fase: str = "iniciando"
    codigo: str = ""
    login_id: str = ""
    processo: subprocess.Popen | None = None


_atual: Tentativa | None = None


def executavel():
    local = Path.home() / ".local" / "bin" / "codex"
    return str(local) if os.access(local, os.X_OK) else shutil.which("codex")


# No Windows, o Node (que roda o Codex CLI) não inicia sem estas variáveis: sem SystemRoot
# não carrega o Winsock, e sem APPDATA/TEMP não encontra onde gravar.
_HERDADAS = ("PATH", "HOME", "LANG", "LC_ALL", "SSL_CERT_FILE", "SSL_CERT_DIR")
_HERDADAS_WINDOWS = ("SystemRoot", "SystemDrive", "windir", "ComSpec", "PATHEXT", "APPDATA",
                     "LOCALAPPDATA", "USERPROFILE", "USERNAME", "TEMP", "TMP",
                     "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "PROGRAMFILES", "PROGRAMDATA")


def ambiente(perfil):
    # A conta do serviço e as variáveis da sessão de implantação não autenticam a equipe.
    nomes = _HERDADAS + (_HERDADAS_WINDOWS if os.name == "nt" else ())
    env = {k: os.environ[k] for k in nomes if k in os.environ}
    if os.name == "nt" and "HOME" not in env and "USERPROFILE" in env:
        env["HOME"] = env["USERPROFILE"]
    env["CODEX_HOME"] = str(perfil)
    return env


def programa(exe):
    """Prefixo de comando para o executável indicado.

    No Windows não dá para executar um .py diretamente (o CreateProcess não usa
    as associações de arquivo), então um caminho terminado em .py é chamado pelo
    interpretador atual. No Linux o shebang resolve e nada muda.
    """
    return [sys.executable, str(exe)] if str(exe).lower().endswith(".py") else [str(exe)]


def comando():
    exe = executavel()
    if not exe:
        raise ValueError("Codex CLI não está instalado no servidor.")
    return [*programa(exe), "-c", 'cli_auth_credentials_store="file"', "-c", 'forced_login_method="chatgpt"']


def disponibilidade():
    return {"instalado": bool(executavel()), "conectado": (PERFIL / "auth.json").is_file()}


@contextmanager
def usar_sessao():
    """Uma desconexão aguarda os CLIs que ainda podem renovar a credencial em disco."""
    global _usos
    with _trava:
        if not disponibilidade()["conectado"]:
            raise ValueError("Conecte a conta em Configurações › Inteligência artificial › Codex CLI.")
        _usos += 1
    try:
        yield
    finally:
        with _trava:
            _usos -= 1


def estado(usuario):
    with _trava:
        dados = disponibilidade()
        dados["fase"] = "conectado" if dados["conectado"] else "desconectado"
        if _atual and _atual.usuario == usuario:
            dados.update(fase=_atual.fase, tentativa=_atual.id)
            if _atual.fase == "aguardando":
                dados.update(codigo=_atual.codigo, endereco=ENDERECO_DEVICE)
        elif _atual and _atual.fase in _PENDENTE:
            dados["fase"] = "ocupado"
        return dados


def _encerrar_processo(proc):
    if proc and proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def _interromper(t, fase):
    with _trava:
        if t is _atual and t.fase in _PENDENTE:
            t.fase, t.codigo = fase, ""
            if t.login_id and t.processo:
                try:
                    _enviar(t.processo, {"id": 3, "method": "account/login/cancel", "params": {"loginId": t.login_id}})
                    limite = threading.Timer(1.5, _encerrar_processo, args=(t.processo,))
                    limite.daemon = True
                    limite.start()
                    return
                except (OSError, ValueError):
                    pass
            _encerrar_processo(t.processo)


def _enviar(proc, msg):
    proc.stdin.write(json.dumps(msg) + "\n")
    proc.stdin.flush()


def _autorizar(t):
    prazo = threading.Timer(DURACAO_LOGIN, _interromper, args=(t, "expirado"))
    prazo.daemon = True
    prazo.start()
    proc = None
    temporario = None
    try:
        PERFIL.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporario = tempfile.TemporaryDirectory(prefix="login-", dir=PERFIL)
        tmp = temporario.name
        with _trava:
            if t.fase not in _PENDENTE:
                return
            proc = subprocess.Popen([*comando(), "app-server", "--listen", "stdio://"],
                                    env=ambiente(tmp), cwd=tmp, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, text=True, encoding="utf-8", start_new_session=True)
            t.processo = proc
        _enviar(proc, {"id": 1, "method": "initialize", "params": {
            "clientInfo": {"name": "scijud", "title": "Scijud", "version": "1"}}})
        for linha in proc.stdout:
            msg = json.loads(linha)
            if msg.get("id") == 3 or (msg.get("error") and msg.get("id") in (1, 2)):
                break
            if msg.get("id") == 1:
                _enviar(proc, {"method": "initialized"})
                _enviar(proc, {"id": 2, "method": "account/login/start", "params": {"type": "chatgptDeviceCode"}})
            elif msg.get("id") == 2:
                r = msg.get("result", {})
                if (r.get("type") != "chatgptDeviceCode" or r.get("verificationUrl") != ENDERECO_DEVICE
                        or not r.get("loginId") or not isinstance(r.get("userCode"), str) or not r["userCode"]):
                    break
                with _trava:
                    if t.fase not in _PENDENTE:
                        break
                    t.fase, t.codigo, t.login_id = "aguardando", r["userCode"], r["loginId"]
            elif msg.get("method") == "account/login/completed":
                r = msg.get("params", {})
                if not t.login_id or r.get("loginId") != t.login_id:
                    continue
                with _trava:
                    if t is _atual and t.fase in _PENDENTE:
                        if r.get("success") is True:
                            credencial = Path(tmp) / "auth.json"
                            credencial.chmod(0o600)
                            credencial.replace(PERFIL / "auth.json")
                            t.fase, t.codigo = "conectado", ""
                        elif "expir" in str(r.get("error", "")).lower():
                            t.fase = "expirado"
                break
    except (OSError, ValueError, TypeError):
        pass  # A saída do CLI pode conter dados da autenticação.
    finally:
        prazo.cancel()
        with _trava:
            t.codigo = ""
            if t.fase in _PENDENTE:
                t.fase = "erro"
            _encerrar_processo(proc)
            t.processo = None
        if proc:
            proc.communicate()
        if temporario:
            temporario.cleanup()


def iniciar(usuario):
    global _atual
    with _trava:
        comando()
        if (_atual and _atual.fase in _PENDENTE) or disponibilidade()["conectado"]:
            return estado(usuario)
        _atual = Tentativa(uuid.uuid4().hex, usuario)
        threading.Thread(target=_autorizar, args=(_atual,), daemon=True, name="codex-device").start()
        return estado(usuario)


def cancelar(usuario, tentativa):
    with _trava:
        if not _atual or _atual.usuario != usuario or _atual.id != tentativa:
            raise ValueError("Esta tentativa de conexão já não está disponível.")
        _interromper(_atual, "cancelado")
        return estado(usuario)


def desconectar(usuario):
    global _atual
    with _trava:
        if _usos:
            raise ValueError("O Codex está em uso. Aguarde o fim do teste ou da análise para desconectar.")
        if _atual and _atual.fase in _PENDENTE:
            raise ValueError("Cancele a autorização em andamento antes de desconectar.")
        if (PERFIL / "auth.json").exists():
            if executavel():
                try:
                    r = subprocess.run([*comando(), "logout"], cwd=PERFIL, env=ambiente(PERFIL),
                                       capture_output=True, timeout=15)
                except (OSError, subprocess.TimeoutExpired):
                    raise ValueError("O Codex CLI não concluiu a desconexão.") from None
                if r.returncode != 0:
                    raise ValueError("O Codex CLI não concluiu a desconexão.")
            (PERFIL / "auth.json").unlink(missing_ok=True)
        _atual = None
        return estado(usuario)

