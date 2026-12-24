/**
 * Tailwind-Konfiguration fuer static/css/app.css.
 * Bauen mit: scripts/build-css.sh (laedt die Tailwind-CLI bei Bedarf herunter).
 * Die erzeugte app.css wird eingecheckt; der Server braucht weder Node noch die CLI.
 */
module.exports = {
  content: [
    "./templates/**/*.html",
    "./*/templates/**/*.html",
    // Klassen, die in Python-Code (Formular-Widgets) oder JavaScript vergeben werden
    "./core/**/*.py",
    "./einsatz/**/*.py",
    "./dienst/**/*.py",
    "./static/js/**/*.js",
  ],
  // Im Template zusammengesetzt (kat-{{ kategorie }}), deshalb findet Tailwind sie nicht selbst
  safelist: ["kat-brand", "kat-thl", "kat-abc", "kat-info", "kat-sonstig"],
  theme: {
    extend: {
      colors: {
        brand: {
          50: "#eff6ff",
          100: "#dbeafe",
          200: "#bfdbfe",
          600: "#2563eb",
          700: "#1d4ed8",
        },
      },
    },
  },
  plugins: [require("@tailwindcss/forms")],
};
