#!/usr/bin/env bash
# Scijud — atualização na VPS. Rode de dentro da pasta NOVA do app (a que você acabou de enviar):
#
#   sudo bash atualizar.sh
#
# Troca o código, atualiza as dependências e reinicia o serviço. Os dados (/var/lib/fl-intimacoes: banco,
# peças, autos, sessões dos tribunais e a conta do Codex) são preservados. O endereço (domínio ou IP) é o
# mesmo da instalação; para trocá-lo, rode: sudo bash instalar.sh novo.dominio.com.br
set -Eeuo pipefail
ORIGEM="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ "$(id -u)" -eq 0 ] || { echo "Rode como root: sudo bash atualizar.sh" >&2; exit 1; }
if [ ! -f /etc/fl-intimacoes/instalacao.conf ]; then
  echo "O Scijud ainda não foi instalado nesta VPS. Use: sudo bash instalar.sh <domínio>" >&2
  exit 1
fi
# Rodado da cópia instalada (/opt/fl-intimacoes/app), refaz a instalação com o mesmo código: serve de reparo.
exec bash "$ORIGEM/instalar.sh" --atualizar "$@"
