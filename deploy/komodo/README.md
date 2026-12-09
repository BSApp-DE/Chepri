# Chepri in Produktion mit Komodo

Zwei Container – Chepri (API + Frontend, Image aus der Registry `ghcr.io/bsapp-de/chepri`, kein Build auf dem Server) und PostgreSQL 18 –, alle Daten als Bind-Mount unter `/srv/chepri`:

| Host | Container | Inhalt |
|---|---|---|
| `/srv/chepri/postgres` | `/var/lib/postgresql` (db) | PostgreSQL-Datenbank |
| `/srv/chepri/media` | `/app/media` | Avatare, App-Logos |
| `/srv/chepri/backups` | – (schreibt `backup.sh` vom Host) | Backups |
| `/srv/chepri/secrets/oidc-keys.json` | `/run/secrets/oidc-keys.json` (nur lesen) | OIDC-Signing-Key |

Die Datenbank hat keinen veröffentlichten Port und liegt in einem internen Docker-Netz.

## Voraussetzungen

- Das Image aus `main` enthält die PostgreSQL-Unterstützung (nach dem Merge dieser Dateien den CI-Lauf „Build & Push“ abwarten). Mit einem älteren Image bleibt der Container „unhealthy“.
- DNS-Name (z. B. `chepri.example.com`) und ein Reverse-Proxy mit gültigem TLS-Zertifikat. Passkeys und Cookies funktionieren nur über HTTPS.
- SMTP-Zugang mit STARTTLS (üblicherweise Port 587; implizites TLS auf 465 wird nicht unterstützt). Ohne funktionierende E-Mail kann sich niemand erstmals anmelden.

**Die Domain vorher endgültig festlegen:** Passkeys und der OIDC-Issuer sind an sie gebunden.

## 1. Host vorbereiten

Per SSH auf dem Docker-Host (läuft Komodo Periphery als Container, landet dessen Terminal nicht auf dem Host):

```bash
curl -fsSLO https://raw.githubusercontent.com/BSApp-DE/Chepri/main/deploy/komodo/prepare-host.sh
curl -fsSLO https://raw.githubusercontent.com/BSApp-DE/Chepri/main/deploy/komodo/backup.sh
sudo sh prepare-host.sh            # anderer Pfad: sudo sh prepare-host.sh /pfad  + CHEPRI_DATA_DIR setzen
```

`/srv/chepri/secrets/oidc-keys.json` danach an einem sicheren Ort sichern (Passwortmanager).

## 2. Image

Das Package `ghcr.io/bsapp-de/chepri` ist öffentlich; Komodo braucht keinen Registry-Account. Jeder Merge nach `main` veröffentlicht `latest` und die Build-Nummer als Tag.

## 3. Secrets in Komodo

*Settings → Variables*, jeweils als **Secret**:

| Name | Wert |
|---|---|
| `CHEPRI_SECRET_KEY` | Ausgabe von `openssl rand -hex 48` |
| `CHEPRI_DB_PASSWORD` | Ausgabe von `openssl rand -hex 32` |
| `CHEPRI_SMTP_PASSWORD` | SMTP-Passwort (bei `$`, `#` oder Leerzeichen den Versand nach dem Deploy besonders prüfen) |

## 4. Stack anlegen

Entweder [stack.toml](stack.toml) anpassen und per **Resource Sync** einspielen, oder in der UI:

- Server wählen, Quelle **Git Repo**: `BSApp-DE/Chepri`, Branch `main`
- Run Directory `deploy/komodo`, File Path `compose.yaml`
- *Environment*: den Block `environment` aus [stack.toml](stack.toml) übernehmen und Domain und E-Mail-Werte anpassen
- Deploy

Migrationen laufen beim Start automatisch. Der Stack ist fertig, wenn beide Container „healthy“ sind.

Das Datenbank-Passwort wird nur beim allerersten Start gesetzt. Späteres Ändern: erst `docker exec -it chepri-db psql -U chepri -c '\password'`, dann das Secret in Komodo anpassen und neu deployen.

## 5. Reverse-Proxy

Der Proxy muss `X-Forwarded-For` und `X-Forwarded-Proto` setzen. Chepri vertraut diesen Headern, deshalb darf Port 8000 **nur für den Proxy** erreichbar sein.

- **Proxy direkt auf dem Host** (Standard, `CHEPRI_BIND=127.0.0.1`), z. B. Caddy:
  ```
  chepri.example.com {
      reverse_proxy 127.0.0.1:8000
  }
  ```
- **Proxy als Container** (Traefik, Nginx Proxy Manager, Caddy): `127.0.0.1` ist von dort nicht erreichbar. Dafür gibt es [compose.caddy.yaml](compose.caddy.yaml) – anstelle von `compose.yaml` verwenden: kein veröffentlichter Port, Chepri hängt mit fester IP (`CHEPRI_IP`) im externen Netz `caddy-net`; im Caddyfile `reverse_proxy chepri:8000`. Nach Änderungen an einem Caddyfile aus `configs:` den Caddy-Stack mit Destroy + Deploy neu erzeugen. Bei anderen Proxys den Netznamen anpassen.
- **Proxy auf einem anderen Rechner:** `CHEPRI_BIND` auf die interne IP setzen und den Port per Firewall auf den Proxy beschränken.

Bei mehreren Proxys hintereinander `TRUSTED_PROXY_COUNT` entsprechend erhöhen, sonst stimmen Client-IPs (Rate-Limits, Audit-Log) nicht.

## 6. Ersten Admin anlegen

Auf dem Docker-Host (oder im Container-Terminal von Komodo, dann ohne `docker exec …`):

```bash
docker exec -it chepri python manage.py createsuperuser
docker exec chepri python manage.py shell -c "from django.contrib.auth.models import Group; from users.models import User; User.objects.get(email='du@example.com').groups.add(Group.objects.get(name='Chepri-Admins'))"
```

Dann unter `https://<domain>/login` anmelden, den E-Mail-Code eingeben und unter *Konto → Sicherheit* sofort Passkey oder TOTP und Recovery-Codes einrichten. Direkt nach dieser ersten Anmeldung sind die Admin-Bereiche noch gesperrt; sie öffnen sich, sobald ein Faktor eingerichtet ist (oder nach erneuter Anmeldung mit E-Mail-Code).

## Betrieb

### Backup

[backup.sh](backup.sh) sichert im laufenden Betrieb Datenbank (`pg_dump`) und Medien lokal nach `/srv/chepri/backups` (14 Tage) und lädt beides samt OIDC-Signing-Key verschlüsselt mit [restic](https://restic.net) in einen S3-Bucket (14 Tages-, 8 Wochen-, 12 Monatsstände). restic läuft als Container, auf dem Host muss nichts installiert werden.

Einmalig als root (der **Bucket muss bereits existieren**; bei falschem Namen oder Endpoint versucht restic es minutenlang weiter, bevor es abbricht):

```bash
curl -fsSL https://raw.githubusercontent.com/BSApp-DE/Chepri/main/deploy/komodo/backup-s3.env.example -o /etc/chepri-backup.env
chmod 600 /etc/chepri-backup.env
nano /etc/chepri-backup.env        # Endpoint, Bucket, Zugangsschlüssel, Passwort eintragen
sh /root/backup.sh                 # erster Lauf legt das Repository an
sh /root/backup.sh restic snapshots
```

Außerhalb des Servers (Passwortmanager) aufbewahren: `RESTIC_PASSWORD`, die S3-Zugangsschlüssel und `CHEPRI_SECRET_KEY`.

Ein Zugangsschlüssel, der alte Stände aufräumen darf, kann sie auch löschen, falls der Server kompromittiert wird. Dagegen hilft **Versionierung** im Bucket mit einer Regel, die alte Versionen z. B. nach 30 Tagen entfernt (sofern der Anbieter das kann). Den Schlüssel auf diesen einen Bucket beschränken.

In der root-Crontab (`crontab -e`); Fehlschläge stehen nur im Log:

```
15 3 * * * sh /root/backup.sh >> /var/log/chepri-backup.log 2>&1
30 4 * * 0 docker exec chepri sh -c 'python manage.py prune_audit && python manage.py prune_rotated_tokens && python manage.py clearsessions'
45 4 1 * * sh /root/backup.sh restic check >> /var/log/chepri-backup.log 2>&1
```

### Wiederherstellen

Als root, aus der lokalen Kopie:

```bash
docker stop chepri
docker exec -i chepri-db pg_restore -U chepri -d chepri --clean --if-exists --single-transaction --exit-on-error \
    < /srv/chepri/backups/db-<zeitstempel>.dump
cd /srv/chepri
tar -xzf backups/media-<zeitstempel>.tar.gz     # entpackt nach ./media
chown -R 10001:10001 media
docker start chepri
```

Aus S3, auch auf einem **neuen Server**: zuerst `prepare-host.sh`, `/etc/chepri-backup.env` anlegen und den Stack einmal deployen (leere Datenbank). Dann:

```bash
sh /root/backup.sh restic restore latest --target /restore    # landet in /srv/chepri/restore/backup
docker stop chepri
cd /srv/chepri
docker exec -i chepri-db pg_restore -U chepri -d chepri --clean --if-exists --single-transaction --exit-on-error \
    < restore/backup/db.dump
cp -a restore/backup/media/. media/
install -o 10001 -g 10001 -m 400 restore/backup/oidc-keys.json secrets/oidc-keys.json
chown -R 10001:10001 media
docker start chepri
rm -rf restore                                                # enthält Nutzerdaten und Key
```

**Updates:** Backup ausführen, `CHEPRI_IMAGE_TAG` auf die neue Build-Nummer (= Run-Nummer des CI-Laufs) setzen, Deploy. Mit festem Tag statt `latest` ist ein Zurück möglich: alten Tag setzen **und** das Backup von vor dem Update einspielen (Migrationen werden nicht zurückgerollt).

**PostgreSQL-Updates:** Minor-Versionen kommen mit „Pull + Deploy“. Ein Wechsel der Hauptversion (`postgres:18` → `19`) geht **nicht** durch Ändern des Tags, sondern braucht Dump, leeres Verzeichnis und Restore.

**Bekannte Grenzen:** Die Rate-Limits liegen im Speicher je Gunicorn-Worker (2 Worker: effektiv bis zu doppelt so hohe Limits, Zähler beginnen nach Neustart bei null). Der Stack ist für **eine** Chepri-Instanz ausgelegt.
