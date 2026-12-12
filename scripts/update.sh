#!/usr/bin/env bash
set -euo pipefail

# Beispiel:
# APP_DIR=/srv/eidiv CHECKOUT_REF=v1.2 scripts/update.sh
APP_DIR="${APP_DIR:-/home/daniel/eidiv}"
CHECKOUT_REF="${CHECKOUT_REF:-}"
BACKUP_DIR="${BACKUP_DIR:-$APP_DIR/backups}"
SERVICE_NAME="${SERVICE_NAME:-eidiv}"
VENV_DIR="${VENV_DIR:-$APP_DIR/env}"
PY="$VENV_DIR/bin/python"

die() {
  echo "Fehler: $*" >&2
  exit 1
}

[ -n "$CHECKOUT_REF" ] || die "CHECKOUT_REF fehlt. Erlaubt sind nur Tags, z. B. CHECKOUT_REF=v1.3.1 scripts/update.sh"
[ -d "$APP_DIR/.git" ] || die "Kein Git-Repository unter $APP_DIR gefunden."
[ -x "$PY" ] || die "Virtuelle Umgebung nicht gefunden: $PY"
[ -f "$APP_DIR/.env" ] || die "Environment-Datei nicht gefunden: $APP_DIR/.env. Bitte install.sh bzw. die Service-Konfiguration pruefen."

APP_USER="$(stat -c '%U' "$APP_DIR")"
id "$APP_USER" >/dev/null 2>&1 || die "Besitzer '$APP_USER' von $APP_DIR existiert nicht."

run_as_app() {
  sudo -u "$APP_USER" -- "$@"
}

# Nur Tags sind als CHECKOUT_REF erlaubt: ein Tag zeigt immer auf denselben,
# getesteten Stand, ein Branch dagegen auf einen beweglichen.
checkout_tag() {
  local repo="$1" tag="$2"
  if ! run_as_app git -C "$repo" rev-parse -q --verify "refs/tags/$tag^{commit}" >/dev/null; then
    echo "Verfuegbare Tags (neueste zuerst):" >&2
    run_as_app git -C "$repo" for-each-ref --sort=-v:refname --count=5 --format="%(refname:short)" refs/tags >&2
    die "'$tag' ist kein Tag. Es sind nur Tags erlaubt, z. B. CHECKOUT_REF=v1.3.1."
  fi
  run_as_app git -C "$repo" -c advice.detachedHead=false checkout --detach "refs/tags/$tag"
}

# SECRET_KEY ergaenzen, falls er in .env fehlt oder leer ist. Ohne ihn startet
# Django mit DEBUG=0 nicht (siehe eidiv/settings.py).
ensure_secret_key() {
  local env_file="$1" python="$2" key
  if ! run_as_app grep -Eq '^SECRET_KEY=["'"'"']?[^"'"'"'[:space:]]' "$env_file"; then
    key="$(run_as_app "$python" -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())')"
    printf '\nSECRET_KEY="%s"\n' "$key" | sudo -u "$APP_USER" tee -a "$env_file" >/dev/null
    echo "Zufaelliger SECRET_KEY wurde in $env_file ergaenzt."
  fi
}

# Datenbank und Sicherungen enthalten Personendaten: nur fuer den Anwendungsbenutzer lesbar.
secure_runtime_files() {
  local f
  run_as_app mkdir -p "$BACKUP_DIR"
  run_as_app chmod 700 "$BACKUP_DIR"
  run_as_app find "$BACKUP_DIR" -type f -exec chmod 600 {} +
  for f in "$APP_DIR/db.sqlite3" "$APP_DIR/db.sqlite3-journal" "$APP_DIR/db.sqlite3-wal" "$APP_DIR/db.sqlite3-shm"; do
    if [ -e "$f" ]; then
      run_as_app chmod 600 "$f"
    fi
  done
}

# Bestehende Installationen: UMask=0077 per Drop-in nachruesten, damit vom Dienst
# neu angelegte Dateien (z. B. SQLite-Journal) nicht fuer andere lesbar sind.
ensure_service_umask() {
  local dropin_dir="/etc/systemd/system/$SERVICE_NAME.service.d"
  if [ "$(systemctl show -p UMask --value "$SERVICE_NAME")" != "0077" ]; then
    sudo install -d -m 755 "$dropin_dir"
    printf '[Service]\nUMask=0077\n' | sudo tee "$dropin_dir/10-umask.conf" >/dev/null
    sudo systemctl daemon-reload
    echo "UMask=0077 fuer $SERVICE_NAME ergaenzt ($dropin_dir/10-umask.conf)."
  fi
}

run_as_app test -r "$APP_DIR/.env" || die "$APP_USER kann $APP_DIR/.env nicht lesen."
run_as_app chmod 600 "$APP_DIR/.env"
ensure_secret_key "$APP_DIR/.env" "$PY"
secure_runtime_files

echo "[1/6] Git: fetch & checkout"
CURRENT_REF="$(git -C "$APP_DIR" rev-parse HEAD)"
run_as_app git -C "$APP_DIR" fetch --tags origin
checkout_tag "$APP_DIR" "$CHECKOUT_REF"

echo "[2/6] Python-Abhaengigkeiten aktualisieren"
run_as_app "$PY" -m pip install --upgrade pip wheel --no-cache-dir
run_as_app "$PY" -m pip install -r "$APP_DIR/requirements.txt" --no-cache-dir

echo "[3/6] Datenbank sichern"
TS="$(date +"%Y%m%d-%H%M%S")"
if [ -f "$APP_DIR/db.sqlite3" ]; then
  if command -v sqlite3 >/dev/null 2>&1; then
    run_as_app sqlite3 "$APP_DIR/db.sqlite3" ".backup '$BACKUP_DIR/db-$TS.sqlite3'"
  else
    run_as_app cp "$APP_DIR/db.sqlite3" "$BACKUP_DIR/db-$TS.sqlite3"
  fi
fi
secure_runtime_files

echo "[4/6] Django migrate/collectstatic"
run_as_app "$PY" "$APP_DIR/manage.py" migrate --noinput
run_as_app "$PY" "$APP_DIR/manage.py" collectstatic --noinput

echo "[5/6] Service neu starten"
secure_runtime_files
ensure_service_umask
sudo systemctl restart "$SERVICE_NAME"
sleep 2
sudo systemctl status "$SERVICE_NAME" --no-pager || true

echo "[6/6] Fertig. Vorheriger Commit war: $CURRENT_REF"
echo "Rollback: git -C $APP_DIR checkout --detach $CURRENT_REF bzw. CHECKOUT_REF=<vorheriger Tag> APP_DIR=$APP_DIR scripts/update.sh und DB-Backup zurueckspielen, falls Migrationen betroffen waren."
