#!/usr/bin/env bash
# Assinador do TJPR para o protocolo no Projudi.
#
# Baixa o assinadorDesktop-full.jar do portal do TJPR, confere o SHA-256 da versão homologada e compila o
# adaptador sem interface (AssinarProjudi.java) contra ele. O instalar.sh chama este script; ele também
# pode ser rodado sozinho para refazer só esta etapa:
#
#   sudo bash /opt/fl-intimacoes/app/assinador/instalar.sh
set -Eeuo pipefail

JAR_URL="https://portal.tjpr.jus.br/tjpr-assinador/assinadorDesktop-full.jar"
JAR_SHA="a83b9a4f4f261b2b5307e4d701ea89000e0135964fe957d6e735f0f438bcf943"
ASSINADOR="${ASSINADOR:-/opt/fl-intimacoes/assinador-tjpr}"
FONTE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/AssinarProjudi.java"

[ "$(id -u)" -eq 0 ] || { echo "Rode como root (sudo)." >&2; exit 1; }
[ -f "$FONTE" ] || { echo "AssinarProjudi.java não encontrado ao lado deste script." >&2; exit 1; }

if [ -z "${JAVA_HOME:-}" ] || [ ! -x "$JAVA_HOME/bin/javac" ]; then
  JAVA_HOME="$(ls -d /usr/lib/jvm/java-17-openjdk-* 2>/dev/null | head -1 || true)"
fi
if [ ! -x "${JAVA_HOME:-}/bin/javac" ]; then
  echo "Falta o JDK 17: apt-get install -y openjdk-17-jdk-headless" >&2
  exit 1
fi

install -d -m 0755 "$ASSINADOR"
JAR="$ASSINADOR/assinadorDesktop-full.jar"

if [ -f "$JAR" ] && [ "$(sha256sum "$JAR" | cut -d' ' -f1)" = "$JAR_SHA" ]; then
  echo "    assinadorDesktop-full.jar já está no lugar (SHA-256 conferido)."
else
  TMP="$(mktemp)"
  trap 'rm -f "$TMP"' EXIT
  echo "    Baixando o assinador do portal do TJPR…"
  curl -fsSL --retry 3 --connect-timeout 30 --max-time 900 -o "$TMP" "$JAR_URL"
  RECEBIDO="$(sha256sum "$TMP" | cut -d' ' -f1)"
  if [ "$RECEBIDO" != "$JAR_SHA" ]; then
    echo "O assinador baixado do TJPR não confere com a versão esperada." >&2
    echo "  esperado: $JAR_SHA" >&2
    echo "  recebido: $RECEBIDO" >&2
    echo "Se o TJPR publicou uma versão nova, confira-a e atualize JAR_SHA neste script." >&2
    exit 1
  fi
  install -m 0644 "$TMP" "$JAR"
fi

CLASSE="$ASSINADOR/AssinarProjudi.class"
if [ ! -f "$CLASSE" ] || [ "$FONTE" -nt "$CLASSE" ] || [ "$JAR" -nt "$CLASSE" ]; then
  echo "    Compilando o adaptador AssinarProjudi…"
  COMPILAR="$(mktemp -d)"
  "$JAVA_HOME/bin/javac" -encoding UTF-8 --release 17 -nowarn -cp "$JAR" -d "$COMPILAR" "$FONTE"
  install -m 0644 "$COMPILAR/AssinarProjudi.class" "$CLASSE"
  rm -rf "$COMPILAR"
fi
chmod -R a+rX "$ASSINADOR"
echo "    Assinador instalado em $ASSINADOR"
