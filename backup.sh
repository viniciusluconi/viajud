#!/usr/bin/env bash
# Scijud — cópia de segurança dos dados da VPS.
#
#   sudo bash backup.sh                 # banco, chave, peças geradas e conta do Codex
#   sudo bash backup.sh --completo      # tudo, inclusive autos baixados (trabalho/) e sessões dos tribunais
#   sudo bash backup.sh --destino /root/backups
#
# O banco (fl.db) e a chave (chave.key) só servem juntos: sem a chave, as senhas guardadas não abrem.
# Para restaurar: systemctl stop fl-intimacoes; tar -xzf <arquivo> -C /var/lib/fl-intimacoes;
#                 chown -R fl-intimacoes:fl-intimacoes /var/lib/fl-intimacoes; systemctl start fl-intimacoes
set -Eeuo pipefail
DADOS=/var/lib/fl-intimacoes
DESTINO=/var/backups/scijud
COMPLETO=0
while [ $# -gt 0 ]; do
  case "$1" in
    --completo) COMPLETO=1 ;;
    --destino)  DESTINO="$2"; shift ;;
    *) echo "Opção desconhecida: $1" >&2; exit 1 ;;
  esac
  shift
done
[ "$(id -u)" -eq 0 ] || { echo "Rode como root (sudo)." >&2; exit 1; }
[ -f "$DADOS/fl.db" ] || { echo "Banco não encontrado em $DADOS." >&2; exit 1; }

install -d -m 0700 "$DESTINO"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
# Cópia consistente do SQLite mesmo com o app rodando.
sqlite3 "$DADOS/fl.db" ".backup '$TMP/fl.db'"

ARQ="$DESTINO/scijud-$(date +%Y%m%d-%H%M%S)$([ "$COMPLETO" = 1 ] && echo -completo).tar.gz"
ITENS=(chave.key saida codex)
[ "$COMPLETO" = 1 ] && ITENS+=(trabalho perfis diagnostico)
EXISTENTES=()
for i in "${ITENS[@]}"; do if [ -e "$DADOS/$i" ]; then EXISTENTES+=("$i"); fi; done
tar -czf "$ARQ" -C "$TMP" fl.db -C "$DADOS" "${EXISTENTES[@]}"
chmod 0600 "$ARQ"
echo "Cópia gravada em $ARQ ($(du -h "$ARQ" | cut -f1))."
echo "Leve-a para fora da VPS, por exemplo: scp root@IP-DA-VPS:$ARQ ."
