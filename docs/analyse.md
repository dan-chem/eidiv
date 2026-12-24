# EiDiV – Code- und Sicherheitsanalyse

Stand: 12.12.2026, Version 1.3 (Commit `3892609`). Der Code wurde dafür nicht geändert.

**Bearbeitungsstand:** 24.12.2026, Version 1.4.2. ~~Durchgestrichenes~~ ist erledigt, dahinter steht die Version. Teilweise erledigte Punkte sind entsprechend vermerkt. Der übrige Text und die Zeilenangaben beschreiben den Stand der Analyse (Version 1.3).

**Grundlage:** vollständige Durchsicht von Python-Code, Templates, Einstellungen und Shell-Skripten; Testlauf (20 Tests, alle grün); `manage.py check --deploy` mit Produktionseinstellungen; `shellcheck` auf beide Skripte (ohne Befund); Durchsicht der Git-Historie auf eingecheckte Secrets. Drei Befunde (K2, W1, W2) wurden zusätzlich gegen eine Wegwerf-Testdatenbank nachgestellt.

**Kurzfazit:** Die Anwendung ist klein, gut lesbar und hat eine saubere Grundstruktur: Login-Pflicht auf allen Seiten, CSRF-Schutz, escapte Ausgaben, transaktionales Speichern. Die größten Risiken liegen nicht im Anwendungscode, sondern im Betrieb: Gunicorn ist ungeschützt im Netz erreichbar, es gibt keine regelmäßige Datensicherung, und Abhängigkeiten sind nicht vollständig festgeschrieben. Beim Datenschutz fehlen ein Rollen- und ein Löschkonzept für die personenbezogenen Daten.

---

## 1. Architektur und Datenfluss

### Aufbau

| App | Inhalt |
|---|---|
| `core` | Stammdaten (`Mitglied`, Fahrzeuge, Anhänger, Abrollbehälter, Stichworte, ~15 Nachschlagetabellen), Mail-Empfänger, Mail-Service, Login-Formular, Startseite |
| `einsatz` | Einsatzbericht mit 7 Unterlisten (Löschwasser, Einsatzmittel, Fahrzeuge, Abrollbehälter, Anhänger, Ortsfeuerwehren, Zusatzstellen), betroffener Person und Teilnehmern |
| `dienst` | Dienstbericht, gleiches Muster mit 3 Unterlisten und Teilnehmern |
| `pdfs` | leer |

Stammdaten werden ausschließlich im Django-Admin gepflegt. Die Oberfläche ist serverseitig gerendert (Django-Templates), mit HTMX für das Hinzufügen von Tabellenzeilen und Tailwind für das Layout. Beides wird von CDNs geladen.

### Datenfluss beim Anlegen eines Berichts

```
Browser ──POST──▶ einsatz_neu / dienst_neu
                    │ 1. Hauptformular + alle Formsets + Teilnehmerliste validieren
                    │ 2. transaction.atomic():
                    │      laufende Nummer vergeben (max(seq)+1 im Jahr von start_dt)
                    │      Bericht, Unterlisten, Teilnahmen speichern
                    │ 3. pdf.html rendern → WeasyPrint → PDF-Bytes      (außerhalb der Transaktion)
                    │ 4. PDF per Mail (BCC) an alle aktiven MailEmpfaenger (synchron, Timeout 20 s)
                    │      Fehler → nur Warnhinweis, Bericht bleibt gespeichert
                    ▼
                  Redirect auf Detailseite
```

Nach dem Anlegen gibt es keine Bearbeitungsansicht. Korrekturen laufen ausschließlich über den Admin, der auch das PDF erneut verschicken kann.

### Betrieb

```
Internet ──https──▶ Reverse Proxy (NPM) ──http──▶ Gunicorn 0.0.0.0:8000 (3 Worker)
                                                   ├─ WhiteNoise (Static)
                                                   └─ SQLite db.sqlite3
```

`install.sh` richtet alles inklusive systemd-Unit ein. `update.sh` checkt einen Git-Ref aus, sichert die Datenbank, migriert und startet den Dienst neu.

---

## 2. Kritisch

### K1 – Gunicorn lauscht ungeschützt auf allen Netzwerkschnittstellen

**Fundstelle:** [scripts/install.sh:108](../scripts/install.sh#L108) (`--bind 0.0.0.0:8000`), [eidiv/settings.py:57-58](../eidiv/settings.py#L57-L58)

Die Anwendung ist neben dem Proxy direkt per HTTP auf Port 8000 erreichbar. Gleichzeitig vertraut Django blind den Headern `X-Forwarded-Proto` und `X-Forwarded-Host`, die bei direktem Zugriff jeder Client selbst setzen kann. `.env.example` sieht den direkten Zugriff (`http://192.168.111.130:8000`, `USE_SECURE_COOKIES=0`) sogar ausdrücklich vor.

**Auswirkung:**
- Passwörter und Session-Cookies gehen bei direktem Zugriff unverschlüsselt über das Netz.
- Ein gefälschter `X-Forwarded-Host` landet in `request.build_absolute_uri("/")`. Das ist die `base_url` für WeasyPrint ([einsatz/views.py:108](../einsatz/views.py#L108)), und die PDF-Templates binden `print.css` relativ ein. Der Server lädt dann beim PDF-Erzeugen Inhalte von einem fremden Host nach (serverseitige Anfrage an einen vom Angreifer gewählten Host, CSS-Einschleusung ins PDF).

**Empfehlung:** Gunicorn an `127.0.0.1:8000` oder einen Unix-Socket binden, wenn der Proxy auf demselben Host läuft. Läuft er auf einem anderen Host: nur dessen IP freigeben (Firewall) und Gunicorn mit `--forwarded-allow-ips=<Proxy-IP>` starten. `USE_X_FORWARDED_HOST` nur setzen, wenn der Proxy den Header selbst setzt und überschreibt. **Vorab prüfen:** ob Port 8000 heute von außerhalb des Servers erreichbar ist.

### K2 – Keine regelmäßige Datensicherung

**Fundstelle:** [scripts/update.sh:42-50](../scripts/update.sh#L42-L50), [scripts/install.sh:80-90](../scripts/install.sh#L80-L90)

Die SQLite-Datei ist der einzige Speicherort aller Einsatz- und Dienstberichte. Gesichert wird nur vor einer Migration. Zusätzlich:
- `sqlite3` wird von `install.sh` nicht installiert. Deshalb greift der Fallback `cp` auf die laufende Datenbank, und die Kopie kann inkonsistent sein, wenn gerade geschrieben wird.
- Sicherungen liegen auf derselben Platte wie das Original und werden nie aufgeräumt.

**Empfehlung:** täglicher systemd-Timer mit `sqlite3 db.sqlite3 ".backup …"`, Rotation (z. B. 14 Tage, 12 Monate), Kopie auf ein anderes System, gelegentlicher Wiederherstellungstest. `sqlite3` in die apt-Paketliste aufnehmen. Falls die VM bereits über Proxmox gesichert wird, ist das Risiko geringer. Dann sollte das im README stehen.

### K3 – Abhängigkeiten nicht vollständig festgeschrieben

**Fundstelle:** [requirements.txt](../requirements.txt), [scripts/update.sh:39](../scripts/update.sh#L39)

Nur die direkten Pakete sind gepinnt. Alle indirekten Abhängigkeiten (pydyf, Pillow, fonttools, cffi …) und `pip`/`wheel` selbst werden bei jedem `install.sh`/`update.sh` in der jeweils neuesten Version installiert. Genau so ist die PDF-Erzeugung mit pydyf 0.11+ kaputtgegangen (inzwischen mit `pydyf<0.11` behoben). Dasselbe kann jederzeit mit einem anderen Paket passieren, und zwar beim Update in Produktion.

**Empfehlung:** vollständige Sperrdatei erzeugen (`pip-compile` aus pip-tools oder `pip freeze` in einer getesteten Umgebung) und in den Skripten nur diese installieren. Nach jedem Update der Sperrdatei die Tests laufen lassen (siehe W11).

---

## 3. Wichtig

### Funktionale Fehler

~~**W1 – „Hinzufügen“ im Admin stürzt ab.** `year`/`seq` werden nur in den eigenen Views vergeben, nicht im Admin. Ein über den Admin angelegter Bericht endet mit HTTP 500 (`NOT NULL constraint failed: dienst_dienst.year`, nachgestellt). Empfehlung: in `EinsatzAdmin`/`DienstAdmin` `save_model` überschreiben und `assign_running_number` aufrufen, oder `has_add_permission` auf `False` setzen.~~ ✔ v1.4

~~**W2 – Einsatz- und Dienstnummern sind nicht verlässlich eindeutig** ([einsatz/services.py:12-31](../einsatz/services.py#L12-L31), [dienst/services.py:10-28](../dienst/services.py#L10-L28)). Nachgestellt:~~ ✔ v1.4 (sichtbare Nummer wird bei Storno bewusst wieder frei, eindeutig bleibt die Kennung)
- ~~Wird der neueste Bericht gelöscht, bekommt der nächste dieselbe Nummer (002/2026 → gelöscht → nächster Bericht wieder 002/2026). Das PDF mit der alten 002/2026 ist aber bereits verschickt.~~
- ~~Wird im Admin das Datum in ein anderes Jahr verschoben, bleibt die alte Nummer stehen (Datum 2025, Nummer 001/2026).~~
- ~~`select_for_update()` wirkt unter SQLite nicht. Zwei gleichzeitige Speichervorgänge können dieselbe Nummer ermitteln. Die Unique-Constraint verhindert Dubletten, der zweite Nutzer bekommt aber einen Serverfehler.~~

~~Empfehlung: pro Jahr einen Zähler in einer eigenen Tabelle führen, der nie zurückgesetzt wird. Löschen im Admin durch eine Markierung „storniert“ ersetzen. Nummer und Jahr nach dem Anlegen schreibgeschützt halten und das Datum nur innerhalb desselben Jahres änderbar machen. Bei SQLite die Transaktion mit `BEGIN IMMEDIATE` starten (Django 5.1+: `OPTIONS = {"transaction_mode": "IMMEDIATE"}`).~~

~~**W3 – Fehler bei der PDF-Erzeugung führt nach dem Speichern zum Serverfehler** ([einsatz/views.py:106-108](../einsatz/views.py#L106-L108), [dienst/views.py:158-160](../dienst/views.py#L158-L160)). Das PDF wird außerhalb des `try` erzeugt. Scheitert es (wie zuletzt mit pydyf), ist der Bericht gespeichert, aber der Nutzer sieht eine Fehlerseite. Lädt er neu oder speichert erneut, entsteht ein Duplikat. Empfehlung: PDF-Erzeugung mit in den `try`-Block nehmen und mit derselben Warnung behandeln wie einen Mailfehler.~~ ✔ v1.4

~~**W4 – `update.sh` mit `CHECKOUT_REF=master` aktualisiert nichts** ([scripts/update.sh:35-36](../scripts/update.sh#L35-L36)). `git fetch` plus `git checkout master` wechselt nur auf den lokalen Branch, ohne ihn auf `origin/master` vorzuspulen. Das Skript meldet trotzdem Erfolg. Mit Tags (wie im README) funktioniert es. `install.sh` checkt aber standardmäßig `master` aus. Empfehlung: `git checkout --detach "origin/$CHECKOUT_REF"`, wenn ein gleichnamiger Remote-Branch existiert, sonst den Tag oder Commit auschecken. Alternativ nur Tags erlauben.~~ ✔ v1.4 (nur noch Tags erlaubt)

### Sicherheit und Datenschutz

**W5 – Jeder angemeldete Nutzer sieht alle personenbezogenen Daten.** Es gibt keine Rollen: jeder Login kann alle Berichte samt betroffener Person (Name, Anschrift, Telefon, Kfz-Kennzeichen, Kostenbefreiung mit Begründung) sowie Teilnehmerlisten mit Jugendfeuerwehr-Mitgliedern (Minderjährige) einsehen und als PDF laden. Außerdem:
- ~~Es wird nicht festgehalten, wer einen Bericht angelegt hat (`created_by` fehlt, `Dienst` hat nicht einmal `created_at`).~~ ✔ v1.4
- Es gibt kein Lösch- oder Aufbewahrungskonzept (DSGVO Art. 5 Abs. 1 lit. e).
- Die Personendaten gehen als PDF-Anhang per Mail an alle Empfänger und liegen dann in deren Postfächern.
- ~~Die Personenangaben sind Pflichtfelder ([einsatz/models.py:135](../einsatz/models.py#L135)). Auch bei Fehlalarm oder Sicherheitswache muss ein Name eingetragen werden, was zu Platzhalter- oder überflüssigen Daten führt.~~ ✔ v1.4

Empfehlung: Django-Gruppen (z. B. „Erfassen“, „Lesen“, „Personendaten“) und Prüfungen in den Views; ~~`created_by` ergänzen;~~ ~~Personenblock optional machen;~~ Aufbewahrungsfrist festlegen und per Management-Command umsetzen; prüfen, ob die Mail die Personendaten wirklich enthalten muss.

~~**W6 – Unsichere Standardwerte, wenn `.env` unvollständig ist** ([eidiv/settings.py:26-29](../eidiv/settings.py#L26-L29)). Ohne `DEBUG`-Eintrag läuft die Anwendung im Debug-Modus. Fehlerseiten zeigen dann Quelltext, lokale Variablen und damit auch Personendaten. Ohne `SECRET_KEY` wird ein fest im Code stehender Schlüssel verwendet, mit dem sich Sessions fälschen lassen. Empfehlung: `DEBUG` standardmäßig `0`; beim Start abbrechen, wenn `DEBUG=0` und `SECRET_KEY` fehlt.~~ ✔ v1.4

~~**W7 – Skripte von Fremd-CDNs ohne Integritätsprüfung** ([templates/base.html:13](../templates/base.html#L13), [templates/base.html:139](../templates/base.html#L139)). Tailwind (Play-CDN, laut Hersteller nicht für Produktion gedacht) und HTMX werden bei jedem Seitenaufruf von `cdn.tailwindcss.com` und `unpkg.com` geladen, ohne `integrity`-Attribut. Ein kompromittiertes CDN könnte Code in einer Sitzung mit Zugriff auf alle Personendaten ausführen. Außerdem geht bei jedem Aufruf die IP-Adresse an Dritte (DSGVO-relevant). Empfehlung: HTMX lokal unter `static/` ablegen, Tailwind einmalig zu einer statischen CSS-Datei bauen, danach eine Content-Security-Policy setzen.~~ ✔ v1.4

**W8 – Kein Schutz gegen Passwort-Rateangriffe.** Login und `/admin/` sind über das Internet erreichbar und haben keine Begrenzung der Fehlversuche. Empfehlung: `django-axes` o. ä., oder Rate-Limit im Proxy; Admin optional nur aus dem internen Netz.

~~**W9 – Dateirechte für Datenbank und Sicherungen.** Datenbank und Sicherungen entstehen mit der Standard-umask (in der Regel lesbar für alle lokalen Benutzer). Unter `/home/daniel` schützt das Home-Verzeichnis (750). Bei `APP_DIR=/srv/eidiv`, wie im README vorgeschlagen, wären die Personendaten für jeden lokalen Benutzer lesbar. Empfehlung: in den Skripten `chmod 600` bzw. `UMask=0077` in der systemd-Unit.~~ ✔ v1.4

### Wartbarkeit und Tests

~~**W10 – Veraltete Paketversionen.** Django 5.2.6 ist ein frühes Patch-Release der LTS-Reihe. Seitdem sind mehrere Sicherheitsupdates erschienen. Außerdem läuft die Umgebung unter Python 3.14, das Django 5.2 nach meinem Kenntnisstand erst ab einem späteren 5.2.x-Release offiziell unterstützt (in den Release Notes prüfen). WeasyPrint 62.3 ist ebenfalls alt und der Grund für den pydyf-Pin. Empfehlung: Django auf das aktuelle 5.2.x heben; WeasyPrint-Upgrade mit Sichtprüfung der PDFs einplanen.~~ ✔ v1.4 (Django 5.2.20, WeasyPrint 70.0)

**W11 – Die zentralen Abläufe sind nicht getestet.** Die 20 vorhandenen Tests prüfen vor allem Darstellung, Escaping und Formular-Details. Es fehlen Tests für:
- das Anlegen per POST (`einsatz_neu`, `dienst_neu`): Speichern aller Unterlisten, Abgleich der Teilnehmer, AGT-Minuten nur für AGT-Mitglieder, Kategorie-/Stichwort-Prüfung *(Teilweise erledigt: Speichern und Pflichtangaben sind getestet; Unterlisten, Teilnehmer und AGT-Minuten beim Anlegen fehlen noch.)*
- ~~die Nummernvergabe (Jahreswechsel, Löschen, Jahr aus `start_dt`)~~ ✔ v1.4
- den Mailversand (mit `locmem`-Backend: Empfänger, BCC, Anhang) und das Verhalten bei Mail- und PDF-Fehlern *(Teilweise erledigt: PDF-Fehler, Versand und fehlende Empfänger sind getestet; BCC, Anhang und Mailfehler fehlen noch.)*
- die Login-Pflicht für *alle* Views (heute nur für die AGT-API getestet)
- die HTMX-Endpunkte (richtiger Prefix, Index, ungültige `TOTAL_FORMS`)
- den Admin: Neuanlage (würde W1 aufdecken), PDF-Ansicht, „Mail erneut“ *(Teilweise erledigt: Neuanlage, PDF-Ansicht und Rechte sind getestet; ein erfolgreicher erneuter Versand fehlt noch.)*

Es gibt keine CI. Empfehlung: GitHub Actions mit `manage.py test`, `manage.py check --deploy`, `makemigrations --check` und `shellcheck`.

**W12 – Fehler bleiben unbemerkt.** Es gibt keine `LOGGING`-Konfiguration und keine `ADMINS`. Fehlgeschlagene Mails und Serverfehler landen nur im systemd-Journal, und niemand wird benachrichtigt. Ob ein Bericht tatsächlich verschickt wurde, wird nirgends gespeichert. Empfehlung: Fehler-Mails an Admins, Versandstatus (Zeitpunkt, Erfolg) am Bericht speichern. *(Teilweise erledigt in v1.4.2: Hinweis beim Speichern, wenn keine aktiven Mail-Empfänger eingetragen sind.)*

### Shell-Skripte

Positiv: `set -euo pipefail`, Prüfung der Voraussetzungen mit klaren Fehlermeldungen, idempotente Erstinstallation, `.env` wird nie überschrieben, Datenbanksicherung vor jeder Migration, shellcheck ohne Befund.

**W13 – Kein Rollback-Hinweis bei Abbruch** ([scripts/update.sh](../scripts/update.sh)). Bricht `pip install` oder `migrate` ab, steht der Code bereits auf der neuen Version, während der laufende Dienst noch die alte im Speicher hat. Beim nächsten Neustart (z. B. nach einem Server-Reboot) startet eine nicht migrierte Kombination. Der Rollback-Hinweis wird nur bei *Erfolg* ausgegeben. Empfehlung: `trap … ERR`, der den vorherigen Commit, den Pfad der Sicherung und die Rollback-Befehle ausgibt. Nach dem Neustart eine echte Prüfung per HTTP (z. B. `curl -fsS http://127.0.0.1:8000/accounts/login/`) statt nur `systemctl status`.

---

## 4. Nice-to-have

### Sicherheit
- **N1 – E-Mail-Versand per GET im Admin.** „Mail erneut“ ([einsatz/admin.py:184](../einsatz/admin.py#L184), [dienst/admin.py:101](../dienst/admin.py#L101)) verschickt Mails per einfachem Link-Aufruf, ohne CSRF-Schutz und ohne Rückfrage. Ein präparierter Link kann bei einem angemeldeten Admin Mails auslösen. Besser: Bestätigungsseite mit POST. *(Teilweise erledigt in v1.4.2: Der Versand verlangt jetzt das Änderungsrecht, läuft aber weiter per GET.)*
- **N2 – HSTS und HTTPS-Weiterleitung.** `check --deploy` meldet `SECURE_HSTS_SECONDS` und `SECURE_SSL_REDIRECT`. Beides kann auch der Proxy übernehmen; dann im README dokumentieren.
- **N3 – Sitzungsdauer.** Sessions laufen 2 Wochen und überleben das Schließen des Browsers. Auf gemeinsam genutzten Rechnern im Gerätehaus ist eine kürzere Dauer sinnvoll.
- **N4 – Erzeugtes Admin-Passwort im Terminal.** `ensure_superuser` gibt das erzeugte Passwort im Klartext aus, es landet im Scrollback und eventuell in Logs. Vertretbar, sollte aber im README stehen, mit dem Hinweis, es sofort zu ändern.
- **N5 – Git-Historie geprüft:** keine echten Secrets. `.env` und Datenbank waren nie eingecheckt; in alten Versionen von `.env.example` stehen nur Platzhalter (`PLEASE_CHANGE_ME`, `Passwort`).

### Technische Schulden
- **N6 – Doppelter Code.** `assign_running_number`, `render_html_to_pdf_bytes`, `_build_grouped_rows`, die Teilnehmer-Logik und die Admin-Aktionen existieren doppelt in `einsatz` und `dienst`. Die 10 HTMX-Views sind bis auf Prefix und Template identisch. ~~`dienst/admin.py:53` hat sogar einen dritten PDF-Renderer, der `print.css` nicht direkt einbindet.~~ ✔ v1.4.2 Gemeinsame Hilfsfunktionen in `core` und eine generische HTMX-View würden viel Code einsparen. *(Teilweise erledigt: Die Nummernvergabe liegt jetzt gemeinsam in `core/services/nummern.py`.)*
- **N7 – Toter Code und Altlasten:**
  - `einsatz/services.py:send_mail_with_pdf`
  - `EinsatzTeilnahmeFormSet`
  - ungenutzte ~~`css_url`-Variablen~~ und Imports (`Max`, `timezone`, `transaction` in den Admin-Modulen)
  - die nur von Tests aufgerufenen Endpunkte `api_mitglied_agt` und `stichwort_kategorie_api`
  - die leere App `pdfs`
  - `static/pdfs/print.css` (nirgends eingebunden)
  - `README.md_old`
- **N8 – Private Django-API.** `fs._construct_form(idx)` kann sich mit jedem Django-Update ändern. Die öffentliche Alternative ist `fs.empty_form` mit Ersetzen von `__prefix__`.
- **N9 – Ungenutzte Felder.** `stunden` an Fahrzeugen und Anhängern wird nicht mehr erfasst, `summe_fahrzeugstunden` ist deshalb immer 0. `dauer_minuten` gibt es nur bei `Einsatz`.
- **N10 – Fest verdrahtete Werte.** Landkreis-Standard „Mühldorf am Inn“ im Modell und Standardbenutzer `daniel` in den Skripten. Besser über Einstellungen bzw. Pflichtvariablen.
- **N11 – Doppelte Abfragen.** Die Kennzahlen-Properties (`teilnehmer_anzahl`, `summe_kilometer` …) lösen je Aufruf eine eigene Datenbankabfrage aus. Bei der aktuellen Datenmenge unkritisch, bei Listen oder Statistiken später per `annotate` lösen.
- **N12 – Kein Linter oder Formatter.** Uneinheitlicher Stil (mehrere Anweisungen pro Zeile mit `;`, gemischte Anführungszeichen). `ruff` mit Format-Check in der CI würde das automatisch prüfen.

### Verbesserungsideen
- ~~**N13 – Mitglieder deaktivieren.** Das Feld `aktiv` an `Mitglied` fehlt. Ausgeschiedene Mitglieder lassen sich wegen `PROTECT` nicht löschen und stehen für immer in der Teilnehmerliste.~~ ✔ v1.4.1
- **N14 – Korrekturablauf.** Bearbeiten in der Oberfläche statt im Admin, mit Änderungsprotokoll und erneutem Versand als „Korrektur“.
- **N15 – Jahresauswertung.** Einsatzstunden, AGT-Minuten und Kilometer je Jahr als Tabelle oder CSV-Export. Die Daten dafür sind vorhanden. *(Teilweise erledigt in v1.4: Helferstunden und Einsätze nach Kategorie stehen auf der Startseite.)*
- **N16 – Health-Check-Endpunkt** für Proxy und Monitoring.
- **N17 – Plausibilitätsprüfungen:** Höchstdauer eines Einsatzes, Obergrenze für AGT-Minuten, Warnung bei Beginn in der Zukunft.

---

## 5. Vorgeschlagene Reihenfolge

1. **Sofort, mit wenig Aufwand:** K1 (Bind-Adresse, Firewall), K2 (Backup-Timer, `sqlite3` installieren), ~~W3 (PDF-Fehler abfangen)~~, ~~W4 (`update.sh`)~~, ~~W6 (sichere Standardwerte)~~.
2. **Kurzfristig:** K3 (Sperrdatei), ~~W1 und W2 (Nummernvergabe und Admin)~~, ~~W10 (Django-Patches)~~, W11 (Tests für Anlegen und Nummern, CI).
3. **Mittelfristig:** W5 (Rollen, ~~`created_by`~~, Löschkonzept), ~~W7 (Assets lokal, CSP)~~, W8, ~~W9~~, W12, W13.
4. **Laufend:** Nice-to-have-Punkte, vor allem N6 und N7, bevor neue Funktionen dazukommen.
