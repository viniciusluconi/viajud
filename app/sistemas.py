"""Navegador do servidor: um Chromium (Playwright) por sistema, com perfil persistente.

Cada sistema (Projudi, eproc) tem uma thread própria que é dona do navegador (a API síncrona do
Playwright só pode ser usada pela thread que a criou). Os pedidos chegam por uma fila.

Regras de segurança (as mesmas da extensão):
- o processo é aberto sempre pelo link do número; os documentos, pelo "Navegar" (Projudi) ou pela
  página do processo (eproc);
- durante a coleta não se abre intimação, prazo, ciência, petição ou qualquer outra ação. Além da lista branca dos
  coletores (JS), uma guarda de rotas aborta, durante a coleta, qualquer página com esses termos;
- CAPTCHA nunca é resolvido automaticamente: o login para e pede a ação humana pela tela do navegador.

Sessão (o mais longa possível, sem repetir login à toa):
- com a sessão aberta, o navegador não fecha por ociosidade: a cada MANTER_SESSAO_MIN parado, uma volta ao início
  (menu Início no Projudi, a lista do painel no eproc) renova a sessão no tribunal e confere se ela continua viva;
  se tiver caído, o login é refeito na hora;
- os cookies de sessão (que o Chromium descarta ao fechar) ficam guardados, cifrados, e voltam quando o navegador é
  reaberto (reinício do serviço, reciclagem periódica do Chromium): a sessão do tribunal continua a mesma;
- uma leitura (lista, autos) que encontra a sessão caída no meio refaz o login e é repetida uma vez.

Erros do login, separados pelo que o app pode fazer sozinho:
- recusa (senha, código, conta bloqueada, CAPTCHA, liberação do dispositivo): para e não tenta de novo sozinho até o
  escritório corrigir o cadastro ou usar "Testar login" — repetir uma senha recusada bloquearia a conta. O código do
  autenticador recusado uma vez é repetido com o código seguinte (e com o relógio do tribunal, se o do servidor
  estiver adiantado ou atrasado) antes de ser tratado como recusa;
- instabilidade (manutenção, erro 5xx, rede, tempo esgotado) e página diferente da esperada: tenta de novo, primeiro
  numa tela limpa e depois num Chromium novo; a atualização automática repete mais tarde, com intervalos crescentes.
"""
import base64
import concurrent.futures
import itertools
import hmac
import json
import os
import queue
import statistics
import struct
import re
import threading
import time
import traceback
from collections import deque
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

from . import cripto, db, exportacao, horario
from .config import (COLETORES, DIAGNOSTICO, NOME_SISTEMA, PERFIS, SISTEMAS, SOFTWARE, TRIBUNAIS_EPROC,
                     TRIBUNAL, URL_SISTEMA, eh_eproc)

HOSTS = {"projudi": "projudi.tjpr.jus.br", **{s: t["host"] for s, t in TRIBUNAIS_EPROC.items()}}
OCIOSO_MIN = 45                 # sem sessão para manter, o navegador fecha depois de 45 minutos parado
MANTER_SESSAO_MIN = 10          # com sessão, renova a cada 10 minutos sem uso (o Projudi expira em 60 minutos parado)
RECICLAR_HORAS = 8              # reabre o Chromium (com a mesma sessão) para não acumular memória
SESSAO_GUARDADA_HORAS = 12      # cookies de sessão guardados que ainda valem a pena devolver ao reabrir o navegador
TENTATIVAS_LOGIN = 3            # login que falhou sem recusa: mais duas tentativas, cada uma de uma tela mais limpa
DESVIO_MINIMO_S = 3             # diferença de relógio com o tribunal a partir da qual o código TOTP é ajustado
EXPORTACAO_TIMEOUT_MS = 20 * 60 * 1000       # download do PDF exportado (o maior teste: 80 MB em ~3 min)
# Leituras que podem ser repetidas depois de refazer o login, se a sessão cair no meio. Protocolo e renúncia, nunca:
# repetir poderia protocolar ou renunciar duas vezes.
RELER_APOS_RECONEXAO = {"listar", "coletar", "exportar"}
# Comandos da tela do tribunal (Configurações › Ver a tela do tribunal). Enquanto alguém usa essa tela, nem a renovação
# da sessão nem a atualização automática mexem no navegador.
MANUAIS = {"tela", "clicar", "digitar", "tecla", "rolar", "ir_login"}
MANUAL_S = 180
ESPERA_REDE_MS = 4000           # teto da espera pela rede ociosa depois de cada navegação (ver _esperar)
_TRAVA_DESEMPENHO = threading.Lock()

PROIBIDO_PROJUDI = re.compile(r"intima|ci[eê]ncia|cumpr|prazo|peticion|protocol|assinar|excluir|renunc|juntad|habilit",
                              re.I)
PROIBIDO_EPROC = re.compile(r"intima|ci[eê]ncia|renunc|peticion|moviment|cumpr|abrir|assinar|protocol|excluir|"
                            r"cadastr|lembrete|alterar|incluir|salvar|enviar|remover|desativ|substabelec|agendar", re.I)
LISTAS_EPROC = {"citacao_intimacao_prazo_aberto_listar", "painel_adv_listar", "painel_advogado_listar"}
# Listagens de citações/intimações do Painel do Advogado (só leitura), como a de pendentes de citação/intimação, cujo
# nome vem do próprio painel. Nada que abra intimação, tome ciência ou cumpra prazo.
LISTA_INTIMACOES_EPROC = re.compile(r"^[a-z_]*intima[a-z_]*_listar$", re.I)
NEGAR_LISTA_EPROC = re.compile(r"ci[eê]ncia|renunc|peticion|moviment|cumpr|abrir|assinar|protocol|excluir|cadastr|"
                               r"lembrete|alterar|incluir|salvar|enviar|remover|desativ|substabelec|agendar", re.I)


def lista_intimacoes_eproc(acao):
    return bool(LISTA_INTIMACOES_EPROC.match(acao or "")) and not NEGAR_LISTA_EPROC.search(acao)
# Download Completo do eproc: a tela de opções/andamento e o agendamento da geração do PDF unificado. Os nomes contêm
# "agendar", mas só geram a cópia integral dos autos (sem efeito no processo).
EXPORTACAO_EPROC = {"selecionar_processos_agendar_arquivo_completo", "agendar_geracao_arquivo_processo_completo"}

SEL_SENHA = 'input[type="password"]'
SEL_SENHA_EPROC = '#kc-form-login:has(input[type="password"][name="password"]) input#password[type="text"]'
SEL_CODIGO = ('input[autocomplete="one-time-code"], input[name*="otp" i], input[id*="otp" i], input[name*="totp" i], '
              'input[id*="totp" i], input[name*="token" i], input[id*="token" i], input[name*="codigo" i], '
              'input[id*="codigo" i], input[name*="code" i], input[id*="code" i], input[name*="2fa" i], '
              'input[name*="autentica" i], input[id*="autentica" i]')
SEL_CAPTCHA = ('iframe[src*="recaptcha"], iframe[src*="hcaptcha"], iframe[src*="turnstile"], .g-recaptcha, '
               '.h-captcha, .cf-turnstile, img[src*="captcha" i], input[name*="captcha" i], input[id*="captcha" i]')
RE_TELA_2FA = re.compile(r"autentica[çc][ãa]o (em |de )?(dois|duas|2) (fatores|etapas)|dois fatores|duplo fator|"
                         r"c[oó]digo (de )?(verifica[çc][ãa]o|autentica[çc][ãa]o|seguran[çc]a|acesso)|autenticador|"
                         r"authenticator|token de acesso|c[oó]digo gerado|c[oó]digo de 6 d[ií]gitos|2fa", re.I)
RE_BOTAO_LOGIN = re.compile(r"^\s*(entrar|acessar|login|logar|confirmar|enviar|validar|verificar|continuar|"
                            r"prosseguir|autenticar|ok)\s*$", re.I)
RE_LEMBRAR = re.compile(r"lembrar|confiar|confi[aá]vel|n[aã]o (solicitar|pedir|perguntar|usar)|este (dispositivo|navegador|"
                        r"computador)|manter|mantenha|conectad", re.I)
# Cobre também "CPF/CNPJ ou senha inválidos." e "Login ou senha incorretos." do SSO do TJPR, e as mensagens do
# Keycloak quando a tela vem em inglês.
RE_RECUSA = re.compile(r"senha[^.\n]{0,20}(inv[aá]lid|incorret)|usu[aá]rio ou senha|dados inv[aá]lidos|"
                       r"c[oó]digo[^.\n]{0,40}inv[aá]lido|credenciais inv[aá]lidas|"
                       r"invalid (username|password|credentials|authenticator code|verification code|one.time code)",
                       re.I)
# "Código autenticador inválido." do SSO do TJPR: a recusa é do código, não do usuário e da senha.
RE_RECUSA_CODIGO = re.compile(r"c[oó]digo[^.\n]{0,40}inv[aá]lido|invalid (authenticator|verification|one.time) code",
                              re.I)
# Prioridade na fila do navegador: protocolo, renúncia, consulta do evento, consulta pedida no chat, teste do login e a
# tela manual não esperam leituras longas de lista ou de autos (quem pediu está esperando na tela).
PRIORIDADE = {"protocolar": 0, "renunciar": 0, "opcoes_peticao": 0, "buscar": 0, "testar": 0, "tela": 0, "clicar": 0,
              "digitar": 0, "tecla": 0, "rolar": 0, "ir_login": 0, "codigo_atual": 0}
RE_CONTA_BLOQUEADA = re.compile(r"conta[^.\n]{0,40}(desativad|desabilitad|bloquead|suspens)|"
                                r"temporariamente (desativad|desabilitad|bloquead)", re.I)
# Projudi (desde 2026): a página inicial pede para escolher o tipo de acesso; advogados entram pelo cartão
# "Advogados, Partes…" (CPF/CNPJ e senha no SSO do TJPR), nunca pelo dos magistrados nem pelo do certificado.
SEL_ACESSO_EXTERNO = "li.externo"
RE_ACESSO_EXTERNO = re.compile(r"advogados,\s*partes", re.I)
# Depois do SSO, quem tem mais de um perfil escolhe "Advogado" (a Mesa do Advogado mostra também as intimações
# da sociedade); nunca o de gerente do escritório.
RE_TELA_PERFIL = re.compile(r"selecione o perfil|perfis vinculados", re.I)
JS_PERFIL_ADVOGADO = """() => {
  if (!document.body || !/selecione o perfil|perfis vinculados/i.test(document.body.innerText)) return false;
  const vis = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  const cands = [...document.querySelectorAll('td, th, a, span, div, li, label, button')]
    .filter((e) => vis(e) && /^advogad[oa]\\b/i.test((e.innerText || '').trim()));
  if (!cands.length) return false;
  cands.sort((a, b) => a.innerText.length - b.innerText.length);
  const el = cands[0];
  const alvo = el.querySelector('a, [onclick]') || el.closest('a, [onclick], tr, li, button') || el;
  document.querySelectorAll('[data-fl-perfil]').forEach((x) => x.removeAttribute('data-fl-perfil'));
  alvo.setAttribute('data-fl-perfil', '1');
  return true;
}"""
# Marca o campo de usuário: o último input de texto visível antes do campo de senha, no mesmo formulário.
JS_MARCAR_USUARIO = """(senha) => {
    const raiz = senha.form || senha.closest('form') || senha.ownerDocument.body;
    const todos = [...raiz.querySelectorAll('input')];
    const vis = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
    const i = todos.indexOf(senha);
    const cand = todos.slice(0, i).filter((e) => /^(text|email|tel|number|)$/i.test(e.getAttribute('type') || '')
        && vis(e) && !e.disabled && !e.readOnly);
    const u = cand.pop();
    if (!u) return false;
    u.setAttribute('data-fl-usuario', '1');
    return true;
}"""
# Atalho de troca de perfil do cabeçalho (ícone ao lado de "Atribuição: …"). Só vale o que está junto da Atribuição.
JS_TROCA_PERFIL = """() => {
  const vis = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  const re = /perfil|atribui/i;
  const els = [...document.querySelectorAll('a, img, button, [onclick]')].filter((e) => vis(e) && re.test(
    [e.title, e.alt, e.getAttribute('href'), e.getAttribute('onclick'), e.getAttribute('aria-label')].join(' ')));
  const el = els.find((e) => { const c = e.closest('div, td, tr, span, p'); return c && /atribui/i.test(c.innerText || ''); });
  if (!el) return false;
  const alvo = el.closest('a, button, [onclick]') || el;
  document.querySelectorAll('[data-fl-troca]').forEach((x) => x.removeAttribute('data-fl-troca'));
  alvo.setAttribute('data-fl-troca', '1');
  return true;
}"""
RE_LIBERACAO = re.compile(r"libera[çc][ãa]o (de|do) dispositivo|dispositivo n[ãa]o (autorizado|liberado|reconhecido)|"
                          r"novo dispositivo", re.I)
# Tribunal fora do ar ou em manutenção: não adianta digitar a senha (e cada envio conta como tentativa no SSO).
RE_MANUTENCAO = re.compile(r"em manuten[çc][ãa]o|manuten[çc][ãa]o (programada|preventiva|corretiva|do sistema)|"
                           r"(sistema|servi[çc]o|portal|p[aá]gina) (est[aá] )?(temporariamente )?indispon[ií]vel|"
                           r"temporariamente fora do ar|service (temporarily )?unavailable|bad gateway|"
                           r"gateway time-?out|internal server error|erro interno (do|no) servidor", re.I)
# Mensagens (dos coletores e das telas) de sessão que caiu no meio do trabalho.
RE_SESSAO_CAIU = re.compile(r"sess[ãa]o (pode ter )?(expir|encerr|termin|finaliz|ca[ií])|sess[ãa]o inv[aá]lida|"
                            r"n[ãa]o est[aá] logado|fa[çc]a (o )?login novamente|efetue (o )?login|"
                            r"usu[aá]rio n[ãa]o autenticado|login expirado|session (has )?expired", re.I)
# Erros do Chromium que são da rede (o tribunal não respondeu), não do app.
RE_ERRO_REDE = re.compile(r"net::ERR_|Timeout \d+ms exceeded|NS_ERROR_|ECONNRE|ETIMEDOUT", re.I)
# Quanto tempo o login automático fica parado depois de cada tipo de recusa. None: até o escritório corrigir o cadastro
# ou usar "Testar login" (ou concluir o acesso em "Ver a tela do tribunal"). Repetir sozinho uma senha ou um código
# recusados bloquearia a conta do advogado; o CAPTCHA e a liberação do dispositivo precisam de uma pessoa.
SUSPENSAO_LOGIN = {"credenciais": None, "codigo": None, "bloqueio": None, "captcha": None, "liberacao": None,
                   "confirmacao": None, "configuracao": None, "acesso_negado": 15 * 60, "inconclusivo": 10 * 60,
                   "recusa": 10 * 60}


class ErroSistema(RuntimeError):
    pass


class ErroLogin(ErroSistema):
    pass


class ErroInstabilidade(ErroSistema):
    """Falha passageira do tribunal ou da conexão (manutenção, erro 5xx, rede, tempo esgotado). Não suspende o login:
    o app tenta de novo sozinho mais tarde. `repetir`: vale uma nova tentativa já (rede, tempo esgotado); com o
    tribunal em manutenção, não adianta."""

    def __init__(self, mensagem, repetir=True):
        super().__init__(mensagem)
        self.repetir = repetir


class ErroConfiguracao(ErroSistema):
    """Falta ou está errado algo do cadastro (usuário, senha, endereço de login): só o escritório corrige, e nada é
    enviado ao tribunal enquanto isso."""


class ErroLoginInconclusivo(ErroSistema):
    """O login não chegou a uma tela conhecida (página diferente da esperada): recomeça do zero antes de desistir."""


class ErroRecusaLogin(ErroSistema):
    """O tribunal recusou o acesso (senha, código, conta bloqueada, CAPTCHA ou liberação do dispositivo). Só aqui o login
    automático fica suspenso (ver SUSPENSAO_LOGIN). Falhas passageiras não travam a fila."""

    def __init__(self, mensagem, tipo="recusa"):
        super().__init__(mensagem)
        self.tipo = tipo


class ErroExportacaoTribunal(ErroSistema):
    """A exportação completa não pôde ser usada (sem a opção, geração recusada, tempo esgotado, download inválido)."""


class ErroConsultaEproc(ErroSistema):
    pass


def _parametros_totp(valor):
    v = (valor or "").strip()
    algoritmo, digitos, periodo = "SHA1", 6, 30
    if v.lower().startswith("otpauth://"):
        uri = urlparse(v)
        q = parse_qs(uri.query, keep_blank_values=True)
        if uri.netloc.lower() != "totp" or any(len(q.get(k, [])) > 1 for k in ("secret", "algorithm", "digits", "period")):
            raise ValueError("O endereço precisa conter uma chave TOTP.")
        v = q.get("secret", [""])[0]
        algoritmo = q.get("algorithm", [algoritmo])[0].upper()
        digitos = int(q.get("digits", [digitos])[0])
        periodo = int(q.get("period", [periodo])[0])
    if algoritmo not in {"SHA1", "SHA256", "SHA512"} or digitos not in (6, 8) or periodo <= 0:
        raise ValueError("Parâmetros TOTP inválidos.")
    s = re.sub(r"[\s-]+", "", v).upper().rstrip("=")
    chave = base64.b32decode(s + "=" * (-len(s) % 8))
    if len(chave) < 5:
        raise ValueError("Chave TOTP curta demais.")
    return s, chave, algoritmo, digitos, periodo


def segredo_totp(valor):
    """Remove o rótulo pessoal do QR e conserva os parâmetros necessários ao autenticador."""
    s, _, algoritmo, digitos, periodo = _parametros_totp(valor)
    if (algoritmo, digitos, periodo) == ("SHA1", 6, 30):
        return s
    return "otpauth://totp/equipe?" + urlencode(dict(secret=s, algorithm=algoritmo, digits=digitos, period=periodo))


def codigo_totp(segredo, instante=None, digitos=None, periodo=None):
    _, chave, algoritmo, n, p = _parametros_totp(segredo)
    digitos, periodo = digitos or n, periodo or p
    contador = int((time.time() if instante is None else instante) // periodo)
    h = hmac.new(chave, struct.pack(">Q", contador), algoritmo.lower()).digest()
    o = h[-1] & 0x0F
    return str((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % (10 ** digitos)).zfill(digitos)


def restante_totp(segredo, instante):
    periodo = _parametros_totp(segredo)[-1]
    return periodo - int(instante) % periodo


def host_eproc(url, sistema="eproc"):
    """Origens em que o eproc do tribunal recebe autenticação: o próprio eproc e o SSO que ele usa.
    É também a trava de onde o app digita a senha: fora destes endereços, nunca."""
    try:
        u = urlparse(url)
        if u.scheme == "https" and u.port in (None, 443) and u.username is None and u.password is None:
            if u.hostname in (HOSTS[sistema], *TRIBUNAIS_EPROC[sistema]["sso"]):
                return u.hostname
    except (ValueError, KeyError):
        pass
    return None


def validar_totp(segredo):
    try:
        codigo_totp(segredo)
        return True
    except Exception:
        return False


def _scripts(sistema):
    """O coletor é o do programa (coletor_projudi.js ou coletor_eproc.js); o tribunal vai na frente, para o
    coletor do eproc saber em que endereço e de que tribunal está."""
    software = SOFTWARE[sistema]
    contexto = "globalThis.VIAJUD_SISTEMA = %s;" % json.dumps(
        {"sistema": sistema, "host": HOSTS[sistema], "tribunal": TRIBUNAL[sistema]})
    partes = [contexto] + [(COLETORES / n).read_text(encoding="utf-8")
                           for n in ("ponte.js", "coletor_comum.js", f"coletor_{software}.js")]
    return ";\n".join(partes)


class Navegador:
    def __init__(self, sistema):
        self.sistema = sistema
        self.eproc = eh_eproc(sistema)             # eproc de qualquer tribunal (o TJPR e os demais)
        self.ultimo_codigo = None                  # o SSO aceita cada código TOTP uma vez só (ver codigo_novo)
        self.fila = queue.PriorityQueue()
        self._ordem = itertools.count()
        self.pw = self.ctx = self.page = None
        self.guarda = False
        self.bloqueios = []
        self.ao_progresso = None
        self.ultimo_uso = time.time()
        self.estado = {"aberto": False, "logado": None, "mensagem": "", "ultimo_login": None,
                       "ocupado": False, "tarefa": "", "diagnostico": None, "sessao_confirmada": None,
                       "reconexoes": 0, "desvio_relogio": 0}
        self._codigo = None
        self.aberto_em = 0.0                       # quando o Chromium atual abriu (reciclagem)
        self._sessao_salva_em = 0.0
        self._amostras_relogio = deque(maxlen=7)   # relógio do tribunal (cabeçalho Date) menos o do servidor, em segundos
        self._status_principal = None              # status HTTP da última página aberta no quadro principal
        self._post_principal = False               # a página atual veio de um formulário enviado: não pode ser recarregada
        self._reiniciar_login = False              # o próximo login recomeça pela entrada estável (eproc)
        self._quadro_codigo = None                 # quadro em que o último código TOTP foi digitado
        self.senhas_no_login = 0
        self.ultimo_manual = 0.0                   # último uso da tela do tribunal por uma pessoa
        # Recusa do login (tipo, mensagem, desde, até): fica no banco, para um reinício do serviço não repetir sozinho uma
        # senha recusada (as tentativas automáticas acabariam bloqueando a conta).
        self.falha_login = self._carregar_suspensao()
        threading.Thread(target=self._laco, daemon=True, name=f"nav-{sistema}").start()

    # ------------------------------------------------------------ fila/thread
    def executar(self, nome, *args, timeout=3600, progresso=None, **kwargs):
        fut = self.agendar(nome, *args, progresso=progresso, **kwargs)
        try:
            return fut.result(timeout=timeout)
        except concurrent.futures.TimeoutError:
            fut.cancel()          # se ainda estiver na fila, não roda mais tarde, quando ninguém espera o resultado
            raise

    def agendar(self, nome, *args, progresso=None, **kwargs):
        """Põe o comando na fila. `progresso` recebe as mensagens só deste comando (não as de quem estiver antes)."""
        fut = concurrent.futures.Future()
        # O instante da entrada na fila mede quanto o comando esperou por outro trabalho do mesmo tribunal.
        self.fila.put((PRIORIDADE.get(nome, 1), next(self._ordem), (nome, args, kwargs, fut, progresso), time.monotonic()))
        return fut

    def _laco(self):
        while True:
            try:
                item = self.fila.get(timeout=60)
            except queue.Empty:
                self._ocioso()
                continue
            nome, args, kwargs, fut, progresso = item[2]
            if not fut.set_running_or_notify_cancel():
                continue
            self.ao_progresso = progresso
            self.estado.update(ocupado=True, tarefa=nome)
            inicio, espera_fila, ok = time.monotonic(), time.monotonic() - item[3], False
            self.espera_rede = 0.0
            try:
                fut.set_result(self._rodar(nome, args, kwargs))
                ok = True
            except Exception as e:  # noqa: BLE001
                if not isinstance(e, ErroSistema):
                    traceback.print_exc()
                if self._fechado():
                    self._fechar()
                fut.set_exception(e)
            finally:
                self.ao_progresso = None
                self.ultimo_uso = time.time()
                self.estado.update(ocupado=False, tarefa="")
                self._registrar_desempenho(nome, time.monotonic() - inicio, espera_fila, ok)

    def _rodar(self, nome, args, kwargs):
        """Executa o comando. Numa leitura (lista, autos) que encontra a sessão caída no meio, refaz o login e repete
        uma vez; o que já tinha sido lido é lido de novo, na sessão nova."""
        from .config import ORIGENS_2G
        if self.sistema in ORIGENS_2G and nome not in MANUAIS and nome not in (
                "listar", "testar", "login", "renovar", "manter_sessao", "fechar", "sair"):
            raise ErroSistema("A origem de 2º grau está disponível somente para listagem.")
        funcao = getattr(self, "_" + nome)
        if nome in MANUAIS:
            self.ultimo_manual = time.time()
        if nome not in RELER_APOS_RECONEXAO:
            return funcao(*args, **kwargs)
        try:
            resultado = funcao(*args, **kwargs)
        except Exception as e:  # noqa: BLE001
            if not self._sessao_caiu(e):
                raise
            self.estado["reconexoes"] += 1
            self.estado["logado"] = False
            self._progresso(f"{NOME_SISTEMA[self.sistema]}: a sessão caiu no meio da leitura; reconectando…")
            try:
                self._renovar()          # a tela pode ainda mostrar a sessão antiga: confere no próprio tribunal
            except Exception:  # noqa: BLE001 - o _preparar da nova tentativa reabre o que for preciso
                pass
            resultado = funcao(*args, **kwargs)
        self._sessao_confirmada()
        return resultado

    def _sessao_caiu(self, erro):
        """A falha foi a sessão do tribunal que caiu (e não um problema do processo, do cadastro ou do tribunal)?"""
        if isinstance(erro, (ErroLogin, ErroConfiguracao, ErroRecusaLogin, ErroInstabilidade)):
            return False
        if self._fechado():                       # o Chromium caiu no meio: reabre com a mesma sessão
            return True
        if RE_SESSAO_CAIU.search(str(erro)):
            return True
        try:
            return not self._identificar().get("logado") or self._tela_de_login()
        except Exception:  # noqa: BLE001
            return False

    # ------------------------------------------------------------ sessão
    def _ocioso(self):
        """Fila vazia (a cada minuto): mantém viva a sessão aberta; sem sessão, fecha o navegador depois de um tempo."""
        if not self.ctx or self.em_uso_manual():
            return
        try:
            parado = time.time() - self.ultimo_uso
            if not configurado(self.sistema):     # acesso removido em Configurações
                self._fechar(salvar=False)
                self._apagar_sessao_guardada()
            elif self.estado.get("logado") is not True:
                if parado > OCIOSO_MIN * 60:
                    self._fechar()
            elif parado >= MANTER_SESSAO_MIN * 60:
                self._manter_sessao()
        except Exception:  # noqa: BLE001 - o laço do navegador não pode parar
            traceback.print_exc()

    def em_uso_manual(self):
        return time.time() - self.ultimo_manual < MANUAL_S

    def _manter_sessao(self):
        """Renova a sessão parada com uma volta ao início no próprio tribunal; se ela caiu, refaz o login na hora."""
        self.estado.update(ocupado=True, tarefa="manter_sessao")
        try:
            if time.time() - self.aberto_em > RECICLAR_HORAS * 3600:
                self._reiniciar_navegador(restaurar=True)          # Chromium novo, mesma sessão
            self._renovar()
            if self._identificar().get("logado") and not self._tela_de_login():
                self._sessao_confirmada()
                return
            self.estado.update(logado=False, mensagem="A sessão do tribunal caiu; reconectando…")
            self.estado["reconexoes"] += 1
            self._preparar()
            self._sessao_confirmada()
            self.estado["mensagem"] = "Sessão do tribunal reconectada automaticamente."
        except ErroSistema as e:
            self.estado.update(logado=False, mensagem=str(e))
        except Exception as e:  # noqa: BLE001
            if RE_ERRO_REDE.search(str(e)) and not self._fechado():
                # Rede instável: a sessão pode continuar viva no tribunal. Confere de novo na próxima volta.
                self.estado["mensagem"] = "O tribunal não respondeu à renovação da sessão; nova tentativa em instantes."
            else:
                traceback.print_exc()
                self._fechar()
        finally:
            self.ultimo_uso = time.time()
            self.estado.update(ocupado=False, tarefa="")

    def _renovar(self):
        """Uma ida ao tribunal que renova a sessão e mostra se ela continua viva, sem abrir nada além do início.

        Projudi: o menu Início (o caminho que o Projudi espera; abrir a Mesa pela URL derruba a sessão) ou, sem ele, a
        entrada do sistema. eproc: recarrega a lista do painel, se for ela a página aberta (nunca uma página que veio
        de um formulário enviado, como a do protocolo); senão, segue o link do painel do menu ou a entrada estável."""
        self._abrir()
        url = self.page.url
        no_tribunal = urlparse(url).hostname == HOSTS[self.sistema]
        if not self.eproc:
            if not (no_tribunal and self._clicar_inicio()):
                self._ir(db.cfg_ler(f"{self.sistema}_url_inicio", "") or self._url_login())
            return
        acao = (parse_qs(urlparse(url).query).get("acao") or [""])[0]
        if no_tribunal and not self._post_principal and (acao in LISTAS_EPROC or lista_intimacoes_eproc(acao)):
            try:
                self.page.reload(wait_until="domcontentloaded")
            except Exception as e:  # noqa: BLE001
                raise self._erro_navegacao(e) from None
            self._esperar()
            return
        painel = None
        if no_tribunal:
            try:
                painel = self.page.evaluate("""(acoes) => {
                    const a = [...document.querySelectorAll('a[href*="acao="]')].find((x) => {
                        try { return acoes.includes(new URL(x.href).searchParams.get('acao')); } catch (e) { return false; }
                    });
                    return a ? a.href : null;
                }""", sorted(LISTAS_EPROC))
            except Exception:  # noqa: BLE001
                painel = None
        if painel and urlparse(painel).hostname == HOSTS[self.sistema]:
            self._ir(painel)
            return
        from .eproc_login import abrir
        abrir(self, self._url_login())
        self._esperar()

    def _ir(self, url):
        """Abre o endereço no quadro principal; falha de rede vira ErroInstabilidade (tenta de novo mais tarde)."""
        try:
            self.page.goto(url, wait_until="domcontentloaded")
        except Exception as e:  # noqa: BLE001
            if "interrupted by another navigation" not in str(e):
                raise self._erro_navegacao(e) from None
        self._esperar()

    def _erro_navegacao(self, erro):
        texto = str(erro)
        nome = NOME_SISTEMA[self.sistema]
        if RE_ERRO_REDE.search(texto) or "Timeout" in texto:
            return ErroInstabilidade(f"O {nome} não respondeu (sem conexão ou tempo esgotado). O sistema tenta de novo "
                                     "sozinho em alguns minutos.")
        return ErroInstabilidade(f"O navegador não conseguiu abrir o {nome}. O sistema tenta de novo sozinho em alguns "
                                 "minutos.")

    def _conferir_disponibilidade(self):
        """Sem sessão, antes de digitar a senha: o tribunal está no ar? Página de manutenção, erro 5xx ou página de erro
        do Chromium (sem rede) viram ErroInstabilidade, sem enviar nada ao tribunal."""
        url = self.page.url or ""
        nome = NOME_SISTEMA[self.sistema]
        if url.startswith("chrome-error:"):
            raise ErroInstabilidade(f"Sem conexão com o {nome} agora. O sistema tenta de novo sozinho em alguns minutos.")
        status = self._status_principal or 0
        if status >= 500:
            self._diagnostico("indisponivel")
            raise ErroInstabilidade(f"O {nome} está fora do ar (erro {status}). O sistema tenta de novo sozinho em alguns "
                                    "minutos.", repetir=False)
        # Página com por onde seguir (campos, botões, os cartões de acesso do Projudi): um aviso de manutenção futura
        # ("o sistema ficará indisponível no dia...") não impede o login. Só a página parada, sem nada, é manutenção.
        if self._campos_senha() or self._visiveis("input:not([type=hidden]), select, button, li.externo", 1):
            return
        if RE_MANUTENCAO.search(self._texto_pagina()):
            self._diagnostico("indisponivel")
            raise ErroInstabilidade(f"O {nome} está fora do ar ou em manutenção. O sistema tenta de novo sozinho em alguns "
                                    "minutos.", repetir=False)

    def _sessao_confirmada(self):
        """A sessão foi vista viva agora: registra e guarda os cookies dela (no máximo uma vez por minuto)."""
        self.estado.update(logado=True, sessao_confirmada=db.agora())
        if self.falha_login:
            self._liberar_login()       # concluído também pela tela do tribunal (CAPTCHA, liberação do dispositivo)
        if time.time() - self._sessao_salva_em > 60:
            self._salvar_sessao()

    # Cookies de sessão: o Chromium não os grava no perfil, e sem eles cada reabertura do navegador pediria login.
    def _arquivo_sessao(self):
        return PERFIS / f"{self.sistema}.sessao"

    def _salvar_sessao(self):
        try:
            if not self.ctx or self.estado.get("logado") is not True:
                return
            cookies = [c for c in self.ctx.cookies() if (c.get("expires") or -1) < 0]
            if not cookies:
                return
            dados = cripto.cifrar(json.dumps({"salvo_em": time.time(), "cookies": cookies}))
            arquivo = self._arquivo_sessao()
            temporario = arquivo.with_suffix(".tmp")
            temporario.write_text(dados, encoding="ascii")
            os.chmod(temporario, 0o600)
            os.replace(temporario, arquivo)
            self._sessao_salva_em = time.time()
        except Exception:  # noqa: BLE001 - guardar a sessão é uma facilidade, nunca motivo de falha
            pass

    def _restaurar_sessao(self):
        arquivo = self._arquivo_sessao()
        try:
            dados = json.loads(cripto.decifrar(arquivo.read_text(encoding="ascii")) or "{}")
        except (OSError, ValueError):
            return
        if time.time() - float(dados.get("salvo_em") or 0) > SESSAO_GUARDADA_HORAS * 3600:
            self._apagar_sessao_guardada()
            return
        presentes = {(c["name"], c["domain"], c["path"]) for c in self.ctx.cookies()}
        campos = ("name", "value", "domain", "path", "expires", "httpOnly", "secure", "sameSite")
        novos = [{k: c[k] for k in campos if k in c} for c in dados.get("cookies") or []
                 if (c.get("name"), c.get("domain"), c.get("path")) not in presentes]
        try:
            if novos:
                self.ctx.add_cookies(novos)
        except Exception:  # noqa: BLE001 - um cookie recusado não impede o login normal
            pass

    def _apagar_sessao_guardada(self):
        self._arquivo_sessao().unlink(missing_ok=True)
        self._sessao_salva_em = 0.0

    def _reiniciar_navegador(self, restaurar=True):
        """Fecha e reabre o Chromium. Com `restaurar`, a sessão continua; sem, recomeça sem os cookies de sessão (os
        persistentes, como o "Mantenha-me conectado" e o dispositivo confiável, ficam no perfil)."""
        if restaurar:
            self._salvar_sessao()
        else:
            self._apagar_sessao_guardada()
        self._fechar(salvar=False)
        self._abrir()

    # Recusa do login guardada no banco (ver SUSPENSAO_LOGIN).
    def _chave_suspensao(self):
        return f"{self.sistema}_login_suspenso"

    def _carregar_suspensao(self):
        try:
            dados = json.loads(db.cfg_ler(self._chave_suspensao(), "") or "null")
        except Exception:  # noqa: BLE001 - banco ainda não iniciado ou valor inválido
            return None
        return dados if isinstance(dados, dict) and dados.get("mensagem") else None

    def suspensao(self):
        """A recusa que ainda impede o login automático, ou None."""
        f = self.falha_login
        if not f or (f.get("ate") is not None and time.time() >= f["ate"]):
            return None
        return f

    def _suspender(self, erro):
        tipo = getattr(erro, "tipo", "inconclusivo" if isinstance(erro, ErroLoginInconclusivo) else "recusa")
        duracao = SUSPENSAO_LOGIN.get(tipo, 10 * 60)
        agora = time.time()
        seguidas = 1
        anterior = self.falha_login or {}
        if tipo == "inconclusivo" and anterior.get("tipo") == "inconclusivo":
            # Página desconhecida de novo: espera cada vez mais (10 min, 30 min, 2 h) e, na quarta vez, para de tentar
            # sozinho — uma senha recusada com uma mensagem que o app não reconhece não pode ser repetida o dia todo.
            seguidas = int(anterior.get("seguidas") or 1) + 1
            duracao = (10 * 60, 30 * 60, 2 * 3600, None)[min(seguidas, 4) - 1]
        self.falha_login = {"tipo": tipo, "mensagem": str(erro), "desde": agora, "seguidas": seguidas,
                            "ate": None if duracao is None else agora + duracao}
        db.cfg_gravar(self._chave_suspensao(), json.dumps(self.falha_login, ensure_ascii=False))
        self._apagar_sessao_guardada()

    def _liberar_login(self):
        self.falha_login = None
        db.executar("DELETE FROM config WHERE chave=?", (self._chave_suspensao(),))

    def _mensagem_suspensao(self, f):
        motivo = f["mensagem"].rstrip(".")
        if f.get("ate") is None:
            return (f"O último login foi recusado: {motivo}. O sistema não tenta de novo sozinho, para não bloquear a "
                    "conta: corrija em Configurações › Tribunais e use “Testar login”.")
        quando = time.strftime("%H:%M", time.localtime(f["ate"]))
        return (f"O último login falhou há poucos minutos: {motivo}. O sistema tenta de novo sozinho a partir das "
                f"{quando}; para tentar agora, use “Testar login” em Configurações › Tribunais.")

    # Relógio do tribunal: o SSO confere o código TOTP pelo relógio dele. Com o do servidor adiantado ou atrasado, o
    # código certo é recusado; o cabeçalho Date das respostas do tribunal mostra a diferença.
    def _amostrar_relogio(self, resposta):
        try:
            req = resposta.request
            if req.resource_type != "document":
                return
            u = urlparse(resposta.url)
            host = u.hostname or ""
            if (host != HOSTS[self.sistema] and host not in self._hosts_sso() and not host.startswith("sso.")
                    and "/realms/" not in u.path):
                return
            if req.frame == self.page.main_frame and req.is_navigation_request():
                self._status_principal = resposta.status
                self._post_principal = req.method == "POST"
            data = resposta.headers.get("date")
            if data:
                self._amostras_relogio.append(parsedate_to_datetime(data).timestamp() + 0.5 - time.time())
                desvio = statistics.median(self._amostras_relogio)
                self.estado["desvio_relogio"] = round(desvio) if abs(desvio) >= DESVIO_MINIMO_S else 0
        except Exception:  # noqa: BLE001
            pass

    def _hosts_sso(self):
        if self.eproc:
            return TRIBUNAIS_EPROC[self.sistema]["sso"]
        return ("sso.tjpr.jus.br",)

    def agora_tribunal(self):
        """O instante pelo relógio do tribunal (o do servidor, se a diferença for pequena ou desconhecida)."""
        if len(self._amostras_relogio) < 2:
            return time.time()
        desvio = statistics.median(self._amostras_relogio)
        return time.time() + (desvio if abs(desvio) >= DESVIO_MINIMO_S else 0)

    # ------------------------------------------------------------- navegador
    def _fechado(self):
        try:
            return self.page is None or self.page.is_closed()
        except Exception:
            return True

    def _abrir(self):
        if self.ctx and not self._fechado():
            return
        self._fechar()
        try:
            self._lancar()
        except Exception:  # noqa: BLE001 - uma segunda tentativa, depois de uma pausa (falta de memória momentânea)
            self._fechar(salvar=False)
            time.sleep(3)
            try:
                self._lancar()
            except Exception as e:  # noqa: BLE001
                self._fechar(salvar=False)
                detalhe = (str(e).strip().splitlines() or [e.__class__.__name__])[0][:200]
                raise ErroInstabilidade(f"O navegador do servidor (Chromium) não abriu: {detalhe}. Reinicie o serviço; se "
                                        "continuar, rode a atualização do Viajud, que reinstala o navegador.",
                                        repetir=False) from None

    def _lancar(self):
        from playwright.sync_api import sync_playwright
        self.pw = sync_playwright().start()
        exe = os.environ.get("VIAJUD_CHROMIUM") or None      # padrão: o Chromium instalado pelo Playwright
        ua = db.cfg_ler("navegador_ua", "")
        if not ua:
            b = self.pw.chromium.launch(headless=True, executable_path=exe)
            try:
                ua = b.new_page().evaluate("navigator.userAgent").replace("HeadlessChrome", "Chrome")
            finally:
                b.close()
            db.cfg_gravar("navegador_ua", ua)
        perfil = PERFIS / self.sistema
        perfil.mkdir(parents=True, exist_ok=True)
        self.ctx = self.pw.chromium.launch_persistent_context(
            str(perfil), headless=True, executable_path=exe, user_agent=ua, locale="pt-BR", timezone_id=horario.ZONA_IANA,
            viewport={"width": 1366, "height": 900}, bypass_csp=True, accept_downloads=False,
            args=["--disable-dev-shm-usage", "--no-first-run", "--no-default-browser-check"])
        self.ctx.set_default_timeout(30000)
        self.ctx.set_default_navigation_timeout(60000)
        self.page = self.ctx.pages[0] if self.ctx.pages else self.ctx.new_page()
        for extra in self.ctx.pages[1:]:
            try:
                extra.close()
            except Exception:
                pass
        self.page.expose_function("__flProgresso", self._progresso)
        self.ctx.route("**/*", self._rota)
        self.page.on("dialog", self.descartar_dialogo)
        self.page.on("response", self._amostrar_relogio)
        self._status_principal, self._post_principal = None, False
        self.aberto_em = time.time()
        self._restaurar_sessao()             # a sessão aberta antes de o navegador fechar continua valendo
        self.estado.update(aberto=True, mensagem="Navegador aberto.")

    @staticmethod
    def descartar_dialogo(dialogo):
        dialogo.dismiss()

    def _fechar(self, salvar=True):
        if salvar:
            self._salvar_sessao()
        for obj, metodo in ((self.ctx, "close"), (self.pw, "stop")):
            try:
                if obj:
                    getattr(obj, metodo)()
            except Exception:
                pass
        self.pw = self.ctx = self.page = None
        self.estado.update(aberto=False, logado=None)

    def _progresso(self, texto):
        self.estado["mensagem"] = texto
        if self.ao_progresso:
            try:
                self.ao_progresso(texto)
            except Exception:
                pass

    def _proibido(self, url):
        u = urlparse(url)
        if u.hostname != HOSTS[self.sistema]:
            return False
        if self.sistema == "projudi":
            return bool(PROIBIDO_PROJUDI.search(u.path))
        acao = (parse_qs(u.query).get("acao") or [""])[0]
        return (acao not in LISTAS_EPROC and acao not in EXPORTACAO_EPROC and not lista_intimacoes_eproc(acao)
                and bool(PROIBIDO_EPROC.search(acao)))

    def _descrever_bloqueios(self, urls):
        """Avisos da guarda sem o endereço completo: a URL leva o token da sessão e iria para a tela e para a IA."""
        nomes = []
        for url in urls:
            u = urlparse(url)
            nome = (parse_qs(u.query).get("acao") or [""])[0] if self.eproc else u.path.rsplit("/", 1)[-1]
            nomes.append(nome or "página")
        return [f"Por segurança, uma página do tribunal não foi aberta durante a leitura ({n})." for n in dict.fromkeys(nomes)]

    def _rota(self, route, request):
        if getattr(self, "guarda_relacionados", False):
            u = urlparse(request.url)
            rotas = {"/projudi/processo/recursal/recurso.do", "/projudi/processo.do",
                     "/projudi/processo/navegarProcesso.do", "/projudi/processo/resumo.do",
                     "/projudi/arquivo.do", "/projudi/processo/arquivo.do"}
            mesmo_portal = u.scheme == "https" and u.netloc == HOSTS[self.sistema]
            # O quadro menumov carrega o índice por um único POST de consulta, gerado pela própria página.
            # Nenhum formulário, URL recebida da IA, ação com actionType ou POST de outro quadro é aceito.
            if mesmo_portal and request.method == "POST" and u.path == "/projudi/ajaxUtils.do":
                query = parse_qs(u.query)
                corpo = parse_qs(request.post_data or "")
                try:
                    fr = request.frame
                    pai = fr.parent_frame
                    chave = query.get("_tj", [])
                    dummy = corpo.get("dummy", [])
                    if (fr.name == "menumov" and pai and urlparse(fr.url).path == "/projudi/processo/navegarProcesso.do"
                            and urlparse(pai.url).path == "/projudi/processo/navegarProcesso.do"
                            and id(fr) not in self.quadros_indice_relacionado and set(query) == {"_tj"} and set(corpo) == {"dummy"}
                            and len(chave) == len(dummy) == 1 and re.fullmatch(r"[a-fA-F0-9]{64,4096}", chave[0])
                            and len(dummy[0]) <= 60):
                        self.quadros_indice_relacionado[id(fr)] = fr
                        route.continue_()
                        return
                except Exception as exc:
                    self.bloqueios.append("guarda-indice:" + type(exc).__name__)
            leitura = (request.method == "GET" and mesmo_portal and not self._proibido(request.url))
            if not leitura or (request.resource_type in ("document", "xhr", "fetch") and u.path not in rotas):
                if request.resource_type in ("document", "xhr", "fetch"):
                    self.bloqueios.append(u.path[:160])
                route.abort()
                return
        try:
            if self.guarda and request.resource_type in ("document", "xhr", "fetch") and self._proibido(request.url):
                self.bloqueios.append(request.url[:200])
                route.abort()
                return
        except Exception:
            pass
        route.continue_()

    def _diagnostico(self, motivo):
        try:
            nome = f"{self.sistema}_{horario.agora():%Y%m%d_%H%M%S}_{motivo}.png"
            opcoes = {}
            if self.eproc and motivo != "teste":
                opcoes["mask"] = [fr.locator("input:visible") for fr in self.page.frames]
            self.page.screenshot(path=str(DIAGNOSTICO / nome), full_page=True, timeout=5000, **opcoes)
            if motivo in ("credenciais", "login", "liberacao"):
                # O HTML da tela de login (sem o que foi digitado: o valor dos campos não vai para o HTML) mostra
                # como o tribunal montou o formulário — foi o que faltou para entender o código em caixas do SSO.
                partes = []
                for fr in self.page.frames:
                    try:
                        partes.append(f"<!-- frame: {fr.url} -->\n{fr.content()}")
                    except Exception:
                        continue
                (DIAGNOSTICO / nome.replace(".png", ".html")).write_text("\n".join(partes), encoding="utf-8")
            for padrao in ("png", "html"):
                for a in sorted(DIAGNOSTICO.glob(f"{self.sistema}_*.{padrao}"))[:-20]:
                    a.unlink(missing_ok=True)
            self.estado["diagnostico"] = nome
            return nome
        except Exception:
            return None

    def _esperar(self, ms=15000):
        """Espera a página carregar. A rede ociosa só até 4 s: as páginas do eproc mantêm conexões abertas (websocket,
        avisos), e esperar por ela até o limite somava até 15 s a cada navegação."""
        inicio = time.monotonic()
        try:
            self.page.wait_for_load_state("load", timeout=ms)
            self.page.wait_for_load_state("networkidle", timeout=min(ms, ESPERA_REDE_MS))
        except Exception:
            pass
        time.sleep(0.8)
        self.espera_rede = getattr(self, "espera_rede", 0.0) + time.monotonic() - inicio

    def _registrar_desempenho(self, nome, duracao, espera_fila, ok):
        """Uma linha por comando do navegador em diagnostico/desempenho.jsonl (as últimas 2000): quanto durou, quanto
        esperou na fila do tribunal e quanto foi de espera por página. Mostra o que deixa o app lento."""
        if nome in ("tela", "clicar", "digitar", "tecla", "rolar"):
            return
        try:
            linha = json.dumps({"em": horario.agora().strftime("%Y-%m-%d %H:%M:%S"), "sistema": self.sistema,
                                "comando": nome, "s": round(duracao, 1), "fila_s": round(espera_fila, 1),
                                "paginas_s": round(getattr(self, "espera_rede", 0.0), 1), "ok": ok})
            arquivo = DIAGNOSTICO / "desempenho.jsonl"
            with _TRAVA_DESEMPENHO:
                with arquivo.open("a", encoding="utf-8") as f:
                    f.write(linha + "\n")
                if arquivo.stat().st_size > 400_000:
                    linhas = arquivo.read_text(encoding="utf-8").splitlines()[-2000:]
                    arquivo.write_text("\n".join(linhas) + "\n", encoding="utf-8")
        except Exception:  # noqa: BLE001 - medir nunca atrapalha o trabalho
            pass

    def _visiveis(self, seletor, limite=12):
        achados = []
        for fr in self.page.frames:
            try:
                loc = fr.locator(seletor)
                for i in range(min(loc.count(), limite)):
                    el = loc.nth(i)
                    if el.is_visible():
                        achados.append((fr, el))
            except Exception:
                continue
        return achados

    def _texto_pagina(self):
        partes = []
        for fr in self.page.frames:
            try:
                partes.append(fr.evaluate("() => document.body ? document.body.innerText.slice(0, 4000) : ''"))
            except Exception:
                pass
        return " ".join(partes)

    # ----------------------------------------------------------------- coletor
    def _injetar(self):
        if self._codigo is None:
            self._codigo = _scripts(self.sistema)
        self.page.evaluate("(c) => { (0, eval)(c); return true; }", self._codigo)

    def _diagnostico_quadro(self, msg):
        """Quadro oculto que estourou o tempo: grava a página em que parou e o que a guarda barrou."""
        try:
            q = self.page.evaluate("() => { const q = globalThis.__FL_ULTIMO_QUADRO__; globalThis.__FL_ULTIMO_QUADRO__ = null; return q; }")
            if not q:
                return
            nome = f"{self.sistema}_{horario.agora():%Y%m%d_%H%M%S}_quadro.html"
            cab = {"comando": (msg or {}).get("cmd"), "pedido": q.get("pedido"), "url": q.get("url"),
                   "estado": q.get("estado"), "erro": q.get("erro"), "bloqueios": list(dict.fromkeys(self.bloqueios))}
            (DIAGNOSTICO / nome).write_text(f"<!-- {json.dumps(cab, ensure_ascii=False)} -->\n{q.get('html') or ''}",
                                            encoding="utf-8")
        except Exception:
            pass

    def _comando(self, msg, guarda=True):
        self._injetar()
        self.bloqueios = []
        self.guarda = guarda
        try:
            r = self.page.evaluate("(m) => globalThis.__FL_COMANDO__(m)", msg)
        finally:
            self.guarda = False
        if not isinstance(r, dict) or not r.get("ok"):
            self._diagnostico_quadro(msg)
            if self.eproc and isinstance(r, dict) and r.get("codigo") == "eproc_reabrir_consulta":
                raise ErroConsultaEproc(r["erro"])
            if isinstance(r, dict) and r.get("codigo") == "exportacao":
                raise ErroExportacaoTribunal(r["erro"])
            raise ErroSistema((r or {}).get("erro") if isinstance(r, dict) else "Falha no coletor.")
        if self.bloqueios:
            r.setdefault("avisos_guarda", list(dict.fromkeys(self.bloqueios)))
        return r

    def _identificar(self):
        try:
            if (not self.page.url.startswith("http") or
                    (self.eproc and host_eproc(self.page.url, self.sistema) != HOSTS[self.sistema])):
                return {"logado": False, "pagina": "vazia"}
            return self._comando({"cmd": "identificar"}, guarda=False)
        except Exception:
            return {"logado": False, "pagina": "desconhecida"}

    # ------------------------------------------------------------------ login
    def _url_login(self):
        url = (db.cfg_ler(f"{self.sistema}_url_login", "") or "").strip() or URL_SISTEMA[self.sistema]
        if self.eproc and not host_eproc(url, self.sistema):
            raise ErroConfiguracao(f"Confira o endereço de login do {NOME_SISTEMA[self.sistema]} em Configurações › "
                                   f"Tribunais. Use o portal ou o login oficial do {TRIBUNAL[self.sistema]}.")
        return url

    def _credenciais(self):
        usuario = cripto.segredo_ler(f"{self.sistema}_usuario")
        senha = cripto.segredo_ler(f"{self.sistema}_senha")
        totp = cripto.segredo_ler(f"{self.sistema}_totp")
        if not usuario or not senha:
            raise ErroConfiguracao(f"Cadastre o usuário e a senha do {NOME_SISTEMA[self.sistema]} em Configurações.")
        return usuario, senha, totp

    def _clicar_botao(self, fr, el_ref):
        """Clica no botão de envio do mesmo formulário do campo; se não houver, tecla Enter.

        Se o campo sumiu (a página enviou o formulário sozinha, como a tela do código do SSO do TJPR ao
        completar o 6º dígito), não há o que clicar: segue sem erro e o laço do login reavalia a tela."""
        try:
            achou = el_ref.evaluate(
                """(campo, padrao) => {
                    const re = new RegExp(padrao, 'i');
                    const raiz = campo.form || campo.closest('form') || campo.ownerDocument.body;
                    const vis = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
                    const bts = [...raiz.querySelectorAll('button, input[type=submit], input[type=button], a.btn, a[role=button]')]
                      .filter((b) => vis(b) && !b.disabled && re.test((b.value || b.textContent || '').trim()));
                    if (!bts.length) return false;
                    bts[0].setAttribute('data-fl-botao', '1');
                    return true;
                }""", RE_BOTAO_LOGIN.pattern, timeout=3000)
        except Exception:
            achou = False
        try:
            if achou:
                fr.locator('[data-fl-botao="1"]').first.click(timeout=5000)
            else:
                el_ref.press("Enter", timeout=5000)
        except Exception:
            if self._ainda_na_tela(el_ref):
                raise

    @staticmethod
    def _ainda_na_tela(el):
        try:
            return el.count() > 0
        except Exception:                     # quadro desfeito pela navegação
            return False

    def _marcar_lembrar(self):
        for fr, cb in self._visiveis('input[type="checkbox"]'):
            try:
                rotulo = cb.evaluate("""(c) => {
                    const l = (c.id && c.ownerDocument.querySelector('label[for="' + c.id + '"]')) || c.closest('label');
                    return (l ? l.textContent : (c.parentElement ? c.parentElement.textContent : '')) || '';
                }""", timeout=3000)
                if RE_LEMBRAR.search(rotulo or "") and not cb.is_checked(timeout=3000):
                    cb.check(timeout=3000)
            except Exception:
                continue

    def _campos_senha(self):
        campos = self._visiveis(SEL_SENHA)
        if campos or not self.eproc:
            return campos
        # No SSO do eproc, o campo visível e mascarado alimenta o password oculto.
        return [(fr, el) for fr, el in self._visiveis(SEL_SENHA_EPROC)
                if urlparse(fr.url).hostname in TRIBUNAIS_EPROC[self.sistema]["sso"]]

    def _preencher_usuario_senha(self, usuario, senha):
        candidatos = self._campos_senha()
        if not candidatos:
            return False

        def pontos(par):
            try:
                t = par[1].evaluate("(s) => ((s.closest('form') || s.closest('div') || {}).textContent || '')",
                                    timeout=3000)
                return 1 if re.search(r"advogad", t, re.I) else 0
            except Exception:
                return 0
        fr, campo_senha = sorted(candidatos, key=pontos, reverse=True)[0]
        try:
            tem_usuario = campo_senha.evaluate(JS_MARCAR_USUARIO, timeout=5000)
        except Exception:                     # a página mudou no meio: reavalia na próxima volta
            return False
        if not tem_usuario:
            raise ErroSistema("Campo de usuário não encontrado na tela de login.")
        campo_usuario = fr.locator('[data-fl-usuario="1"]').first
        try:
            campo_usuario.fill("", timeout=10000)
            campo_usuario.type(usuario, delay=35, timeout=10000)
            campo_senha.fill("", timeout=10000)
            campo_senha.type(senha, delay=35, timeout=10000)
        except Exception:                     # a página mudou no meio (redirecionamento do SSO): reavalia
            return False
        self._marcar_lembrar()                # "Mantenha-me conectado": a sessão fica no perfil do navegador
        self.senhas_no_login = getattr(self, "senhas_no_login", 0) + 1
        self._clicar_botao(fr, campo_senha)
        return True

    def _escolher_perfil(self):
        """Na tela "Selecione o Perfil de Usuário do Projudi", clica no perfil Advogado. Devolve True se clicou."""
        if self.sistema != "projudi" or not RE_TELA_PERFIL.search(self._texto_pagina()):
            return False
        for fr in self.page.frames:
            try:
                if fr.evaluate(JS_PERFIL_ADVOGADO):
                    fr.locator('[data-fl-perfil="1"]').first.click(timeout=10000)
                    self._esperar()
                    return True
            except Exception:
                continue
        self._diagnostico("perfil")
        raise ErroSistema("O Projudi pediu para escolher o perfil, mas o perfil Advogado não foi encontrado. Escolha pela "
                          "tela do navegador (Configurações) e tente de novo.")

    def _escolher_acesso_externo(self):
        """Clica no cartão "Advogados, Partes…" da página inicial do Projudi. Devolve True se clicou."""
        if self.sistema != "projudi":
            return False
        for fr in self.page.frames:
            try:
                loc = fr.locator(SEL_ACESSO_EXTERNO)
                if not loc.count():
                    loc = fr.locator("li, a, div[onclick], button").filter(has_text=RE_ACESSO_EXTERNO)
                for i in range(min(loc.count(), 5)):
                    el = loc.nth(i)
                    if el.is_visible():
                        el.click(timeout=10000)
                        return True
            except Exception:
                continue
        return False

    @staticmethod
    def _tipo_campo(el):
        try:
            return (el.get_attribute("type", timeout=2000) or "text").lower()
        except Exception:                     # o campo sumiu (a página mudou): não serve
            return "hidden"

    def _preencher_codigo(self, totp, apos_senha):
        texto = self._texto_pagina()
        # "Selecione o Perfil" já é depois do código; o campo "Buscar" dessa tela não é o do código
        if RE_TELA_PERFIL.search(texto) or not (apos_senha or RE_TELA_2FA.search(texto)):
            return False
        candidatos = [c for c in self._visiveis(SEL_CODIGO)] or [
            c for c in self._visiveis('input[maxlength="6"]')]
        candidatos = [c for c in candidatos if self._tipo_campo(c[1]) not in
                      ("hidden", "checkbox", "radio", "submit", "button", "password")]
        if not candidatos:
            return False
        if not totp:
            raise ErroRecusaLogin(f"O {NOME_SISTEMA[self.sistema]} pediu o código de autenticação. Cadastre a chave TOTP "
                                  "em Configurações.", tipo="configuracao")
        fr, campo = candidatos[0]
        self._marcar_lembrar()
        codigo = self.codigo_novo(totp)
        self._marcar_pagina(fr)              # a resposta ao código é a página que vier depois desta
        self._quadro_codigo = fr
        # O campo em caixas do SSO do TJPR envia o formulário sozinho no 6º dígito. Clicar em "Entrar" depois disso
        # mandava o mesmo código uma segunda vez, e o Keycloak (que aceita cada código uma vez só) respondia "Código
        # autenticador inválido" — mesmo com a chave certa. Por isso o envio da própria página é vigiado.
        enviado = []

        def ao_pedir(req):
            if req.method == "POST" and req.is_navigation_request():
                enviado.append(req.url)

        self.page.on("request", ao_pedir)
        try:
            caixas = self._caixas_codigo(fr, campo, len(codigo))
            if caixas:
                self._digitar_em_caixas(caixas, codigo, enviado)
            else:
                campo.fill("", timeout=10000)
                campo.type(codigo, delay=40, timeout=10000)
            if not enviado:
                self._completar_codigo_oculto(campo, codigo)
            fim = time.monotonic() + 1.5                 # dá tempo de a página enviar por conta própria
            while not enviado and time.monotonic() < fim:
                self.page.wait_for_timeout(100)
        except Exception:
            if not enviado:
                return False
        finally:
            self.page.remove_listener("request", ao_pedir)
        if not enviado:
            self._clicar_botao(fr, campo)
        return True

    def codigo_novo(self, totp):
        """O código TOTP a enviar: nem prestes a expirar, nem igual ao último enviado por este navegador.
        O Keycloak do TJPR recusa um código já usado ("Código autenticador inválido"); dois logins seguidos dentro
        dos mesmos 30 segundos (a troca de perfil, um novo teste) mandariam o mesmo código. Aí espera o próximo.
        As duas condições são conferidas de novo depois de cada espera: um ajuste do relógio do servidor (NTP)
        durante o sleep acordava cedo demais e reenviava o código já usado.
        O instante é o do relógio do tribunal (agora_tribunal): com o do servidor fora de hora, o código certo seria
        recusado."""
        for _ in range(4):
            agora = self.agora_tribunal()
            restante = restante_totp(totp, agora)
            if restante < 4:                  # evita enviar um código prestes a expirar
                time.sleep(restante + 1)
                continue
            codigo = codigo_totp(totp, agora)
            if codigo != self.ultimo_codigo:
                break
            self.estado["mensagem"] = "Aguardando o próximo código do autenticador…"
            time.sleep(restante + 1)
        else:
            codigo = codigo_totp(totp, self.agora_tribunal())
        self.ultimo_codigo = codigo
        return codigo

    @staticmethod
    def _marcar_pagina(quadro):
        """Marca o documento em que o código foi digitado: enquanto a marca estiver lá, a resposta ainda não chegou e
        o aviso de "código inválido" na tela é o do envio anterior."""
        try:
            quadro.evaluate("() => { window.__flCodigoEnviado = Date.now(); }")
        except Exception:  # noqa: BLE001 - a página já mudou
            pass

    @staticmethod
    def pagina_respondeu(quadro, limite_ms=6000):
        """O documento do quadro já é outro desde a marca (a resposta ao envio chegou)? Num login que responde sem
        trocar de página (o aviso aparece na mesma tela), passados `limite_ms` a tela atual já é a resposta."""
        if quadro is None:
            return True
        try:
            decorrido = quadro.evaluate("() => window.__flCodigoEnviado ? Date.now() - window.__flCodigoEnviado : -1")
        except Exception:  # noqa: BLE001 - quadro desfeito pela navegação: a página mudou
            return True
        return decorrido < 0 or decorrido > limite_ms

    # Campo do código dividido em caixas de um dígito ("Código de uso único" do SSO do TJPR, desde 11/2026).
    # Digitar os 6 números na primeira caixa dependia de a página passar o foco para a seguinte a cada tecla; quando
    # ela não passa, o código chega incompleto e o tribunal responde "Código autenticador inválido".
    _MARCAR_CAIXAS = """(c, n) => {
        const raiz = c.form || c.closest('form') || c.ownerDocument;
        const tipo = (i) => (i.getAttribute('type') || 'text').toLowerCase();
        const visivel = (i) => !!(i.offsetWidth || i.offsetHeight || i.getClientRects().length);
        const caixas = [...raiz.querySelectorAll('input')].filter((i) =>
            visivel(i) && !i.disabled && ['text', 'tel', 'number', 'password', ''].includes(tipo(i))
            && !/user|login|cpf|email/i.test(i.name + ' ' + i.id) && (i.maxLength === 1 || i.size === 1));
        raiz.querySelectorAll('[data-fl-caixa]').forEach((i) => i.removeAttribute('data-fl-caixa'));
        if (caixas.length < 4 || caixas.length > 8 || caixas.length !== n || !caixas.includes(c)) return 0;
        caixas.forEach((i, k) => i.setAttribute('data-fl-caixa', String(k)));
        return caixas.length;
    }"""

    def _caixas_codigo(self, fr, campo, digitos):
        """As caixas de um dígito do campo do código, em ordem; [] quando o campo é um só."""
        if not campo.evaluate(self._MARCAR_CAIXAS, digitos, timeout=5000):
            return []
        return [fr.locator(f'[data-fl-caixa="{k}"]') for k in range(digitos)]

    @staticmethod
    def _digitar_em_caixas(caixas, codigo, enviado):
        """Um dígito em cada caixa, com o foco posto pelo app (não depende do avanço automático da página).
        `enviado` se enche quando a própria página envia o formulário (no último dígito): aí não há o que conferir."""
        for caixa, digito in zip(caixas, codigo):
            caixa.fill("", timeout=5000)
            caixa.press(digito, timeout=5000)
        # O formulário em caixas costuma se enviar sozinho logo depois do último dígito, às vezes com um pequeno
        # atraso. Conferir as caixas de uma página que já está indo embora esgotava o tempo e derrubava um login que
        # tinha dado certo: primeiro espera esse envio.
        pagina = caixas[0].page
        fim = time.monotonic() + 1.5
        while not enviado and time.monotonic() < fim:
            pagina.wait_for_timeout(100)
        if enviado:
            return

        def ler():
            try:
                return "".join(c.input_value(timeout=2000) for c in caixas)
            except Exception:  # noqa: BLE001
                if enviado or not Navegador._ainda_na_tela(caixas[0]):
                    return None                 # a página enviou o código e mudou: não há o que conferir
                raise
        lido = ler()
        if lido is None:
            return
        if lido != codigo:
            # A página reescreveu as caixas (avançou o foco por conta própria): o preenchimento direto vale para todas.
            for caixa, digito in zip(caixas, codigo):
                caixa.fill(digito, timeout=5000)
            lido = ler()
            if lido is None:
                return
        if lido != codigo:
            raise ErroSistema("O campo do código de uso único não recebeu os seis dígitos.")

    @staticmethod
    def _completar_codigo_oculto(campo, codigo):
        """Campos de várias caixas costumam juntar o código num campo oculto do formulário (otp, totp, code...). Se a
        página não o preencheu, ele recebe o mesmo código — o tribunal lê o código por ele."""
        campo.evaluate("""(c, codigo) => {
            const form = c.form || c.closest('form');
            if (!form) return;
            for (const i of form.querySelectorAll('input[type=hidden]')) {
                if (/^(otp|totp|code|codigo|token|one-?time)/i.test(i.name || i.id || '') && i.value !== codigo) {
                    i.value = codigo;
                    i.dispatchEvent(new Event('input', { bubbles: true }));
                    i.dispatchEvent(new Event('change', { bubbles: true }));
                }
            }
        }""", codigo)

    def _login(self, forcar=False):
        """Login automático. Recusa do tribunal: para e suspende as tentativas automáticas (SUSPENSAO_LOGIN). Falha
        sem recusa (tribunal lento ou fora do ar, página diferente da esperada): tenta de novo, primeiro numa tela
        limpa e depois num Chromium novo, antes de desistir. `forcar` (Testar login) ignora a suspensão."""
        suspensa = None if forcar else self.suspensao()
        if suspensa:
            raise ErroLogin(self._mensagem_suspensao(suspensa))
        ultima = None
        feitas = 0
        self.senhas_no_login = 0            # envios da senha neste login, somando as novas tentativas
        for tentativa in range(TENTATIVAS_LOGIN):
            if tentativa:
                instavel = isinstance(ultima, ErroInstabilidade)
                if (instavel and (not ultima.repetir or tentativa > 1)) or self.senhas_no_login >= 2:
                    # Tribunal em manutenção (só mais tarde) ou senha já enviada duas vezes sem resposta clara: mais
                    # envios poderiam contar como tentativas erradas e bloquear a conta.
                    break
                self._preparar_nova_tentativa(tentativa, ultima)
            feitas += 1
            try:
                info = self._login_tentativa()
            except ErroRecusaLogin as e:
                if self.eproc:
                    self._diagnostico("login")
                self._suspender(e)
                self.estado.update(logado=False, mensagem=str(e))
                raise ErroLogin(str(e)) from None
            except ErroConfiguracao as e:
                self.estado.update(logado=False, mensagem=str(e))
                raise ErroLogin(str(e)) from None
            except ErroSistema as e:
                ultima = e
            except Exception as e:  # noqa: BLE001  (tempo esgotado, quadro fechado, navegador caiu…)
                if not self.eproc:
                    traceback.print_exc()
                if RE_ERRO_REDE.search(str(e)):
                    ultima = self._erro_navegacao(e)
                else:
                    ultima = ErroInstabilidade("O tribunal demorou para responder durante o login.")
            else:
                self._liberar_login()
                self._sessao_confirmada()
                return info
            # A falha pode ter vindo depois de o login concluir (a página seguiu para a área logada enquanto o app
            # conferia a anterior). Se o tribunal já mostra a área logada, o login valeu: repetir mandaria a senha e
            # um código novos à toa.
            info = self._logado_apos_falha()
            if info:
                self._liberar_login()
                self._sessao_confirmada()
                self.estado.update(ultimo_login=db.agora(), mensagem="Login concluído.")
                return info
        self._diagnostico("login" if self.eproc else "falha")
        if isinstance(ultima, ErroLoginInconclusivo):
            self._suspender(ultima)                 # página que o app não reconhece: espera cada vez mais
        base = str(ultima).rstrip(".")
        tentativas = "Foi feita uma tentativa" if feitas == 1 else f"Foram feitas {feitas} tentativas"
        parada = self.suspensao()
        if parada and parada.get("ate") is None:
            mensagem = (f"{base}. {tentativas}, e o sistema parou de tentar sozinho: veja a tela do tribunal em "
                        "Configurações e use “Testar login”.")
        elif "tenta de novo sozinho" in base:
            mensagem = f"{base}."
        else:
            mensagem = f"{base}. {tentativas}; o sistema tenta de novo sozinho mais tarde."
        self.estado.update(logado=False, mensagem=mensagem)
        raise ErroLogin(mensagem) from None

    def _logado_apos_falha(self):
        """A área logada do tribunal, se é ela que está na tela depois de uma falha no login (senão, None)."""
        try:
            if self._fechado():
                return None
            self._esperar(5000)
            info = self._identificar()
            if info.get("logado") and not self._tela_de_login():
                if self.eproc:
                    db.cfg_gravar(f"{self.sistema}_ultimo_login", db.agora())
                return info
        except Exception:  # noqa: BLE001
            pass
        return None

    def _preparar_nova_tentativa(self, tentativa, erro):
        """Antes de repetir um login que falhou sem recusa: espera um pouco e recomeça de uma tela limpa. Na segunda
        repetição, num Chromium novo e sem os cookies de sessão (uma sessão meio aberta pode prender o login num laço);
        os cookies persistentes ("Mantenha-me conectado", dispositivo confiável) continuam no perfil."""
        espera = 3 if tentativa == 1 else 8
        self.estado["mensagem"] = f"{str(erro).rstrip('.')}. Nova tentativa em {espera} segundos…"
        self._progresso(self.estado["mensagem"])
        time.sleep(espera)
        if tentativa >= 2 or self._fechado():
            self._reiniciar_navegador(restaurar=False)
        self._reiniciar_login = True

    def _login_tentativa(self):
        if self.eproc:
            from .eproc_login import autenticar
            return autenticar(self)
        usuario, senha, totp = self._credenciais()
        self.estado["mensagem"] = "Fazendo login…"
        self._reiniciar_login = False
        self._quadro_codigo = None
        self._ir(self._url_login())
        self._conferir_disponibilidade()
        codigos_enviados = 0
        senhas_enviadas = 0
        escolhas = 0
        perfis = 0
        apos_senha = False
        for _ in range(12):
            self._esperar()
            if self._visiveis(SEL_CAPTCHA):
                self._diagnostico("captcha")
                raise ErroRecusaLogin("O sistema pediu CAPTCHA. Conclua o login em Configurações › Ver a tela do "
                                      "tribunal; depois disso o login volta a ser automático.", tipo="captcha")
            texto = self._texto_pagina()
            # só nas telas de login/SSO: a Mesa pode ter textos como "conta bancária bloqueada" nas intimações
            if (apos_senha or codigos_enviados) and (self._no_sso() or self._tela_de_login()):
                if RE_CONTA_BLOQUEADA.search(texto):
                    self._diagnostico("bloqueio")
                    raise ErroRecusaLogin("O sistema informou que a conta está bloqueada ou desativada. Desbloqueie "
                                          "pelo próprio sistema antes de tentar de novo.", tipo="bloqueio")
                if RE_RECUSA.search(texto):
                    if RE_RECUSA_CODIGO.search(texto) and not self.pagina_respondeu(self._quadro_codigo):
                        time.sleep(1)               # o aviso ainda é o da tela anterior: espera a resposta ao código
                        continue
                    if (RE_RECUSA_CODIGO.search(texto) and codigos_enviados == 1
                            and self._preencher_codigo(totp, True)):
                        # Código recusado uma vez: vai o seguinte (outro intervalo de 30 s e, se o relógio do
                        # servidor estiver fora de hora, pelo relógio do tribunal). Só a segunda recusa é definitiva.
                        codigos_enviados += 1
                        self.estado["mensagem"] = "O tribunal recusou o código; enviando o próximo código do autenticador…"
                        continue
                    self._diagnostico("credenciais")
                    raise self._recusa(texto, codigos_enviados)
            if senhas_enviadas >= 2 and self._campos_senha():
                # A tela de senha voltou depois de dois envios: é recusa, mesmo sem mensagem reconhecida. Reenviar a
                # mesma senha várias vezes poderia bloquear a conta do advogado.
                self._diagnostico("credenciais")
                raise ErroRecusaLogin("O sistema recusou o login: a tela de senha voltou depois do envio. Confira o "
                                      "usuário e a senha em Configurações.", tipo="credenciais")
            if self._preencher_usuario_senha(usuario, senha):
                senhas_enviadas += 1
                apos_senha = True
                continue
            if escolhas < 2 and not apos_senha and self._escolher_acesso_externo():
                escolhas += 1
                continue
            if codigos_enviados < 2 and self._preencher_codigo(totp, apos_senha):
                apos_senha = False
                codigos_enviados += 1
                if codigos_enviados == 2:
                    time.sleep(1)
                continue
            if perfis < 2 and self._escolher_perfil():
                perfis += 1
                continue
            info = self._identificar()
            if info.get("logado"):
                self.estado.update(logado=True, ultimo_login=db.agora(), mensagem="Login concluído.")
                db.cfg_gravar(f"{self.sistema}_url_inicio", self.page.url)
                return info
            texto = self._texto_pagina()
            if RE_LIBERACAO.search(texto):
                self._diagnostico("liberacao")
                raise ErroRecusaLogin("O sistema pediu a liberação deste dispositivo. Conclua em Configurações › Ver a "
                                      "tela do tribunal; depois disso o login fica automático.", tipo="liberacao")
            if RE_RECUSA.search(texto) and self.pagina_respondeu(self._quadro_codigo):
                self._diagnostico("credenciais")
                raise self._recusa(texto, codigos_enviados)
            if not (apos_senha or codigos_enviados):
                self._conferir_disponibilidade()     # tribunal fora do ar no meio do caminho (antes da senha)
            time.sleep(1.5)
        self._diagnostico("login")
        raise ErroLoginInconclusivo("O login não chegou à Mesa do Advogado: o tribunal mostrou uma página diferente da "
                                    "esperada. Veja a tela do tribunal em Configurações.")

    def _recusa(self, texto, codigos=1):
        """A recusa do tribunal, separando o código do autenticador do usuário e senha."""
        nome = NOME_SISTEMA[self.sistema]
        if RE_RECUSA_CODIGO.search(texto):
            desvio = self.estado.get("desvio_relogio") or 0
            vezes = " duas vezes, com códigos diferentes" if codigos >= 2 else ""
            relogio = (f" O relógio do servidor está {abs(desvio)} segundos {'atrasado' if desvio > 0 else 'adiantado'} "
                       "em relação ao do tribunal, e o código já foi ajustado por isso.") if desvio else ""
            return ErroRecusaLogin(f"O {nome} recusou o código do autenticador{vezes}. Confira a chave TOTP em "
                                   "Configurações › Tribunais: o código de 6 dígitos mostrado em “Ver a tela do tribunal” "
                                   f"deve ser igual ao do seu aplicativo autenticador.{relogio}", tipo="codigo")
        return ErroRecusaLogin(f"O {nome} recusou o login (usuário ou senha). Confira em Configurações › Tribunais.",
                               tipo="credenciais")

    def _no_sso(self):
        for fr in self.page.frames:
            try:
                u = urlparse(fr.url)
                if (u.hostname or "").startswith("sso.") or "/auth/realms/" in u.path:
                    return True
            except Exception:
                continue
        return False

    def _tela_de_login(self):
        if self._campos_senha():
            return True
        return bool(self._visiveis(SEL_CODIGO) and RE_TELA_2FA.search(self._texto_pagina()))

    @staticmethod
    def _perfil_advogado(info):
        atr = (info.get("atribuicao") or "").strip()
        return bool(re.match(r"^advogad[oa]s?\b", atr, re.I)) if atr else bool(info.get("mesa_advogado"))

    def _clicar_troca_perfil(self):
        for fr in self.page.frames:
            try:
                if fr.evaluate(JS_TROCA_PERFIL):
                    fr.locator('[data-fl-troca="1"]').first.click(timeout=10000)
                    self._esperar()
                    return True
            except Exception:
                continue
        return False

    def _garantir_advogado(self, info):
        """Projudi: trabalha sempre no perfil Advogado (a Mesa dele mostra também as intimações da sociedade)."""
        if not info.get("atribuicao") or self._perfil_advogado(info):
            return info
        self.estado["mensagem"] = f"Trocando o perfil ({info.get('atribuicao')}) para Advogado…"
        if self._clicar_troca_perfil() and self._escolher_perfil():
            if self._identificar().get("pagina") != "mesa":
                self._ir_para_mesa()
            info = self._identificar()
        if not (info.get("logado") and self._perfil_advogado(info)):
            # sem atalho: login novo, que passa pela escolha do perfil
            self.ctx.clear_cookies()
            info = self._login(forcar=True)
            if info.get("pagina") != "mesa":
                self._ir_para_mesa()
                info = self._identificar()
        if not self._perfil_advogado(info):
            self._diagnostico("perfil")
            raise ErroSistema(f"O Projudi continua no perfil {info.get('atribuicao')}. Troque para Advogado pela tela do "
                              "navegador (Configurações) e tente de novo.")
        return info

    def _abrir_aba_intimacoes(self, info):
        """Deixa a Mesa do Advogado na aba Intimações."""
        if info.get("pagina") != "mesa" or info.get("aba_intimacoes"):
            return info
        erro = None
        for tentativa in range(2):
            if tentativa:
                # A aba não respondeu ao clique (visto no TJPR: a Mesa fica na aba Processos). Recarrega a Mesa pelo
                # menu Início e clica de novo.
                if not self._clicar_inicio():
                    break
            try:
                r = self._comando({"cmd": "abrir_intimacoes"})
            except Exception as e:  # noqa: BLE001
                # a aba pode recarregar a página inteira no meio do script: espera e confere
                erro = e
                self._esperar()
                r = self._identificar()
                if not r.get("aba_intimacoes"):
                    continue
            r.pop("ok", None)
            return {**info, **r}
        self._diagnostico("aba")
        motivo = str(erro) if isinstance(erro, ErroSistema) else (erro.__class__.__name__ if erro else "")
        self.estado["mensagem"] = f"Logado, mas a aba Intimações da Mesa não abriu: {motivo}"
        return info

    def _clicar_inicio(self):
        """Volta à Mesa clicando no menu Início da própria página.

        Abrir ``mesaAdvogado.do`` pela URL derruba a sessão: o Projudi devolve a
        tela de login, porque a página espera ser alcançada de dentro do
        frameset, pelo link do menu, e não por uma navegação de primeiro nível.
        Por isso aqui o link é clicado, e não lido para um ``goto``.
        """
        marcar = """() => {
            const norm = (s) => (s || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '')
                                 .replace(/\\s+/g, ' ').trim().toLowerCase();
            const vis = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
            for (const a of document.querySelectorAll('[data-fl-inicio]')) a.removeAttribute('data-fl-inicio');
            const alvos = [...document.querySelectorAll('a[href], a[onclick], [onclick]')].filter(vis);
            // O menu Início vem primeiro: é o caminho que o Projudi espera. O link
            // por href pode ser uma paginação da própria Mesa, que não serve de volta.
            const paraMesa = (e) => /mesaAdvogado/i.test((e.getAttribute('href') || '')
                                                       + (e.getAttribute('onclick') || ''));
            const alvo = alvos.find((e) => norm(e.textContent) === 'inicio') || alvos.find(paraMesa);
            if (!alvo) return false;
            alvo.setAttribute('data-fl-inicio', '1');
            return true;
        }"""
        for fr in self.page.frames:
            try:
                if not fr.evaluate(marcar):
                    continue
                fr.locator('[data-fl-inicio="1"]').first.click(timeout=10000)
            except Exception:
                continue
            self._esperar()
            if self._identificar().get("pagina") == "mesa":
                return True
        return False

    def _ir_para_mesa(self):
        if self._escolher_perfil():
            if self._identificar().get("pagina") == "mesa":
                return
        if self._clicar_inicio():
            return
        # Último recurso: a URL. Costuma recomeçar o login, e quem chamou confere a página.
        self._ir(db.cfg_ler("projudi_url_inicio", "") or self._url_login())

    def _preparar(self, forcar=False):
        """Deixa o navegador logado e na tela de trabalho. Tela diferente da esperada (ou o Chromium que caiu no meio):
        recomeça uma vez num Chromium novo, com a mesma sessão, antes de desistir."""
        try:
            return self._preparar_tela(forcar)
        except (ErroLogin, ErroConfiguracao, ErroInstabilidade):
            raise
        except Exception as e:  # noqa: BLE001
            if not isinstance(e, ErroSistema) and not self._fechado() and not RE_ERRO_REDE.search(str(e)):
                traceback.print_exc()
            self._progresso(f"{NOME_SISTEMA[self.sistema]}: a tela do tribunal veio diferente da esperada; recomeçando…")
            self._reiniciar_navegador(restaurar=True)
        try:
            return self._preparar_tela(forcar)
        except ErroSistema:
            raise
        except Exception as e:  # noqa: BLE001
            raise self._erro_navegacao(e) from None

    def _preparar_tela(self, forcar=False):
        self._abrir()
        if self.eproc:
            from .eproc_login import renovar_se_necessario
            renovar_se_necessario(self)
            info = self._identificar()
            if info.get("logado"):
                self._sessao_confirmada()
                self.estado["mensagem"] = "Sessão do eproc confirmada."
                return info
            return self._login(forcar)
        if urlparse(self.page.url).hostname != HOSTS[self.sistema]:
            self._ir(db.cfg_ler(f"{self.sistema}_url_inicio", "") or self._url_login())
        info = self._identificar()
        if not info.get("logado") or self._tela_de_login():
            info = self._login(forcar)
        self._sessao_confirmada()
        if self.sistema == "projudi":          # sempre no perfil Advogado, antes de procurar a Mesa
            info = self._garantir_advogado(info)
        if self.sistema == "projudi" and info.get("pagina") != "mesa":
            self._ir_para_mesa()
            info = self._identificar()
            if not info.get("logado"):
                info = self._login(forcar)
                if info.get("pagina") != "mesa":
                    self._ir_para_mesa()
                    info = self._identificar()
            if info.get("pagina") != "mesa":
                self._diagnostico("mesa")
                raise ErroSistema("Logado no Projudi, mas a Mesa do Advogado não abriu. Veja a tela do navegador em "
                                  "Configurações.")
        if self.sistema == "projudi":          # perfil Advogado → Mesa → aba Intimações
            info = self._garantir_advogado(info)
            info = self._abrir_aba_intimacoes(info)
        return info

    def _preparar_protocolo(self):
        # A navegação direta para a Mesa pode carregar apenas o formulário, sem o cabeçalho do perfil.
        for tentativa in range(2):
            if tentativa and not self._clicar_inicio():
                # Sem o menu Início na tela (sessão já perdida), só resta a URL.
                self._ir(db.cfg_ler("projudi_url_inicio", "") or self._url_login())
            info = self._preparar()
            if (info.get("logado") and info.get("pagina") == "mesa" and info.get("aba_intimacoes")
                    and self._perfil_advogado(info)):
                return
        raise ErroSistema("O Projudi não abriu a aba Intimações da Mesa do Advogado. Confira o acesso em Configurações.")

    # --------------------------------------------------------------- comandos
    def _testar(self):
        info = self._preparar(forcar=True)
        return {"ok": True, "info": info, "diagnostico": self._diagnostico("teste")}

    def _listar(self, opcoes=None):
        self._preparar()
        comando = {"cmd": "listar", "opcoes": opcoes or {}}
        try:
            r = self._comando(comando)
        except ErroConsultaEproc:
            from .eproc_login import abrir
            abrir(self, self._url_login())
            self._preparar()
            r = self._comando(comando)
        if self.eproc and r.get("pendentesHtml"):
            try:      # última lista de pendentes lida: mostra como o eproc oferece o "Abrir Prazo"
                (DIAGNOSTICO / f"{self.sistema}_lista_pendentes.html").write_text(str(r["pendentesHtml"]), encoding="utf-8")
            except OSError:
                pass
        return {"processos": r.get("processos") or [], "incompleta": bool(r.get("incompleta")),
                "nao_lidas": [s for s in r.get("naoLidas") or [] if s in ("ciencia", "cumprimento")],
                "avisos": (r.get("avisos") or []) + self._descrever_bloqueios(r.get("avisos_guarda", [])),
                "pendentes_url": str(r.get("pendentesUrl") or "")}

    def _relacionado(self, processo, pedido=None):
        if self.sistema != "projudi":
            raise ErroSistema("A consulta de autos relacionados está disponível somente no Projudi.")
        self._preparar()
        self.guarda_relacionados = True
        self.quadros_indice_relacionado = {}
        try:
            r = self._comando({"cmd": "relacionado", "processo": processo, "pedido": pedido})
            dados = r.get("relacionado") or {}
            bloqueadas = r.get("avisos_guarda", [])
            if any(PROIBIDO_PROJUDI.search(s) for s in bloqueadas):
                return {"aviso": "O tribunal apresentou uma rota de intimação ou ato. O Viajud não a abriu."}
            return dados
        finally:
            self.guarda_relacionados = False
            self.quadros_indice_relacionado.clear()

    def _coletar(self, processo, opcoes=None):
        self._preparar()
        r = self._comando({"cmd": "coletar", "processo": processo, "opcoes": opcoes or {}})
        pacote = r.get("pacote") or {}
        if r.get("avisos_guarda"):
            pacote.setdefault("avisos", []).extend(self._descrever_bloqueios(r["avisos_guarda"]))
        return pacote

    def _buscar(self, numero, opcoes=None):
        """Processo fora da lista de intimações (eproc): abre pela pesquisa rápida do cabeçalho e lê os andamentos,
        com a mesma guarda da coleta. Usado pelas consultas do chat (consulta_tribunal.py)."""
        if not self.eproc:
            raise ErroSistema("A pesquisa pelo número está disponível somente no eproc.")
        self._preparar()
        r = self._comando({"cmd": "buscar", "numero": numero, "opcoes": opcoes or {}})
        pacote = r.get("pacote") or {}
        if r.get("avisos_guarda"):
            pacote.setdefault("avisos", []).extend(self._descrever_bloqueios(r["avisos_guarda"]))
        return pacote

    def _exportar(self, processo, opcoes=None):
        """Exportação completa pelo próprio sistema (Projudi: Exportar Processo › Tudo; eproc: Download Completo).

        O coletor abre o processo, lê o índice, aciona a exportação e espera o arquivo; o download é feito aqui,
        com a sessão do navegador, direto para `destino` (os arquivos podem ter dezenas de MB)."""
        opcoes = dict(opcoes or {})
        destino = Path(opcoes.pop("destino"))
        self._preparar()
        r = self._comando({"cmd": "exportar", "processo": processo, "opcoes": opcoes})
        lista = r.get("arquivos") or []
        if not lista:
            raise ErroExportacaoTribunal("A exportação do tribunal não indicou nenhum arquivo.")
        arquivos = []
        for i, a in enumerate(lista, 1):
            url = a.get("url") or ""
            if not exportacao.url_permitida(self.sistema, url):
                raise ErroExportacaoTribunal("O tribunal indicou um endereço de download fora da lista permitida.")
            self._progresso(f"{NOME_SISTEMA[self.sistema]}: baixando o processo completo"
                            + (f" (parte {i} de {len(lista)})…" if len(lista) > 1 else "…"))
            caminho = destino / f"exportacao_{i:02d}.pdf"
            self._baixar_exportacao(url, caminho)
            arquivos.append(str(caminho))
        for a in lista:          # Projudi: descarta a tarefa (o serviço costuma apagá-la sozinho depois do download)
            remover = a.get("remover") or ""
            if remover and exportacao.url_permitida(self.sistema, remover, remover=True):
                self._descartar_exportacao(remover)
        pacote = r.get("pacote") or {}
        if r.get("avisos_guarda"):
            pacote.setdefault("avisos", []).extend(self._descrever_bloqueios(r["avisos_guarda"]))
        if any(a.get("parcial") for a in lista):
            pacote.setdefault("avisos", []).append("O Projudi concluiu a exportação apenas parcialmente.")
        return {"pacote": pacote, "arquivos": arquivos}

    def _baixar_exportacao(self, url, caminho):
        # Tempo esgotado ou conexão interrompida são falhas da exportação (não de endereço vencido): o pipeline não
        # deve reler a lista nem pedir outra exportação ao tribunal.
        try:
            resposta = self.ctx.request.get(url, timeout=EXPORTACAO_TIMEOUT_MS)
        except Exception as e:  # noqa: BLE001
            raise ErroExportacaoTribunal("O download do processo completo não terminou (tempo esgotado ou conexão "
                                         "interrompida).") from e
        try:
            if not resposta.ok:
                raise ErroExportacaoTribunal(f"O download do processo completo falhou (erro {resposta.status} no tribunal).")
            corpo = resposta.body()
        except ErroExportacaoTribunal:
            raise
        except Exception as e:  # noqa: BLE001
            raise ErroExportacaoTribunal("O download do processo completo foi interrompido.") from e
        finally:
            try:
                resposta.dispose()        # sem isso, o corpo (dezenas de MB) fica na memória até o navegador fechar
            except Exception:  # noqa: BLE001
                pass
        if not corpo.startswith(b"%PDF"):
            raise ErroExportacaoTribunal("O arquivo baixado da exportação não é um PDF.")
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_bytes(corpo)

    def _descartar_exportacao(self, url):
        try:
            self.ctx.request.get(url, timeout=30000).dispose()
        except Exception:  # noqa: BLE001 - a tarefa expira sozinha
            pass

    def _sair(self):
        self._fechar()
        return {"ok": True}

    def _catalogo_movimentos(self, processo):
        from . import protocolo
        return protocolo._catalogar(self, processo)

    def _protocolar(self, protocolo_id):
        if self.eproc:
            from . import eproc
            return eproc.executar(self, protocolo_id)
        from . import protocolo
        protocolo.executar(self, protocolo_id)

    def _renunciar(self, pid, ids):
        from . import renuncia
        renuncia.executar(self, pid, ids)

    def _opcoes_peticao(self, numero, assinatura, evento, prazos):
        from . import eproc
        return eproc.consultar_opcoes(self, numero, assinatura, evento, prazos)

    # ------------------------------------------------- tela (controle manual)
    def _tela(self):
        self._abrir()
        if not self.page.url.startswith("http"):
            self._ir_login()
        url = self.page.url
        if self.eproc:
            url = urlparse(url)._replace(query="", fragment="", params="").geturl()
        return {"imagem": self.page.screenshot(type="jpeg", quality=70), "url": url}

    def _clicar(self, x, y):
        self._abrir()
        self.page.mouse.click(float(x), float(y))
        self._esperar(6000)
        self._conferir_manual()
        return {"ok": True}

    def _digitar(self, texto):
        self._abrir()
        self.page.keyboard.type(str(texto)[:300], delay=30)
        return {"ok": True}

    def _tecla(self, tecla):
        if tecla not in ("Enter", "Tab", "Backspace", "Escape", "ArrowDown", "ArrowUp", "PageDown", "PageUp"):
            raise ErroSistema("Tecla não permitida.")
        self._abrir()
        self.page.keyboard.press(tecla)
        self._esperar(6000)
        self._conferir_manual()
        return {"ok": True}

    def _rolar(self, dy):
        self._abrir()
        self.page.mouse.wheel(0, max(-2000, min(2000, int(dy))))
        time.sleep(0.4)
        return {"ok": True}

    def _conferir_manual(self):
        """Depois de uma ação na tela do tribunal: se a pessoa concluiu ali o login (CAPTCHA, liberação do dispositivo),
        a sessão passa a valer e o login automático volta a funcionar."""
        try:
            if self._identificar().get("logado") and not self._tela_de_login():
                antes = self.falha_login
                self._sessao_confirmada()
                if antes:
                    self.estado["mensagem"] = "Login concluído pela tela do tribunal; o acesso automático voltou a valer."
        except Exception:  # noqa: BLE001
            pass

    def _ir_login(self):
        self._abrir()
        if self.eproc:
            from .eproc_login import abrir
            abrir(self, self._url_login())
            return {"ok": True}
        try:
            self.page.goto(self._url_login(), wait_until="domcontentloaded")
        except Exception as e:  # noqa: BLE001
            raise self._erro_navegacao(e) from None
        self._esperar(8000)
        return {"ok": True}

    def _codigo_atual(self):
        _, _, totp = self._credenciais()
        if not totp:
            raise ErroSistema("Chave TOTP não cadastrada.")
        instante = time.time()
        return {"codigo": codigo_totp(totp, instante), "restante": restante_totp(totp, instante)}


_NAV = {}
_TRAVA = threading.Lock()


def navegador(sistema):
    if sistema not in SISTEMAS:
        raise ErroSistema("Sistema desconhecido.")
    with _TRAVA:
        if sistema not in _NAV:
            _NAV[sistema] = Navegador(sistema)
        return _NAV[sistema]


def credenciais_alteradas(sistema):
    """Cadastro novo: o login automático volta a valer (a recusa anterior era do cadastro antigo), e a sessão guardada
    deixa de ser devolvida ao reabrir o navegador (podia ser de outra conta)."""
    nav = _NAV.get(sistema)
    if nav:
        nav.falha_login = None
    db.executar("DELETE FROM config WHERE chave=?", (f"{sistema}_login_suspenso",))
    (PERFIS / f"{sistema}.sessao").unlink(missing_ok=True)


def configurado(sistema):
    return cripto.segredo_definido(f"{sistema}_usuario") and cripto.segredo_definido(f"{sistema}_senha")


def ocupado(sistema):
    """O navegador do sistema está num trabalho (autos, protocolo, renúncia), com comandos na fila ou na mão de alguém
    pela tela do tribunal?"""
    nav = _NAV.get(sistema)
    if not nav:
        return False
    if nav.em_uso_manual() or not nav.fila.empty():
        return True
    return bool(nav.estado.get("ocupado")) and nav.estado.get("tarefa") not in ("", "manter_sessao")


def suspensao(sistema):
    """A recusa que ainda impede o login automático no sistema (tipo, mensagem, até quando), ou None."""
    nav = _NAV.get(sistema)
    if nav:
        return nav.suspensao()
    try:
        dados = json.loads(db.cfg_ler(f"{sistema}_login_suspenso", "") or "null")
    except ValueError:
        return None
    if not isinstance(dados, dict) or not dados.get("mensagem"):
        return None
    if dados.get("ate") is not None and time.time() >= dados["ate"]:
        return None
    return dados


def _instante(epoch):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(epoch)) if epoch else None


def estado(sistema):
    nav = _NAV.get(sistema)
    base = {"configurado": configurado(sistema), "totp": cripto.segredo_definido(f"{sistema}_totp"),
            "url_login": db.cfg_ler(f"{sistema}_url_login", "") or ""}
    if nav:
        base.update(nav.estado)
    else:
        base.update({"aberto": False, "logado": None, "mensagem": "", "ocupado": False})
    s = suspensao(sistema)
    # O login parado por recusa: a tela mostra o motivo e se o sistema volta a tentar sozinho (e quando).
    base["suspenso"] = ({"tipo": s.get("tipo"), "mensagem": s.get("mensagem"), "retomar_em": _instante(s.get("ate")),
                         "manual": s.get("ate") is None} if s else None)
    if eh_eproc(sistema):
        # Chaves por tribunal; as do TJPR continuam "eproc_renovar_sessao" e "eproc_ultimo_login".
        if db.cfg_ler(f"{sistema}_renovar_sessao"):
            base.update(logado=None, ultimo_login=None)
        elif not base.get("ultimo_login"):
            base["ultimo_login"] = db.cfg_ler(f"{sistema}_ultimo_login")
    return base
