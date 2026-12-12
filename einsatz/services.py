# einsatz/services.py
from django.core.mail import EmailMessage
from weasyprint import HTML, CSS
from django.contrib.staticfiles import finders

from core.models import MailEmpfaenger
from core.services.nummern import vergib_nummern


def assign_running_number(instance):
    """Vergibt laufende Nummer (year/seq) und Kennung (E-<Jahr>-<Zaehler>) vor dem ersten Speichern."""
    vergib_nummern(instance, "E")


def render_html_to_pdf_bytes(html: str, base_url=None, extra_css_paths: list[str] | None = None) -> bytes:
    stylesheets = []

    # print.css aus dem Static-Finder holen (funktioniert auch in Prod nach collectstatic)
    css_path = finders.find('css/print.css')
    if css_path:
        stylesheets.append(CSS(filename=css_path))

    # optional weitere lokale CSS-Pfade akzeptieren
    if extra_css_paths:
        for p in extra_css_paths:
            if p:
                stylesheets.append(CSS(filename=p))

    return HTML(string=html, base_url=base_url).write_pdf(stylesheets=stylesheets)


def send_mail_with_pdf(subject, body_text, pdf_bytes, filename):
    recipients = list(MailEmpfaenger.objects.filter(aktiv=True).values_list("email", flat=True))
    if not recipients:
        return 0
    msg = EmailMessage(subject=subject, body=body_text, to=recipients)
    msg.attach(filename, pdf_bytes, "application/pdf")
    return msg.send(fail_silently=True)

