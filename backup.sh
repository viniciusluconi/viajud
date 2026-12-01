#!/usr/bin/env bash
# Viajud — cópia de segurança dos dados da VPS.
#
#   sudo bash backup.sh                 # banco, chave, peças geradas e conta do Codex
#   sudo bash backup.sh --completo      # tudo, inclusive autos baixados (trabalho/) e sessões dos tribunais
#   sudo bash backup.sh --destino /root/backups
#
# O banco (viajud.db) e a chave (chave.key) só servem juntos: sem a chave, as senhas guardadas não abrem.
# Para restaurar: systemctl stop viajud; tar -xzf <arquivo> -C /var/lib/viajud;
#                 chown -R viajud:viajud /var/lib/viajud; systemctl start viajud
set -Eeuo pipefail
DADOS=/var/lib/viajud
DESTINO=/var/backups/viajud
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
[ -f "$DADOS/viajud.db" ] || { echo "Banco não encontrado em $DADOS." >&2; exit 1; }

install -d -m 0700 "$DESTINO"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
# Cópia consistente do SQLite mesmo com o app rodando.
sqlite3 "$DADOS/viajud.db" ".backup '$TMP/viajud.db'"

# Sufixo em variável: com set -e, um $(...) que termina em falso (cópia simples) encerraria o script sem gravar.
SUFIXO=""
if [ "$COMPLETO" = 1 ]; then SUFIXO="-completo"; fi
ARQ="$DESTINO/viajud-$(date +%Y%m%d-%H%M%S)$SUFIXO.tar.gz"
ITENS=(chave.key saida codex)
[ "$COMPLETO" = 1 ] && ITENS+=(trabalho perfis diagnostico)
EXISTENTES=()
for i in "${ITENS[@]}"; do if [ -e "$DADOS/$i" ]; then EXISTENTES+=("$i"); fi; done
tar -czf "$ARQ" -C "$TMP" viajud.db -C "$DADOS" "${EXISTENTES[@]}"
chmod 0600 "$ARQ"
echo "Cópia gravada em $ARQ ($(du -h "$ARQ" | cut -f1))."
echo "Leve-a para fora da VPS, por exemplo: scp root@IP-DA-VPS:$ARQ ."
