from pathlib import Path

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static

register = template.Library()


@register.simple_tag
def asset(pfad):
    """Wie {% static %}, aber mit Aenderungszeit in der Adresse.

    Nach einer Aenderung laedt der Browser die Datei dadurch sofort neu. Sonst koennten eine
    alte und eine neue JavaScript-Datei aus dem Cache zusammentreffen.
    """
    datei = finders.find(pfad)
    url = static(pfad)
    return f"{url}?v={int(Path(datei).stat().st_mtime)}" if datei else url
