# core/views.py
from django.shortcuts import render
from django.http import JsonResponse
from .models import Mitglied
from django.contrib.auth.decorators import login_required
from django.utils import timezone

from .services.statistik import jahresstatistik

@login_required
def index(request):
    from einsatz.models import Einsatz
    from dienst.models import Dienst
    # GET-Parameter (mögliche Jahresfilter)
    e_year = request.GET.get("e_year")
    d_year = request.GET.get("d_year")

    # Übersicht-Jahr: Priorität e_year, dann d_year, sonst aktuelles Jahr
    if e_year and e_year.isdecimal():
        overview_year = int(e_year)
    elif d_year and d_year.isdecimal():
        overview_year = int(d_year)
    else:
        overview_year = timezone.now().year

    # Zähler für das angezeigte Jahr
    einsatz_count = Einsatz.objects.nicht_storniert().filter(year=overview_year).count()
    dienst_count = Dienst.objects.nicht_storniert().filter(year=overview_year).count()

    # Jahres-Tabs für Startseite: verfügbare Jahre je Typ
    einsatz_years_qs = Einsatz.objects.nicht_storniert().order_by("-year").values_list("year", flat=True).distinct()
    einsatz_years = [y for y in einsatz_years_qs if y is not None]
    dienst_years_qs = Dienst.objects.nicht_storniert().order_by("-year").values_list("year", flat=True).distinct()
    dienst_years = [y for y in dienst_years_qs if y is not None]

    # Ggf. per GET-Parameter gefilterte Anzeige (recent lists)

    recent_einsaetze_qs = Einsatz.objects.nicht_storniert().select_related("stichwort").filter(
        start_dt__lte=timezone.now()
    ).order_by("-start_dt", "-year", "-seq")
    recent_dienste_qs = Dienst.objects.nicht_storniert().filter(
        start_dt__lte=timezone.now()
    ).order_by("-start_dt", "-year", "-seq")
    if e_year and e_year.isdecimal():
        recent_einsaetze_qs = recent_einsaetze_qs.filter(year=int(e_year))
    if d_year and d_year.isdecimal():
        recent_dienste_qs = recent_dienste_qs.filter(year=int(d_year))

    recent_einsaetze = recent_einsaetze_qs[:5]
    recent_dienste = recent_dienste_qs[:5]

    return render(request, "index.html", {
        "statistik": jahresstatistik(overview_year),
        "year": timezone.now().year,
        "overview_year": overview_year,
        "einsatz_count": einsatz_count,
        "dienst_count": dienst_count,
        "recent_einsaetze": recent_einsaetze,
        "recent_dienste": recent_dienste,
        "einsatz_years": einsatz_years,
        "dienst_years": dienst_years,
        "e_year": e_year,
        "d_year": d_year,
    })

@login_required
def api_mitglied_agt(request, pk: int):
    """
    Liefert {"agt": true/false} für das Mitglied mit PK.
    Wird genutzt, um das Feld 'AGT (Min)' dynamisch zu aktivieren/deaktivieren.
    """
    try:
        m = Mitglied.objects.get(pk=pk)
        return JsonResponse({"agt": bool(m.agt)})
    except Mitglied.DoesNotExist:
        return JsonResponse({"agt": False})
