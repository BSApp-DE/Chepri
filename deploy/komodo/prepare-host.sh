#!/bin/sh
# Einmalig als root auf dem Docker-Host ausführen: legt die Bind-Mount-Verzeichnisse und den
# OIDC-Signing-Key an. Mehrfaches Ausführen ist ungefährlich (ein vorhandener Key bleibt).
set -eu

BASE="${1:-/srv/chepri}"
APP_UID=10001 # Benutzer im Chepri-Container (siehe Dockerfile)
PG_UID=999    # Benutzer „postgres“ im offiziellen Image

[ "$(id -u)" = 0 ] || { echo "Bitte als root ausführen (sudo)." >&2; exit 1; }
command -v openssl >/dev/null || { echo "openssl fehlt." >&2; exit 1; }

umask 077
mkdir -p "$BASE/postgres" "$BASE/media" "$BASE/backups" "$BASE/secrets"
chmod 755 "$BASE"

KEYS="$BASE/secrets/oidc-keys.json"
if [ -s "$KEYS" ]; then
    echo "Signing-Key vorhanden, bleibt unverändert: $KEYS"
else
    pem="$(openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072)"
    # PEM als JSON-String: Zeilenumbrüche als \n
    pem_json="$(printf '%s\n' "$pem" | awk '{printf "%s\\n", $0}')"
    printf '[{"pem": "%s", "issued_at": "%s"}]\n' "$pem_json" "$(date -u +%Y-%m-%dT%H:%M:%S+00:00)" >"$KEYS"
    echo "Signing-Key erzeugt: $KEYS"
fi

chown -R "$APP_UID:$APP_UID" "$BASE/media" "$BASE/secrets"
# Nur das Verzeichnis selbst: den Inhalt verwaltet PostgreSQL
chown "$PG_UID:$PG_UID" "$BASE/postgres"
chmod 700 "$BASE/postgres" "$BASE/media" "$BASE/backups" "$BASE/secrets"
chmod 400 "$KEYS"
echo "Fertig: $BASE"
