#!/usr/bin/env bash
set -euo pipefail

# Baut static/css/app.css aus assets/tailwind.css und den Templates.
# Noetig nach Aenderungen an Tailwind-Klassen in Templates, Formular-Widgets oder JS.
# Die Tailwind-CLI (Standalone, inkl. Forms-Plugin) wird einmalig nach .cache/ geladen
# und gegen die feste Pruefsumme geprueft.

TAILWIND_VERSION="3.4.19"
TAILWIND_SHA256="4af3198c015616ea7d6617974ec3d70d987ecc00c1ca8463b0a30fd65cc7c06e"  # tailwindcss-linux-x64

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CLI="$ROOT/.cache/tailwindcss-$TAILWIND_VERSION"

die() {
  echo "Fehler: $*" >&2
  exit 1
}

[ "$(uname -s)-$(uname -m)" = "Linux-x86_64" ] || die "Das Skript kennt nur die Pruefsumme fuer Linux x86_64."

if [ ! -x "$CLI" ]; then
  mkdir -p "$ROOT/.cache"
  echo "Lade Tailwind-CLI v$TAILWIND_VERSION ..."
  curl -fsSL -o "$CLI.tmp" "https://github.com/tailwindlabs/tailwindcss/releases/download/v$TAILWIND_VERSION/tailwindcss-linux-x64"
  echo "$TAILWIND_SHA256  $CLI.tmp" | sha256sum -c --quiet - || { rm -f "$CLI.tmp"; die "Pruefsumme der Tailwind-CLI stimmt nicht."; }
  chmod +x "$CLI.tmp"
  mv "$CLI.tmp" "$CLI"
fi

cd "$ROOT"
"$CLI" --config tailwind.config.js --input assets/tailwind.css --output static/css/app.css --minify
echo "static/css/app.css aktualisiert."
