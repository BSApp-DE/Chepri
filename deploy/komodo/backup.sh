#!/bin/sh
# Backup im laufenden Betrieb: PostgreSQL-Dump + Medien nach /srv/chepri/backups und – wenn
# konfiguriert – verschlüsselt (restic) nach S3, dort zusätzlich der OIDC-Signing-Key.
# Als root auf dem Docker-Host ausführen (cron). S3-Zugang: backup-s3.env.example.
#
#   sh backup.sh                  Backup erstellen
#   sh backup.sh restic <args>    restic mit dem konfigurierten Repository (snapshots, check, restore)
set -eu

BASE="${CHEPRI_DATA_DIR:-/srv/chepri}"
DB_CONTAINER="${DB_CONTAINER:-chepri-db}"
KEEP_DAYS="${KEEP_DAYS:-14}" # lokale Kopien
S3_ENV="${S3_ENV:-/etc/chepri-backup.env}"
RESTIC_IMAGE="${RESTIC_IMAGE:-restic/restic:0.20.0}"

umask 077
# Vorab anlegen: sonst erzeugt Docker das Verzeichnis für alle lesbar
mkdir -p "$BASE/restore"

# restic läuft als Container; gesichert wird immer unter /backup, wiederhergestellt nach /restore
restic() {
    docker run --rm --env-file "$S3_ENV" \
        -e RESTIC_CACHE_DIR=/cache -v chepri-restic-cache:/cache \
        -v "$BASE/restore:/restore" \
        ${DUMP:+-v "$DUMP:/backup/db.dump:ro"} \
        ${DUMP:+-v "$BASE/media:/backup/media:ro"} \
        ${DUMP:+-v "$BASE/secrets/oidc-keys.json:/backup/oidc-keys.json:ro"} \
        "$RESTIC_IMAGE" "$@"
}

DUMP=""
if [ "${1:-}" = restic ]; then
    shift
    [ -f "$S3_ENV" ] || { echo "S3 nicht konfiguriert: $S3_ENV fehlt" >&2; exit 1; }
    restic "$@"
    exit
fi

stamp="$(date +%Y%m%d-%H%M%S)"
dump="$BASE/backups/db-$stamp.dump"

docker exec "$DB_CONTAINER" pg_dump -U chepri -d chepri -Fc >"$dump.partial"
docker exec -i "$DB_CONTAINER" pg_restore --list <"$dump.partial" >/dev/null
mv "$dump.partial" "$dump"

tar -czf "$BASE/backups/media-$stamp.tar.gz" -C "$BASE" media

find "$BASE/backups" -maxdepth 1 -type f \( -name 'db-*' -o -name 'media-*.tar.gz' \) \
    -mtime +"$KEEP_DAYS" -delete
echo "Lokales Backup $stamp fertig"

if [ ! -f "$S3_ENV" ]; then
    echo "Hinweis: $S3_ENV fehlt, kein Backup nach S3" >&2
    exit 0
fi

DUMP="$dump"
# Exit-Code 10 = Repository existiert noch nicht; andere Fehler (Zugang, Netz) brechen ab
rc=0
restic cat config >/dev/null || rc=$?
case $rc in
    0) ;;
    10) restic init ;;
    *) exit "$rc" ;;
esac
restic backup --host chepri --tag chepri /backup
restic forget --host chepri --tag chepri --group-by host,tags --prune \
    --keep-daily 14 --keep-weekly 8 --keep-monthly 12
echo "S3-Backup $stamp fertig"
