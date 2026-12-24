# dienst/views.py
import logging

from django import forms
from django.contrib import messages
from django.db import transaction
from django.db.models import Max
from django.forms import inlineformset_factory, NumberInput, Select, TextInput, CheckboxInput
from django.forms import formset_factory  # neu
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.core.paginator import Paginator
from django.db.models import Q
from django.contrib.auth.decorators import login_required
from django.conf import settings
from weasyprint import HTML, CSS
from django.contrib.staticfiles import finders
from django.http import HttpResponse
from core.utils.files import safe_filename

from core.models import Mitglied                     # neu
from core.forms import (
    TeilnahmeAlleMitgliederBaseFormSet,
    TeilnahmeAlleMitgliederForm,
    formset_hinweise,
    split_datetime_local_field,
    teilnahme_mitglieder,
    teilnahme_zeilen_aus_formset,
)
from core.services.mail import KEINE_EMPFAENGER_HINWEIS, send_mail_with_pdf_to_active

from .services import assign_running_number, render_html_to_pdf_bytes

from .models import (
    Dienst,
    DienstFahrzeug,
    DienstAbrollbehaelter,
    DienstAnhaenger,
    DienstTeilnahme,
)

logger = logging.getLogger(__name__)

common = {"class": "w-full border rounded px-2 py-1"}

# ---------- Helpers ----------

def _build_grouped_rows(forms, members):
    rows = []
    prev = None
    for f, m in zip(forms, members):
        initial = (m.name[:1] or "").upper()
        show_initial = initial != prev
        rows.append({"form": f, "m": m, "initial": initial, "show_initial": show_initial})
        prev = initial
    return rows

# ---------- Forms / Formsets ----------

class DienstForm(forms.ModelForm):
    start_dt = split_datetime_local_field("Beginn")
    ende_dt = split_datetime_local_field("Ende")

    class Meta:
        model = Dienst
        fields = ["titel", "jugenddienst", "start_dt", "ende_dt", "beschreibung"]
        widgets = {
            "titel": forms.TextInput(attrs={"class": "mt-1 w-full border rounded px-3 py-2"}),
            "beschreibung": forms.Textarea(attrs={"class": "mt-1 w-full border rounded px-3 py-2", "rows": 4}),
            "jugenddienst": forms.CheckboxInput(attrs={"class": "h-4 w-4 rounded border-slate-300 text-brand-600"}),
        }

DienstFahrzeugFormSet = inlineformset_factory(
    parent_model=Dienst,
    model=DienstFahrzeug,
    fields=["fahrzeug", "kilometer", "stunden"],
    widgets={
        "fahrzeug": Select(attrs={**common, "data-exclusive-select": "fahrzeug"}),
        "kilometer": NumberInput(attrs={**common, "min": 0}),
        "stunden": NumberInput(attrs={**common, "min": 0, "step": "0.01"}),
    },
    extra=0,
    can_delete=True,
)

DienstAbrollFormSet = inlineformset_factory(
    parent_model=Dienst,
    model=DienstAbrollbehaelter,
    fields=["abrollbehaelter", "erforderlich"],
    widgets={
        "abrollbehaelter": Select(attrs={**common, "data-exclusive-select": "abrollbehaelter"}),
        "erforderlich": CheckboxInput(),
    },
    extra=0,
    can_delete=True,
)

DienstAnhaengerFormSet = inlineformset_factory(
    parent_model=Dienst,
    model=DienstAnhaenger,
    fields=["anhaenger", "kilometer", "stunden"],
    widgets={
        "anhaenger": Select(attrs={**common, "data-exclusive-select": "anhaenger"}),
        "kilometer": NumberInput(attrs={**common, "min": 0}),
        "stunden": NumberInput(attrs={**common, "min": 0, "step": "0.01"}),
    },
    extra=0,
    can_delete=True,
)

# Hinweis: DienstTeilnahmeFormSet wird nicht mehr verwendet (Checkboxliste über alle Mitglieder)
# DienstTeilnahmeFormSet = inlineformset_factory(...)

# ---------- Views ----------

@login_required
def dienst_neu(request):
    TeilnahmeFS = formset_factory(
        TeilnahmeAlleMitgliederForm,
        formset=TeilnahmeAlleMitgliederBaseFormSet,
        extra=0,
    )

    if request.method == "POST":
        d = Dienst()
        form = DienstForm(request.POST, instance=d)
        fv_formset = DienstFahrzeugFormSet(request.POST, instance=d, prefix="fv")
        ab_formset = DienstAbrollFormSet(request.POST, instance=d, prefix="ab")
        an_formset = DienstAnhaengerFormSet(request.POST, instance=d, prefix="an")
        # In der Neuanlage soll das Feld 'erforderlich' bei Abrollbehältern nicht zwingend sein
        for f in ab_formset.forms:
            if 'erforderlich' in f.fields:
                f.fields['erforderlich'].required = False
        tn_formset = TeilnahmeFS(request.POST, prefix="tn")

        if form.is_valid() and fv_formset.is_valid() and ab_formset.is_valid() and an_formset.is_valid() and tn_formset.is_valid():
            with transaction.atomic():
                d = form.save(commit=False)
                d.created_by = request.user
                assign_running_number(d); d.full_clean(); d.save()

                fv_formset.instance = d; fv_formset.save()
                ab_formset.instance = d; ab_formset.save()
                an_formset.instance = d; an_formset.save()

                members = {m.id: m for m in Mitglied.objects.all()}
                existing = {t.mitglied_id: t for t in d.dienstteilnahme_set.all()}
                for cd in tn_formset.cleaned_data:
                    mid = cd["mitglied_id"]
                    selected = bool(cd.get("selected"))
                    funk = cd.get("fahrzeug_funktion") or ""
                    agt_min = cd.get("agt_minuten")
                    is_agt = bool(members.get(mid) and members[mid].agt)

                    if selected:
                        obj = existing.get(mid) or DienstTeilnahme(dienst=d, mitglied_id=mid)
                        obj.fahrzeug_funktion = funk
                        obj.agt_minuten = agt_min if is_agt and agt_min is not None else None
                        obj.full_clean(); obj.save()
                    else:
                        if mid in existing:
                            existing[mid].delete()

            # PDF und Mail nach dem Speichern: Fehler fuehren nur zu einem Warnhinweis,
            # damit der Nutzer nicht erneut speichert und ein Duplikat entsteht.
            try:
                html = render_to_string("dienst/pdf.html", {"obj": d})
                pdf_bytes = render_html_to_pdf_bytes(html, base_url=request.build_absolute_uri("/"))
            except Exception:
                logger.exception("PDF-Erzeugung Dienst %s fehlgeschlagen", d.kennung)
                messages.warning(request, "Dienst gespeichert, aber das PDF konnte nicht erzeugt werden. Es wurde keine E-Mail versendet. Bitte Admin informieren.")
            else:
                try:
                    gesendet = send_mail_with_pdf_to_active(
                        subject="Neue Dienstliste eingegangen",
                        body_text="Automatische Nachricht: Eine neue Dienstliste wurde erfasst.",
                        pdf_bytes=pdf_bytes,
                        filename=f"Dienst_{d.nummer_formatiert}.pdf",
                        fail_silently=False,
                    )
                except Exception:
                    logger.exception("Mailversand Dienst %s fehlgeschlagen", d.kennung)
                    messages.warning(request, "Dienst gespeichert, aber E-Mail-Versand fehlgeschlagen. Bitte Admin informieren.")
                else:
                    if not gesendet:
                        messages.warning(request, KEINE_EMPFAENGER_HINWEIS.format(bericht="Dienst"))
            return redirect(reverse("dienst_detail", args=[d.id]))
        else:
            # Zeilen anhand der abgeschickten mitglied_id zuordnen (aktive oben, JF unten)
            (forms_active, members_active), (forms_jf, members_jf) = teilnahme_zeilen_aus_formset(tn_formset)
            tn_rows_active = _build_grouped_rows(forms_active, members_active)
            tn_rows_jf = _build_grouped_rows(forms_jf, members_jf)
            return render(request, "dienst/form.html", {
                "form": form,
                "fv_formset": fv_formset, "ab_formset": ab_formset, "an_formset": an_formset,
                "tn_formset": tn_formset,
                "tn_rows_active": tn_rows_active,
                "tn_rows_jf": tn_rows_jf,
                "tabellen_hinweise": formset_hinweise(
                    ("Fahrzeuge", fv_formset), ("Anhänger", an_formset), ("Abrollbehälter", ab_formset),
                ),
            }, status=400)
    else:
        d = Dienst()
        form = DienstForm(instance=d)
        fv_formset = DienstFahrzeugFormSet(instance=d, prefix="fv")
        ab_formset = DienstAbrollFormSet(instance=d, prefix="ab")
        an_formset = DienstAnhaengerFormSet(instance=d, prefix="an")
        # Feld 'erforderlich' bei Abrollbehältern in der Neuanlage nicht required
        for f in ab_formset.forms:
            if 'erforderlich' in f.fields:
                f.fields['erforderlich'].required = False

        # Nur aktive Mitglieder; Einsatzabteilung oben, JF unten
        members_active, members_jf = teilnahme_mitglieder()
        members = members_active + members_jf
        initial = [{
            "mitglied_id": m.id, "selected": False, "fahrzeug_funktion": "", "agt_minuten": None
        } for m in members]
        tn_formset = TeilnahmeFS(prefix="tn", initial=initial)

        total_active = len(members_active)
        tn_rows_active = _build_grouped_rows(tn_formset.forms[:total_active], members_active)
        tn_rows_jf = _build_grouped_rows(tn_formset.forms[total_active:], members_jf)

    return render(request, "dienst/form.html", {
        "form": form,
        "fv_formset": fv_formset, "ab_formset": ab_formset, "an_formset": an_formset,
        "tn_formset": tn_formset,
        "tn_rows_active": tn_rows_active,
        "tn_rows_jf": tn_rows_jf,
    })

@login_required
def dienst_detail(request, pk: int):
    obj = get_object_or_404(
        Dienst.objects.nicht_storniert().prefetch_related(
            "dienstfahrzeug_set__fahrzeug",
            "dienstanhaenger_set__anhaenger",
            "dienstabrollbehaelter_set__abrollbehaelter",
            "dienstteilnahme_set__mitglied",
        ),
        pk=pk,
    )
    return render(request, "dienst/detail.html", {"obj": obj})

@login_required
def dienst_pdf(request, pk: int):
    obj = get_object_or_404(Dienst.objects.nicht_storniert(), pk=pk)
    html = render_to_string("dienst/pdf.html", {"obj": obj})
    pdf_bytes = render_html_to_pdf_bytes(html, base_url=request.build_absolute_uri("/"))
    resp = HttpResponse(pdf_bytes, content_type="application/pdf")
    safe_name = safe_filename(f"Dienst_{obj.nummer_formatiert}.pdf")  # <-- safe
    resp["Content-Disposition"] = f'attachment; filename="{safe_name}"'
    return resp

@login_required
def dienst_liste(request):
    q = request.GET.get("q", "").strip()
    year = request.GET.get("year", "").strip()
    art = request.GET.get("art", "").strip()
    qs = Dienst.objects.nicht_storniert().order_by("-year", "-seq")
    years_qs = Dienst.objects.nicht_storniert().order_by("-year").values_list("year", flat=True).distinct()
    years = [y for y in years_qs if y is not None]
    if year.isdecimal():
        qs = qs.filter(year=int(year))
    if art == "jugend":
        qs = qs.filter(jugenddienst=True)
    elif art == "aktive":
        qs = qs.filter(jugenddienst=False)
    else:
        art = ""
    if q:
        qs = qs.filter(Q(titel__icontains=q) | Q(kennung__icontains=q))

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(request, "dienst/list.html", {
        "page_obj": page_obj, "q": q, "year": year, "art": art,
        "years": years,
    })

# ---------- HTMX Add-Row ----------

@login_required
def htmx_add_fahrzeug(request):
    d = Dienst()
    fs = DienstFahrzeugFormSet(instance=d, prefix="fv")
    try:
        idx = int(request.GET.get("fv-TOTAL_FORMS") or fs.total_form_count())
    except (ValueError, TypeError):
        idx = fs.total_form_count()
    form = fs._construct_form(idx)
    return render(request, "dienst/_fahrzeug_row.html", {
        "form": form,
        "prefix": "fv",
        "new_total": idx + 1,
    })

@login_required
def htmx_add_abroll(request):
    d = Dienst()
    fs = DienstAbrollFormSet(instance=d, prefix="ab")
    try:
        idx = int(request.GET.get("ab-TOTAL_FORMS") or fs.total_form_count())
    except (ValueError, TypeError):
        idx = fs.total_form_count()
    form = fs._construct_form(idx)
    return render(request, "dienst/_abroll_row.html", {
        "form": form,
        "prefix": "ab",
        "new_total": idx + 1,
    })

@login_required
def htmx_add_anhaenger(request):
    d = Dienst()
    fs = DienstAnhaengerFormSet(instance=d, prefix="an")
    try:
        idx = int(request.GET.get("an-TOTAL_FORMS") or fs.total_form_count())
    except (ValueError, TypeError):
        idx = fs.total_form_count()
    form = fs._construct_form(idx)
    return render(request, "dienst/_anhaenger_row.html", {
        "form": form,
        "prefix": "an",
        "new_total": idx + 1,
    })
