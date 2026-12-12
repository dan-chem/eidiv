# dienst/services.py
from django.contrib.staticfiles import finders
from weasyprint import HTML, CSS

from core.services.nummern import vergib_nummern


def assign_running_number(instance):
    """Vergibt laufende Nummer (year/seq) und Kennung (D-<Jahr>-<Zaehler>) vor dem ersten Speichern."""
    vergib_nummern(instance, "D")


def render_html_to_pdf_bytes(html: str, base_url=None, extra_css_paths: list[str] | None = None) -> bytes:
    stylesheets = []
    css_path = finders.find('css/print.css')
    if css_path:
        stylesheets.append(CSS(filename=css_path))
    if extra_css_paths:
        for p in extra_css_paths:
            if p:
                stylesheets.append(CSS(filename=p))
    return HTML(string=html, base_url=base_url).write_pdf(stylesheets=stylesheets or None)
