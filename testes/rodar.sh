#!/usr/bin/env bash
# Bateria de testes na VPS, com o mesmo usuário, Python e componentes do serviço.
#
#   sudo bash /opt/viajud/app/testes/rodar.sh                 # todos
#   sudo bash /opt/viajud/app/testes/rodar.sh test_calculo    # só alguns
#
# Os testes rodam numa cópia do código e com dados temporários: nem o banco nem os arquivos do
# escritório são tocados. Cada teste roda num processo próprio (eles sobem servidores falsos).
set -Euo pipefail
APP="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="${VENV:-/opt/viajud/venv}"
USUARIO="${USUARIO:-viajud}"
DADOS_SERVICO=/var/lib/viajud
JAVA17="$(ls -d /usr/lib/jvm/java-17-openjdk-* 2>/dev/null | head -1 || true)"
LIMITE=900

[ "$(id -u)" -eq 0 ] || { echo "Rode como root (sudo)." >&2; exit 1; }
TMP="$(mktemp -d /tmp/viajud-testes.XXXXXX)"
trap 'rm -rf "$TMP"' EXIT
rsync -a --exclude '__pycache__/' "$APP/" "$TMP/app/"
install -d "$TMP/dados"
# O app procura o assinador ao lado da pasta do código (certificado.ASSINADOR).
if [ -d /opt/viajud/assinador-tjpr ]; then ln -s /opt/viajud/assinador-tjpr "$TMP/assinador-tjpr"; fi
chown -R "$USUARIO:$USUARIO" "$TMP"
[ "${MOSTRAR:-0}" = 1 ] && MOSTRAR_LINHAS=60 || MOSTRAR_LINHAS=8

ESCOLHIDOS=("$@")
PASSARAM=(); FALHARAM=()
for arq in "$TMP"/app/testes/test_*.py; do
  nome="$(basename "$arq" .py)"
  [ "$nome" = test_desktop_arquivos ] && continue          # só faz sentido na versão Windows
  if [ "${#ESCOLHIDOS[@]}" -gt 0 ] && [[ ! " ${ESCOLHIDOS[*]%.py} " == *" $nome "* ]]; then continue; fi
  saida="$TMP/$nome.log"
  if runuser -u "$USUARIO" -- env -i HOME="$TMP/dados" VIAJUD_DADOS="$TMP/dados/$nome" LANG=C.UTF-8 PYTHONUTF8=1 \
       PLAYWRIGHT_BROWSERS_PATH=/opt/viajud/navegadores JAVA_HOME="$JAVA17" \
       PATH="$DADOS_SERVICO/.local/bin:$JAVA17/bin:/usr/local/bin:/usr/bin:/bin" \
       PYTHONPATH="$TMP/app:$TMP/app/testes" \
       bash -c "cd '$TMP/app/testes' && timeout $LIMITE '$VENV/bin/python' -X utf8 '$arq'" >"$saida" 2>&1; then
    PASSARAM+=("$nome"); echo "ok    $nome"
  else
    FALHARAM+=("$nome"); echo "FALHA $nome"
    grep -v Deprecation "$saida" | tail -n "$MOSTRAR_LINHAS" | sed 's/^/      /'
  fi
done
echo
echo "${#PASSARAM[@]} passaram, ${#FALHARAM[@]} falharam."
[ "${#FALHARAM[@]}" -eq 0 ]
