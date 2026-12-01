#!/usr/bin/env bash
# Scijud — instalação na VPS (Ubuntu 24.04/22.04 LTS ou Debian 12).
#
#   sudo bash instalar.sh srv123456.hstgr.cloud      # com domínio: HTTPS automático (Let's Encrypt)
#   sudo bash instalar.sh 203.0.113.10               # só o IP: HTTPS com certificado próprio (alerta no navegador)
#   sudo bash instalar.sh                            # usa o IP público da VPS
#
# Opções:
#   --sem-clis     não instala o Claude Code CLI nem o Codex CLI
#   --sem-https    não instala o Caddy (o app fica só em http://127.0.0.1:8765, para usar com outro proxy)
#   --atualizar    usado pelo atualizar.sh: mantém o endereço salvo na instalação
#
# O script pode ser rodado de novo quantas vezes for preciso: o que já está instalado é conferido e
# mantido, e os dados (/var/lib/fl-intimacoes) nunca são apagados.
set -Eeuo pipefail

# ------------------------------------------------------------------ constantes
SERVICO=fl-intimacoes
USUARIO=fl-intimacoes
BASE=/opt/fl-intimacoes
CODIGO=$BASE/app
VENV=$BASE/venv
NAVEGADORES=$BASE/navegadores
ASSINADOR=$BASE/assinador-tjpr
DADOS=/var/lib/fl-intimacoes
CONF_DIR=/etc/fl-intimacoes
CONF=$CONF_DIR/instalacao.conf
PORTA=8765
ORIGEM="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# --------------------------------------------------------------------- saída
if [ -t 1 ]; then AZ=$'\e[36m'; VD=$'\e[32m'; AM=$'\e[33m'; VM=$'\e[31m'; NG=$'\e[1m'; NN=$'\e[0m'
else AZ=; VD=; AM=; VM=; NG=; NN=; fi
titulo() { echo; echo "${AZ}==> $*${NN}"; }
info()   { echo "    $*"; }
ok()     { echo "    ${VD}$*${NN}"; }
alerta() { echo "    ${AM}$*${NN}"; AVISOS+=("$*"); }
falhar() { echo; echo "${VM}ERRO: $*${NN}" >&2; exit 1; }
AVISOS=()
trap 'echo; echo "${VM}A instalação parou na linha $LINENO (comando: $BASH_COMMAND).${NN}" >&2' ERR

# ------------------------------------------------------------------ argumentos
DOMINIO=""; COM_CLIS=1; COM_HTTPS=1; ATUALIZAR=0
for arg in "$@"; do
  case "$arg" in
    --sem-clis)  COM_CLIS=0 ;;
    --sem-https) COM_HTTPS=0 ;;
    --atualizar) ATUALIZAR=1 ;;
    -h|--help)   sed -n '2,16p' "$0"; exit 0 ;;
    -*)          falhar "Opção desconhecida: $arg" ;;
    *)           DOMINIO="$arg" ;;
  esac
done

[ "$(id -u)" -eq 0 ] || falhar "Rode como root: sudo bash instalar.sh <domínio>"
[ -f "$ORIGEM/app/main.py" ] && [ -f "$ORIGEM/requirements.txt" ] \
  || falhar "Rode o script de dentro da pasta do Scijud (onde ficam app/, web/ e motor/)."
. /etc/os-release
case "${ID:-}" in ubuntu|debian) ;; *) falhar "Sistema não suportado (${PRETTY_NAME:-?}). Use Ubuntu 24.04 LTS." ;; esac

if [ -f "$CONF" ]; then . "$CONF"; fi             # DOMINIO_SALVO, COM_HTTPS_SALVO
if [ -z "$DOMINIO" ]; then DOMINIO="${DOMINIO_SALVO:-}"; fi
if [ "$ATUALIZAR" = 1 ] && [ -n "${COM_HTTPS_SALVO:-}" ]; then COM_HTTPS="$COM_HTTPS_SALVO"; fi
if [ -z "$DOMINIO" ] && [ "$COM_HTTPS" = 1 ]; then
  DOMINIO="$(curl -fsS4 --max-time 8 https://api.ipify.org 2>/dev/null || true)"
  [ -n "$DOMINIO" ] || DOMINIO="$(hostname -I | awk '{print $1}')"
  [ -n "$DOMINIO" ] || falhar "Informe o domínio: sudo bash instalar.sh srv123456.hstgr.cloud"
  alerta "Nenhum domínio informado: usando o IP $DOMINIO (o navegador vai alertar sobre o certificado)."
fi
DOMINIO="${DOMINIO#http://}"; DOMINIO="${DOMINIO#https://}"; DOMINIO="${DOMINIO%%/*}"
eh_ip() { [[ "$1" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ || "$1" == *:* ]]; }

VERSAO="$(sed -n 's/^VERSAO = "\(.*\)"/\1/p' "$ORIGEM/app/__init__.py")"
echo
echo "${NG}  Scijud ${VERSAO} — $([ "$ATUALIZAR" = 1 ] && echo atualização || echo instalação) na VPS${NN}"
echo "  Sistema:  ${PRETTY_NAME}"
echo "  Endereço: ${DOMINIO:-(sem proxy HTTPS)}"

export DEBIAN_FRONTEND=noninteractive
APT_OPTS=(-y -q -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)

tem_pacote() { apt-cache policy "$1" 2>/dev/null | grep -q 'Candidate: [^(]'; }

# --------------------------------------------------------- 1. pacotes do sistema
titulo "Pacotes do sistema (Python, LibreOffice, OCR, Java, Node)"
if [ "$ID" = ubuntu ] && ! grep -rqsE '^(deb .* universe|Components:.*universe)' /etc/apt/sources.list /etc/apt/sources.list.d/; then
  apt-get update -q
  apt-get install "${APT_OPTS[@]}" software-properties-common >/dev/null
  add-apt-repository -y universe >/dev/null
fi
apt-get update -q
# libatomic1: o Node que acompanha o Playwright não abre sem ela numa instalação mínima do Ubuntu.
PACOTES=(python3 python3-venv python3-pip rsync curl ca-certificates gnupg unzip tzdata sqlite3 libatomic1
         tesseract-ocr tesseract-ocr-por poppler-utils openjdk-17-jdk-headless
         fonts-liberation fonts-liberation2 fonts-dejavu-core fonts-crosextra-carlito fonts-crosextra-caladea)
if tem_pacote libreoffice-writer-nogui; then PACOTES+=(libreoffice-writer-nogui); else PACOTES+=(libreoffice-writer); fi
[ "$COM_CLIS" = 1 ] && PACOTES+=(nodejs npm)
apt-get install "${APT_OPTS[@]}" --no-install-recommends "${PACOTES[@]}"
ok "Pacotes instalados."

JAVA17="$(ls -d /usr/lib/jvm/java-17-openjdk-* 2>/dev/null | head -1 || true)"
[ -x "$JAVA17/bin/java" ] || falhar "Java 17 não encontrado em /usr/lib/jvm."

# Pouca memória e nenhum swap: o Chromium e o LibreOffice podem esgotar a RAM. 2 GB de swap evitam o OOM.
if ! grep -qi microsoft /proc/version 2>/dev/null && [ "$(swapon --noheadings | wc -l)" -eq 0 ] \
   && [ "$(awk '/MemTotal/{print int($2/1024)}' /proc/meminfo)" -lt 7000 ] && [ ! -e /swapfile ]; then
  titulo "Swap de 2 GB (a VPS tem pouca memória e nenhum swap)"
  if { fallocate -l 2G /swapfile 2>/dev/null || dd if=/dev/zero of=/swapfile bs=1M count=2048 status=none; } \
     && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile; then
    if ! grep -q '^/swapfile' /etc/fstab; then echo '/swapfile none swap sw 0 0' >> /etc/fstab; fi
    ok "Swap ativado."
  else
    rm -f /swapfile
    alerta "Não foi possível criar o swap."
  fi
fi

# ------------------------------------------------------------- 2. usuário e pastas
titulo "Usuário do serviço e pastas"
if ! id "$USUARIO" >/dev/null 2>&1; then
  useradd --system --user-group --home-dir "$DADOS" --shell /usr/sbin/nologin "$USUARIO"
  ok "Usuário $USUARIO criado."
fi
install -d -m 0755 "$BASE" "$CONF_DIR"
install -d -m 0750 -o "$USUARIO" -g "$USUARIO" "$DADOS"
for sub in trabalho saida perfis diagnostico codex; do
  install -d -m 0750 -o "$USUARIO" -g "$USUARIO" "$DADOS/$sub"
done
ok "Dados em $DADOS"

# ----------------------------------------------------------------- 3. código
titulo "Código do app em $CODIGO"
if [ "$ATUALIZAR" = 1 ] && systemctl is-active --quiet "$SERVICO"; then
  info "Parando o serviço para trocar o código…"
  systemctl stop "$SERVICO"
fi
install -d -m 0755 "$CODIGO"
if [ "$ORIGEM" != "$CODIGO" ]; then
  EXCL=(--exclude '__pycache__/' --exclude '*.pyc')
  for pasta in app web assinador testes; do
    if [ -d "$ORIGEM/$pasta" ]; then rsync -a --delete "${EXCL[@]}" "$ORIGEM/$pasta/" "$CODIGO/$pasta/"; fi
  done
  # motor/: sem --delete, para não apagar instruções ou peças de referência acrescentadas no servidor.
  rsync -a "${EXCL[@]}" --exclude 'CLAUDE.md' "$ORIGEM/motor/" "$CODIGO/motor/"
  if [ ! -f "$CODIGO/motor/CLAUDE.md" ]; then cp "$ORIGEM/motor/CLAUDE.md" "$CODIGO/motor/CLAUDE.md"; fi
  for f in requirements.txt LEIA-ME.md; do
    if [ -f "$ORIGEM/$f" ]; then install -m 0644 "$ORIGEM/$f" "$CODIGO/$f"; fi
  done
  # Os scripts ficam também na cópia instalada: "sudo bash /opt/fl-intimacoes/app/instalar.sh" repara a instalação.
  for f in instalar.sh atualizar.sh backup.sh; do
    if [ -f "$ORIGEM/$f" ]; then install -m 0755 "$ORIGEM/$f" "$CODIGO/$f"; fi
  done
else
  info "Rodando da cópia instalada: o código fica como está (reparo)."
fi
chown -R root:root "$CODIGO"
chmod -R a+rX,go-w "$CODIGO"
# O app regrava motor/CLAUDE.md (instruções + regras aprendidas) a cada subida.
chown -R "$USUARIO:$USUARIO" "$CODIGO/motor"
ok "Código copiado (versão $VERSAO)."

# ------------------------------------------------------------ 4. Python e Chromium
titulo "Ambiente Python e dependências"
if [ ! -x "$VENV/bin/python" ] || ! "$VENV/bin/python" -c 'import sys' 2>/dev/null; then
  rm -rf "$VENV"
  python3 -m venv "$VENV"
fi
"$VENV/bin/pip" install -q --disable-pip-version-check --upgrade pip wheel
"$VENV/bin/pip" install -q --disable-pip-version-check --upgrade -r "$CODIGO/requirements.txt"
ok "Dependências do Python instaladas."

titulo "Chromium (entra no Projudi e no eproc)"
install -d -m 0755 "$NAVEGADORES"
PLAYWRIGHT_BROWSERS_PATH="$NAVEGADORES" "$VENV/bin/python" -m playwright install --with-deps chromium
chmod -R a+rX "$NAVEGADORES"
ok "Chromium instalado em $NAVEGADORES"

# ----------------------------------------------------------- 5. assinador do TJPR
titulo "Assinador do TJPR (assinatura no Projudi)"
if ASSINADOR="$ASSINADOR" JAVA_HOME="$JAVA17" bash "$CODIGO/assinador/instalar.sh"; then
  ok "Assinador pronto em $ASSINADOR"
else
  alerta "O assinador do TJPR não foi instalado: o protocolo no Projudi fica indisponível. Rode de novo: sudo bash $CODIGO/assinador/instalar.sh"
fi

# -------------------------------------------------------- 6. CLIs de IA (opcionais)
CLAUDE_BIN="$DADOS/.local/bin/claude"
if [ "$COM_CLIS" = 1 ]; then
  titulo "Claude Code CLI (no perfil do serviço)"
  if [ -x "$CLAUDE_BIN" ]; then
    ok "Já instalado ($(runuser -u "$USUARIO" -- env HOME="$DADOS" "$CLAUDE_BIN" --version 2>/dev/null | head -1 || true))."
  else
    TMP_CLAUDE="$(mktemp)"
    if curl -fsSL --retry 3 https://claude.ai/install.sh -o "$TMP_CLAUDE"; then
      chmod 0644 "$TMP_CLAUDE"
      if runuser -u "$USUARIO" -- env HOME="$DADOS" PATH="/usr/local/bin:/usr/bin:/bin" bash "$TMP_CLAUDE" >/dev/null 2>&1 \
         && [ -x "$CLAUDE_BIN" ]; then
        ok "Instalado em $CLAUDE_BIN"
      else
        alerta "O instalador do Claude Code falhou. O app ainda funciona com a OpenAI API, o Codex ou a API Anthropic."
      fi
    else
      alerta "Não foi possível baixar o instalador do Claude Code (claude.ai/install.sh)."
    fi
    rm -f "$TMP_CLAUDE"
  fi

  titulo "Codex CLI"
  if command -v codex >/dev/null 2>&1; then
    ok "Já instalado ($(codex --version 2>/dev/null | head -1 || true))."
  elif command -v npm >/dev/null 2>&1 && npm install -g --silent @openai/codex >/dev/null 2>&1 && command -v codex >/dev/null; then
    ok "Instalado em $(command -v codex)"
  else
    alerta "O Codex CLI não foi instalado (npm install -g @openai/codex)."
  fi
fi

# ------------------------------------------------------------------ 7. serviço
titulo "Serviço $SERVICO (systemd)"
cat > /etc/systemd/system/$SERVICO.service <<EOF
# Scijud — gerado por instalar.sh. Alterações aqui são sobrescritas na próxima atualização.
[Unit]
Description=Scijud (servidor web)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$USUARIO
Group=$USUARIO
WorkingDirectory=$CODIGO
Environment=FL_DADOS=$DADOS
Environment=HOME=$DADOS
Environment=PLAYWRIGHT_BROWSERS_PATH=$NAVEGADORES
Environment=PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
Environment=JAVA_HOME=$JAVA17
Environment=PATH=$DADOS/.local/bin:$JAVA17/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
Environment=LANG=C.UTF-8
Environment=PYTHONUTF8=1
Environment=PYTHONIOENCODING=utf-8
Environment=PYTHONUNBUFFERED=1
# Um processo só: a fila, os navegadores dos tribunais e o bloqueio de processos vivem na memória dele.
ExecStart=$VENV/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port $PORTA --workers 1 --proxy-headers --forwarded-allow-ips 127.0.0.1 --timeout-keep-alive 600 --no-access-log
Restart=on-failure
RestartSec=5
KillMode=control-group
TimeoutStopSec=40
UMask=0027
LimitNOFILE=65536
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true
ProtectKernelTunables=true
ProtectControlGroups=true

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable "$SERVICO" >/dev/null 2>&1
systemctl restart "$SERVICO"
info "Aguardando o app responder…"
NO_AR=0
for _ in $(seq 1 90); do
  if curl -fsS --max-time 3 "http://127.0.0.1:$PORTA/api/estado-inicial" >/dev/null 2>&1; then NO_AR=1; break; fi
  systemctl is-failed --quiet "$SERVICO" && break
  sleep 1
done
if [ "$NO_AR" = 1 ]; then
  ok "O app está no ar em http://127.0.0.1:$PORTA"
else
  journalctl -u "$SERVICO" -n 40 --no-pager >&2 || true
  falhar "O serviço não respondeu. Veja: journalctl -u $SERVICO -n 100"
fi

# ------------------------------------------------------------------ 8. HTTPS
if [ "$COM_HTTPS" = 1 ]; then
  titulo "HTTPS (Caddy) para $DOMINIO"
  if ! command -v caddy >/dev/null 2>&1; then
    if curl -fsSL --retry 3 https://dl.cloudsmith.io/public/caddy/stable/gpg.key \
         | gpg --batch --yes --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg \
       && curl -fsSL --retry 3 https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt \
         -o /etc/apt/sources.list.d/caddy-stable.list; then
      apt-get update -q || true
    else
      rm -f /etc/apt/sources.list.d/caddy-stable.list
      alerta "Repositório oficial do Caddy indisponível; usando o pacote da distribuição."
    fi
    apt-get install "${APT_OPTS[@]}" caddy
  fi
  if eh_ip "$DOMINIO"; then
    TLS=$'\ttls internal'; HSTS=""
  else
    TLS=""; HSTS=$'\t\tStrict-Transport-Security "max-age=31536000"'
  fi
  CADDYFILE=/etc/caddy/Caddyfile
  if [ -f "$CADDYFILE" ] && ! grep -q 'gerado por instalar.sh do Scijud' "$CADDYFILE"; then
    cp "$CADDYFILE" "$CADDYFILE.antes-do-scijud.$(date +%Y%m%d%H%M%S)"
  fi
  cat > "$CADDYFILE" <<EOF
# Scijud — gerado por instalar.sh do Scijud. Alterações aqui são sobrescritas na próxima atualização.
$DOMINIO {
$TLS
	encode zstd gzip
	request_body {
		max_size 100MB
	}
	header {
$HSTS
		-Server
	}
	reverse_proxy 127.0.0.1:$PORTA {
		flush_interval -1
	}
	# Registro de acessos no journal: journalctl -u caddy
	log
}
EOF
  caddy fmt --overwrite "$CADDYFILE" >/dev/null 2>&1 || true
  caddy validate --config "$CADDYFILE" --adapter caddyfile >/dev/null 2>&1 \
    || { caddy validate --config "$CADDYFILE" --adapter caddyfile || true; falhar "Caddyfile inválido."; }
  systemctl enable caddy >/dev/null 2>&1
  if systemctl is-active --quiet caddy; then systemctl reload caddy; else systemctl restart caddy; fi
  HTTPS_OK=0
  for _ in $(seq 1 20); do
    sleep 1
    systemctl is-active --quiet caddy || break
    # --resolve: confere o próprio Caddy, sem depender do DNS do domínio já apontar para a VPS.
    if curl -sk --max-time 5 -o /dev/null --resolve "$DOMINIO:443:127.0.0.1" "https://$DOMINIO/api/estado-inicial" \
       2>/dev/null || curl -sk --max-time 5 -o /dev/null "https://127.0.0.1/api/estado-inicial" 2>/dev/null; then
      HTTPS_OK=1; break
    fi
  done
  if ! systemctl is-active --quiet caddy; then
    journalctl -u caddy -n 20 --no-pager >&2 || true
    falhar "O Caddy não subiu. Veja: journalctl -u caddy -n 50"
  fi
  if [ "$HTTPS_OK" = 1 ]; then
    ok "Caddy configurado: HTTPS respondendo."
  else
    alerta "O Caddy está no ar, mas o HTTPS ainda não respondeu. Com domínio, o certificado só sai quando o DNS aponta para esta VPS e as portas 80 e 443 estão abertas (firewall do painel da VPS). Acompanhe: journalctl -u caddy -f"
  fi

  if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q '^Status: active'; then
    ufw allow 80/tcp >/dev/null && ufw allow 443/tcp >/dev/null && ok "Portas 80 e 443 liberadas no ufw."
  fi
fi

cat > "$CONF" <<EOF
# Gerado por instalar.sh — lido pelo atualizar.sh
DOMINIO_SALVO="$DOMINIO"
COM_HTTPS_SALVO="$COM_HTTPS"
VERSAO_INSTALADA="$VERSAO"
EOF

# ------------------------------------------------------------------ resumo
trap - ERR
echo
echo "${VD}${NG}  Scijud ${VERSAO} $([ "$ATUALIZAR" = 1 ] && echo atualizado || echo instalado).${NN}"
if [ "$COM_HTTPS" = 1 ]; then
  echo "  Abra: ${NG}https://$DOMINIO${NN}"
  eh_ip "$DOMINIO" && echo "  (pelo IP o navegador alerta sobre o certificado: aceite para continuar)"
  [ "$ATUALIZAR" = 1 ] || echo "  No primeiro acesso, crie o usuário administrador."
else
  echo "  O app escuta em http://127.0.0.1:$PORTA (configure o seu proxy HTTPS para esse endereço)."
fi
echo "  Registro:  journalctl -u $SERVICO -f"
echo "  Dados:     $DADOS"
if [ "${#AVISOS[@]}" -gt 0 ]; then
  echo; echo "${AM}  Avisos:${NN}"
  for a in "${AVISOS[@]}"; do echo "   - $a"; done
fi
echo
