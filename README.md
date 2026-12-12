# EiDiV

## Erstinstallation

Das Skript installiert Systempakete, legt die Python-Umgebung an, initialisiert
Django und schreibt die systemd-Unit passend zu `APP_USER` und `APP_DIR`.

```bash
git clone https://github.com/dan-chem/eidiv.git
cd eidiv
APP_USER=daniel APP_DIR=/home/daniel/eidiv CHECKOUT_REF=vX.Y scripts/install.sh
```

Die Variablen können für eine andere Installation angepasst werden, zum
Beispiel `APP_USER=eidiv APP_DIR=/srv/eidiv`. Die erzeugte Unit verwendet
dann genau dieses Verzeichnis und erwartet die Datei `$APP_DIR/.env`.

Beim ersten Lauf wird `.env.example` als `.env` angelegt und ein zufälliger
`SECRET_KEY` ergänzt. Ist `ADMIN_PASSWORD` leer, erzeugt das Skript beim
Anlegen des ersten Admin-Kontos ein zufälliges Passwort und gibt es einmalig
im Terminal aus. Vor dem Produktivbetrieb müssen insbesondere Hosts und
SMTP-Zugangsdaten in `.env` geprüft werden.

Nützliche optionale Variablen:

```bash
APP_GROUP=www-data SERVICE_NAME=eidiv VENV_DIR=/home/daniel/eidiv/env scripts/install.sh
```

## Update

Updates erwarten eine vorhandene Installation, `.env` und virtuelle Umgebung.
Die Django-Schritte und das Datenbank-Backup laufen als Besitzer des
Anwendungsverzeichnisses, damit SQLite- und Static-Dateirechte konsistent
bleiben.

```bash
APP_DIR=/home/daniel/eidiv CHECKOUT_REF=vX.Y scripts/update.sh
```

`CHECKOUT_REF` ist bei `install.sh` und `update.sh` Pflicht und muss ein
Git-Tag sein (z. B. `v1.3.1`). Branches wie `master` werden abgelehnt, damit
nur freigegebene Stände installiert werden.

Datenbank und Sicherungen sind nur für den Anwendungsbenutzer lesbar
(`db.sqlite3` mit `600`, `backups/` mit `700`); der Dienst läuft mit
`UMask=0077`. Fehlt in `.env` ein `SECRET_KEY`, ergänzen beide Skripte einen
zufälligen Schlüssel.

Das Skript legt vor Migrationen eine Sicherung von `db.sqlite3` unter
`$APP_DIR/backups/` an und startet anschließend den Service neu.

## Fehlerdiagnose

Wenn systemd meldet, dass die Environment-Datei nicht gefunden wurde:

```bash
systemctl cat eidiv
ls -l /home/daniel/eidiv/.env
```

`WorkingDirectory`, `EnvironmentFile` und `ExecStart` in der Unit müssen zum
tatsächlich installierten `APP_DIR` passen. Bei einer Unit aus einer älteren
Installation kann `install.sh` mit den korrekten Variablen erneut ausgeführt
werden; `.env` wird dabei nicht überschrieben und eine vorhandene Datenbank
vor Migrationen unter `$APP_DIR/backups/` gesichert.

## Entwicklung

Für die lokale Entwicklung eine `.env` mit `DEBUG=1` anlegen; ohne sie
startet Django nicht (es fehlt dann der `SECRET_KEY`).

Die Oberfläche nutzt Tailwind als fertig gebaute Datei `static/css/app.css`.
Nach dem Hinzufügen neuer Tailwind-Klassen in Templates oder Formularen:

```bash
scripts/build-css.sh
```

JavaScript gehört nach `static/js/`; Inline-Skripte in Templates blockiert
die Content-Security-Policy.
