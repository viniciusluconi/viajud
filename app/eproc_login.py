"""Autenticação no eproc e no SSO do tribunal (TJPR, TJSC, TJRS, JFPR, JFSC, JFRS).

O tribunal vem de ``nav.sistema``: os endereços aceitos, as chaves de configuração e o nome
nas mensagens. As do TJPR continuam com o prefixo "eproc_" (o id do eproc do TJPR).
"""
import re
import time
from functools import cache

from playwright.sync_api import Error as ErroNavegacao

from . import db
from .config import TRIBUNAL
from .sistemas import (ErroConfiguracao, ErroInstabilidade, ErroLoginInconclusivo, ErroRecusaLogin, ErroSistema,
                       RE_CONTA_BLOQUEADA, RE_LIBERACAO, RE_TELA_2FA, SEL_CAPTCHA, SEL_SENHA_EPROC, host_eproc)

USUARIO = ('input[autocomplete=username], input[name=username i], input#username, input[name*=usuario i], '
           'input[id*=usuario i], input[name*=cpf i], input[name=login i], input[type=email]')
SENHA = (SEL_SENHA_EPROC + ', input[type=password]:not([autocomplete=new-password])')
CONTROLE_SENHA = 'input[name=password i], input#password, input[type=password], input[autocomplete=current-password]'
CODIGO = ('input[name=otp i], input#otp, input[name=totp i], input#totp, input[name=token i], '
          'input[autocomplete=one-time-code]:not([name=password i]), input[name*=codigo i], input[id*=codigo i], '
          'input[id*=otp i]:not([name=password i])')
BOTAO = 'button[type=submit], input[type=submit], button:not([type])'
RECUSA_SENHA = re.compile(r'(usu[aá]rio|login|credenciais|senha|identifica[çc][ãa]o)[^\n.]{0,45}'
                          r'(incorret|inv[aá]lid|n[ãa]o confer)|invalid (username|password|credentials)', re.I)
RECUSA_CODIGO = re.compile(r'(c[oó]digo|token|autenticador|otp)[^\n.]{0,45}(inv[aá]lid|incorret|expirad)|'
                           r'invalid (authenticator|verification|one.time) code', re.I)
SESSAO_EXPIRADA = re.compile(r'sess[ãa]o (expirad|encerrad)|p[aá]gina expirad|link (inv[aá]lido|expirado)|'
                             r'session (has )?expired', re.I)
ACESSO_NEGADO = re.compile(r'403 (forbidden|error)|the request could not be satisfied|access denied|acesso (negado|bloqueado)', re.I)


def _tribunal(nav):
    return TRIBUNAL[nav.sistema]


def _host(nav, url):
    return host_eproc(url, nav.sistema)


def renovar_se_necessario(nav):
    s = nav.sistema
    revisao = db.cfg_ler(f"{s}_renovar_sessao")
    if revisao:
        # O perfil do Chromium é exclusivo desta integração. Uma troca de credenciais deve passar pelo SSO.
        nav.ctx.clear_cookies()
        nav.page.goto("about:blank", wait_until="commit")
        with db.conexao() as con:
            con.execute("DELETE FROM config WHERE chave IN (?, ?)", (f"{s}_url_inicio", f"{s}_ultimo_login"))
            con.execute("DELETE FROM config WHERE chave=? AND valor=?", (f"{s}_renovar_sessao", revisao))
        nav.estado.update(logado=None, ultimo_login=None)
        nav._liberar_login()                 # a recusa anterior era do cadastro antigo
        nav._apagar_sessao_guardada()


def abrir(nav, url):
    if not _host(nav, url):
        raise ErroSistema(f"O endereço de acesso precisa pertencer ao eproc ou ao login oficial do {_tribunal(nav)}.")
    try:
        nav.page.goto(url, wait_until="commit", timeout=30000)
    except ErroNavegacao as exc:
        # O SSO pode iniciar a navegação seguinte antes de o Chromium confirmar a primeira.
        if "interrupted by another navigation" not in str(exc) and "net::ERR_ABORTED" not in str(exc):
            raise ErroInstabilidade(f"O navegador não conseguiu abrir o eproc do {_tribunal(nav)} (sem conexão ou tempo "
                                    "esgotado). O sistema tenta de novo sozinho em alguns minutos.") from None


def _visivel(raiz, seletor):
    return raiz.locator(f":is({seletor}):visible").first


def _formulario(campo):
    return campo.locator("xpath=ancestor::form[1]")


def _conferir_destino(nav, campo, botao):
    urls = campo.evaluate("(c) => [location.href, c.form?.action]", timeout=5000)
    if botao.count():
        destino = botao.evaluate("b => b.hasAttribute('formaction') ? b.formAction : null", timeout=5000)
        if destino:
            urls.append(destino)
    if not _host(nav, nav.page.url) or not all(url and _host(nav, url) for url in urls):
        raise ErroSistema(f"O formulário de login não aponta para um endereço oficial do eproc ou do login do {_tribunal(nav)}.")


def _botao(form):
    botao = _visivel(form, "#kc-login")
    return botao if botao.count() else _visivel(form, BOTAO)


class _VigiaEnvio:
    """Percebe quando a própria página envia o formulário (um POST de navegação). Os campos de código em caixas
    dos SSOs Keycloak enviam sozinhos no último dígito; clicar em "Entrar" depois mandaria o mesmo código de novo,
    e o SSO, que aceita cada código uma vez só, responderia "Código autenticador inválido"."""

    def __init__(self, nav):
        self.pagina, self.enviado = nav.page, []

    def _pedido(self, req):
        if req.method == "POST" and req.is_navigation_request():
            self.enviado.append(req.url)

    def __enter__(self):
        self.pagina.on("request", self._pedido)
        return self

    def __exit__(self, *_):
        self.pagina.remove_listener("request", self._pedido)

    def esperar(self, segundos=1.5):
        fim = time.monotonic() + segundos
        while not self.enviado and time.monotonic() < fim:
            self.pagina.wait_for_timeout(100)
        return bool(self.enviado)


def _enviar(nav, campo, preenchimentos, apenas_usuario=False):
    form = _formulario(campo)
    if not form.count():
        raise ErroSistema("O eproc exibiu um campo de acesso fora do formulário de login.")
    botao = _botao(form)
    _conferir_destino(nav, campo, botao)
    # "Mantenha-me conectado", "Não usar o 2FA neste dispositivo e navegador": a sessão e o dispositivo confiável ficam
    # no perfil do Chromium, e o tribunal deixa de pedir login e código a cada vez.
    nav._marcar_lembrar()
    with _VigiaEnvio(nav) as vigia:
        for controle, valor in preenchimentos:
            if vigia.enviado:
                return                       # a página já enviou o formulário sozinha
            if controle.is_editable():
                controle.fill("", timeout=4000)
                # A máscara de senha do SSO (a do TJPR) atualiza um campo oculto a cada tecla.
                controle.press_sequentially(valor, delay=25, timeout=10000)
                if vigia.enviado:
                    return
                mascara_ok = controle.evaluate("""(c, esperado) => {
                    if (c.id !== 'password' || c.type !== 'text' || c.form?.id !== 'kc-form-login') return true;
                    const destino = c.form.querySelector('input[name=password][type=password]');
                    return !destino || destino.value === esperado;
                }""", valor)
                if not mascara_ok:
                    raise ErroSistema(f"O campo protegido de senha do {_tribunal(nav)} não recebeu a digitação. Tente de novo; "
                                      "se repetir, veja a tela do tribunal em Configurações.")
        if apenas_usuario and form.locator(CONTROLE_SENHA).count():
            return  # A máscara surgiu durante a digitação. Complete o formulário antes do primeiro envio.
        if vigia.esperar(0.4):
            return
    _conferir_destino(nav, campo, botao)
    if botao.count():
        botao.click(timeout=5000)
    else:
        campo.press("Enter", timeout=5000)


def _enviar_codigo(nav, frame, campo, totp):
    """O código do autenticador. Em caixas de um dígito, cada dígito vai na sua caixa (sem depender de a página
    passar o foco adiante) e, se a página enviar sozinha no último dígito, o app não clica em "Entrar"."""
    valor = _codigo(nav, totp)
    nav._marcar_pagina(frame)                 # o aviso de código inválido só vale na página que vier depois desta
    nav._quadro_codigo = frame
    caixas = nav._caixas_codigo(frame, campo, len(valor))
    if not caixas:
        return _enviar(nav, campo, [(campo, valor)])
    form = _formulario(campo)
    if not form.count():
        raise ErroSistema("O eproc exibiu um campo de acesso fora do formulário de login.")
    botao = _botao(form)
    _conferir_destino(nav, campo, botao)
    nav._marcar_lembrar()       # antes dos dígitos: as caixas enviam o formulário sozinhas no último
    with _VigiaEnvio(nav) as vigia:
        nav._digitar_em_caixas(caixas, valor, vigia.enviado)
        if not vigia.enviado:
            nav._completar_codigo_oculto(campo, valor)
        if vigia.esperar():
            return
    _conferir_destino(nav, campo, botao)
    if botao.count():
        botao.click(timeout=5000)
    else:
        campo.press("Enter", timeout=5000)


def _codigo(nav, totp):
    if not totp:
        raise ErroRecusaLogin("O eproc pediu o código do autenticador. Cadastre a chave TOTP em Configurações › Tribunais.",
                              tipo="configuracao")
    nav.codigos_no_login = getattr(nav, "codigos_no_login", 0) + 1
    # Nem prestes a expirar, nem repetido: o SSO aceita cada código uma vez só (Navegador.codigo_novo).
    return nav.codigo_novo(totp)


def _verificar_aviso(nav, texto, enviados):
    t = _tribunal(nav)
    if ACESSO_NEGADO.search(texto):
        raise ErroRecusaLogin(f"O portal do {t} negou o acesso do navegador ao eproc. O sistema tenta de novo em 15 minutos; "
                              "se repetir, confira a disponibilidade do portal.", tipo="acesso_negado")
    if RE_CONTA_BLOQUEADA.search(texto):
        raise ErroRecusaLogin(f"O {t} informou que a conta está bloqueada ou desativada.", tipo="bloqueio")
    if RECUSA_CODIGO.search(texto):
        vezes = " duas vezes, com códigos diferentes" if getattr(nav, "codigos_no_login", 0) >= 2 else ""
        desvio = nav.estado.get("desvio_relogio") or 0
        relogio = (f" O relógio do servidor está {abs(desvio)} segundos {'atrasado' if desvio > 0 else 'adiantado'} em "
                   "relação ao do tribunal, e o código já foi ajustado por isso.") if desvio else ""
        raise ErroRecusaLogin(f"O {t} recusou o código do autenticador{vezes}. Confira a chave TOTP cadastrada para esta "
                              f"conta.{relogio}", tipo="codigo")
    if RECUSA_SENHA.search(texto):
        raise ErroRecusaLogin(f"O {t} recusou o usuário ou a senha do eproc. Confira as credenciais em Configurações › Tribunais.",
                              tipo="credenciais")
    if RE_LIBERACAO.search(texto) or re.search(r'configur(e|ar) (o |seu )?autenticador|escaneie o (qr|código)|'
                                                r'c[oó]digo (enviado|encaminhado) (para|por|ao)', texto, re.I):
        raise ErroRecusaLogin(f"O {t} solicitou uma confirmação adicional. Conclua a etapa em Configurações › Ver a tela do tribunal.",
                              tipo="confirmacao")
    if enviados and SESSAO_EXPIRADA.search(texto):
        raise ErroSistema(f"A sessão de login expirou no {t} durante o acesso.")


def _etapa(nav, frame, texto, enviados, credenciais):
    if frame.evaluate("() => document.readyState") == "loading":
        return
    codigo = _visivel(frame, CODIGO)
    if not codigo.count() and RE_TELA_2FA.search(texto):
        codigo = _visivel(frame, 'input[maxlength="6"]:not([name=username]), input[maxlength="8"]:not([name=username]), '
                                 'input[maxlength="1"]:not([name=username])')      # código em caixas de um dígito
    senha = _visivel(frame, SENHA)
    # Um campo de OTP também pode estar mascarado como senha.
    # element_handle com prazo curto: depois do envio do código, o SSO mantém o formulário visível até redirecionar.
    # Se o redirecionamento acontece entre o count() e esta leitura, o campo some e a espera padrão (30 s) acabava
    # em "O formulário de acesso não respondeu", com o login já concluído. O laço de autenticar() tenta de novo.
    if codigo.count() and senha.count() and codigo.evaluate("(a, b) => a === b", senha.element_handle(timeout=3000),
                                                             timeout=3000):
        senha = None
    if senha is not None and senha.count() and "senha" not in enviados:
        usuario, segredo, totp = credenciais()
        form = _formulario(senha)
        login = _visivel(form, USUARIO)
        if not login.count():
            login = _visivel(form, 'input[type=text]:not(#password), input:not([type]), input[type=tel]')
        campos = []
        if login.count():
            campos.append((login, usuario))
        elif ("usuario" not in enviados and not form.locator('input[name=username], #username').count()
              and not frame.locator("#kc-username").count()):
            raise ErroSistema(f"O campo de usuário não foi encontrado no formulário de senha do {_tribunal(nav)}.")
        campos.append((senha, segredo))
        if codigo.count() and codigo.evaluate("(a, b) => a.form === b.form", senha.element_handle(timeout=3000),
                                              timeout=3000):
            campos.append((codigo, _codigo(nav, totp)))
            enviados.add("codigo")
            nav._marcar_pagina(frame)
            nav._quadro_codigo = frame
        enviados.add("senha")
        nav.senhas_no_login = getattr(nav, "senhas_no_login", 0) + 1
        nav.estado["mensagem"] = f"Enviando as credenciais ao {_tribunal(nav)}…"
        _enviar(nav, senha, campos)
    elif codigo.count() and "codigo" not in enviados:
        _, _, totp = credenciais()
        enviados.add("codigo")
        nav.estado["mensagem"] = "Confirmando o código do autenticador…"
        _enviar_codigo(nav, frame, codigo, totp)
    elif not enviados and not codigo.count():
        login = _visivel(frame, USUARIO)
        if (login.count() and _formulario(login).count() and not _formulario(login).locator(CONTROLE_SENHA).count()
                and frame.evaluate("() => document.readyState") == "complete"):
            usuario, _, _ = credenciais()
            enviados.add("usuario")
            _enviar(nav, login, [(login, usuario)], apenas_usuario=True)


def autenticar(nav):
    pagina = nav.page
    s, t = nav.sistema, _tribunal(nav)
    status_http = None
    credenciais = cache(nav._credenciais)

    def resposta(r):
        nonlocal status_http
        if r.request.is_navigation_request() and r.frame == pagina.main_frame:
            status_http = r.status

    pagina.on("response", resposta)
    try:
        entrada = nav._url_login()
        if not _host(nav, pagina.url) or nav.falha_login or nav._reiniciar_login:
            # Links do painel são assinados para uma sessão específica. Na reabertura (e numa nova tentativa depois de
            # uma falha), use a entrada estável.
            nav._reiniciar_login = False
            abrir(nav, entrada)
        nav.codigos_no_login = 0
        nav._quadro_codigo = None
        enviados = set()
        reiniciada = False
        fim = time.monotonic() + 55
        while time.monotonic() < fim:
            if status_http and status_http >= 400:
                if status_http in (400, 401) and _host(nav, pagina.url):
                    _verificar_aviso(nav, pagina.locator("body").inner_text(timeout=2000), enviados)
                if status_http >= 500:
                    raise ErroInstabilidade(f"O portal do {t} está fora do ar (erro {status_http}) durante o login do eproc. "
                                            "O sistema tenta de novo sozinho em alguns minutos.", repetir=False)
                # 4xx sem recusa reconhecida (como o "cookie não encontrado" do Keycloak, com um login antigo pela metade):
                # a nova tentativa recomeça de uma tela limpa.
                raise ErroSistema(f"O portal do {t} respondeu com erro {status_http} durante o login do eproc.")
            if db.cfg_ler(f"{s}_renovar_sessao"):
                raise ErroConfiguracao("As credenciais do eproc mudaram durante o acesso. Teste o login com o novo cadastro.")
            if _host(nav, pagina.url):
                info = nav._identificar()
                if info.get("logado"):
                    agora = db.agora()
                    db.cfg_gravar(f"{s}_ultimo_login", agora)
                    nav.estado.update(logado=True, ultimo_login=agora, mensagem="Login no eproc confirmado.")
                    return info
                for frame in pagina.frames:
                    if not _host(nav, frame.url):
                        continue
                    try:
                        texto = frame.evaluate("() => document.body?.innerText.slice(0, 6500) || ''")
                        if _visivel(frame, SEL_CAPTCHA).count():
                            raise ErroRecusaLogin(f"O {t} solicitou CAPTCHA. Conclua a etapa em Configurações › Ver a tela do tribunal.",
                                                  tipo="captcha")
                        if "codigo" in enviados and not nav.pagina_respondeu(nav._quadro_codigo):
                            break           # a resposta ao código ainda não chegou: o aviso na tela é o do envio anterior
                        if (RECUSA_CODIGO.search(texto) and nav.codigos_no_login == 1 and "codigo" in enviados
                                and _visivel(frame, CODIGO).count()):
                            # Código recusado uma vez: vai o seguinte (outro intervalo de 30 s e o relógio do tribunal).
                            # Só a segunda recusa é definitiva.
                            enviados.discard("codigo")
                            nav.estado["mensagem"] = "O tribunal recusou o código; enviando o próximo código do autenticador…"
                            fim = max(fim, time.monotonic() + 45)     # o próximo código pode levar até 30 s
                        else:
                            _verificar_aviso(nav, texto, enviados)
                        if not enviados and not reiniciada and SESSAO_EXPIRADA.search(texto) and pagina.url != entrada:
                            reiniciada = True
                            abrir(nav, entrada)
                            break
                        _etapa(nav, frame, texto, enviados, credenciais)
                    except ErroNavegacao as exc:
                        # Corridas com a navegação (a página saiu enquanto o app a conferia): o laço reavalia a tela
                        # na próxima volta, dentro do prazo do login.
                        if not any(m in str(exc) for m in ("Execution context was destroyed", "Frame was detached",
                                                           "interrupted by another navigation", "Cannot find context",
                                                           "Locator.element_handle: Timeout", "Locator.evaluate: Timeout",
                                                           "Locator.input_value: Timeout")):
                            raise ErroSistema(f"O formulário de acesso do {t} não respondeu. Tente de novo; se repetir, veja a tela do tribunal em Configurações.") from None
                        break
            elif pagina.url != "about:blank":
                raise ErroConfiguracao(f"O login saiu do portal e do login oficial do {t}. Confira o endereço em Configurações › Tribunais.")
            pagina.wait_for_timeout(200)
        etapa = "o retorno após a senha" if "senha" in enviados else "o formulário de acesso"
        if "codigo" in enviados:
            etapa = "a confirmação do TOTP"
        raise ErroLoginInconclusivo(f"O eproc não concluiu {etapa} no tempo de espera. Se repetir, veja a tela do tribunal em "
                                    "Configurações.")
    finally:
        pagina.remove_listener("response", resposta)
