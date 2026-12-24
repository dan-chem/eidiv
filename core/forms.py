from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.forms import BaseFormSet

from .models import Mitglied


def teilnahme_mitglieder():
    """Mitglieder für eine neue Teilnehmerliste: nur aktive, Einsatzabteilung vor Jugendfeuerwehr."""
    mitglieder = list(Mitglied.objects.filter(aktiv=True).order_by("name", "vorname"))
    return (
        [m for m in mitglieder if not m.jugendfeuerwehr],
        [m for m in mitglieder if m.jugendfeuerwehr],
    )


def teilnahme_zeilen_aus_formset(tn_formset):
    """Ordnet nach einem Formularfehler jedem abgeschickten Formular sein Mitglied zu.

    Grundlage ist die mitgeschickte mitglied_id, nicht eine neue Abfrage der Mitgliederliste:
    Wurde inzwischen jemand deaktiviert oder angelegt, passen Formulare und Namen trotzdem.
    Rückgabe: ((formulare_aktive, mitglieder_aktive), (formulare_jf, mitglieder_jf)).
    """
    ids = []
    for form in tn_formset.forms:
        try:
            ids.append(int(form["mitglied_id"].value()))
        except (TypeError, ValueError):
            ids.append(None)
    nach_id = Mitglied.objects.in_bulk([i for i in ids if i is not None])
    aktive, jf = ([], []), ([], [])
    for form, mid in zip(tn_formset.forms, ids):
        m = nach_id.get(mid)
        if m is None:
            continue
        ziel = jf if m.jugendfeuerwehr else aktive
        ziel[0].append(form)
        ziel[1].append(m)
    return aktive, jf


def formset_hinweise(*bereiche):
    """Fehler der Tabellen als Klartext fuer den Hinweiskasten ueber dem Formular.

    bereiche: Paare (Bezeichnung, Formset). Noetig, weil Tabellen in ausgeblendeten Abschnitten
    liegen koennen und Fehler wie doppelte Fahrzeuge zu keiner einzelnen Zeile gehoeren.
    """
    hinweise = []
    for bezeichnung, fs in bereiche:
        # Geloeschte Zeilen sind im Formular ausgeblendet und zaehlen deshalb nicht mit
        sichtbar = [f for f in fs.forms if not getattr(f, "cleaned_data", {}).get("DELETE")]
        for nr, form in enumerate(sichtbar, start=1):
            for feld, fehler in form.errors.items():
                ort = f"{bezeichnung}, Zeile {nr}"
                if feld in form.fields:
                    ort += f" – {form[feld].label}"
                hinweise += [f"{ort}: {text}" for text in fehler]
        hinweise += [f"{bezeichnung}: {text}" for text in fs.non_form_errors()]
    return hinweise


def teilnahme_hinweise(zeilen):
    """Fehler der Teilnehmerliste mit Namen; zeilen wie aus _build_grouped_rows."""
    return [
        f"{zeile['m']}: {text}"
        for zeile in zeilen
        for fehler in zeile["form"].errors.values()
        for text in fehler
    ]


class CompatibleSplitDateTimeWidget(forms.SplitDateTimeWidget):
    def value_from_datadict(self, data, files, name):
        values = super().value_from_datadict(data, files, name)
        if any(values):
            return values

        combined_value = data.get(name)
        if combined_value and "T" in combined_value:
            return combined_value.split("T", 1)
        return values


def split_datetime_local_field(label=None) -> forms.SplitDateTimeField:
    return forms.SplitDateTimeField(
        label=label,
        widget=CompatibleSplitDateTimeWidget(
            date_format="%Y-%m-%d",
            time_format="%H:%M",
            date_attrs={
                "type": "date",
                "class": "mt-1 border rounded px-3 py-2 mr-2",
            },
            time_attrs={
                "type": "time",
                "class": "mt-1 border rounded px-3 py-2",
                "step": "60",
            },
        ),
        input_date_formats=["%Y-%m-%d"],
        input_time_formats=["%H:%M", "%H:%M:%S"],
    )


class StyledAuthenticationForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        css = "mt-1 w-full border rounded px-3 py-2"
        self.fields["username"].widget.attrs.update({
            "class": css,
            "placeholder": "Benutzername",
        })
        self.fields["password"].widget.attrs.update({
            "class": css,
            "placeholder": "Passwort",
        })

# Auswahlwert neben den Fahrzeug-IDs
GERAETEHAUS = "geraetehaus"


class FahrzeugSelect(forms.Select):
    """Fahrzeugauswahl, die den Funkrufnamen für die Teilnehmerliste mitgibt (static/js/teilnahme.js)."""

    def create_option(self, name, value, *args, **kwargs):
        option = super().create_option(name, value, *args, **kwargs)
        fahrzeug = getattr(value, "instance", None)
        if fahrzeug is not None:
            option["attrs"]["data-funkrufname"] = fahrzeug.funkrufname
        return option


def gewaehlte_fahrzeuge(fahrzeug_formset):
    """Fahrzeuge aus dem abgeschickten Abschnitt "Fahrzeuge", ohne gelöschte Zeilen und Dubletten."""
    fahrzeug_formset.is_valid()
    angaben = [getattr(f, "cleaned_data", {}) for f in fahrzeug_formset.forms]
    return list(dict.fromkeys(cd["fahrzeug"] for cd in angaben if cd.get("fahrzeug") and not cd.get("DELETE")))


class TeilnahmeAlleMitgliederForm(forms.Form):
    mitglied_id = forms.IntegerField(widget=forms.HiddenInput)
    selected = forms.BooleanField(required=False, label="nimmt teil")
    fahrzeug = forms.ChoiceField(
        required=False,
        error_messages={"invalid_choice": "Dieses Fahrzeug ist oben unter „Fahrzeuge“ nicht ausgewählt."},
        widget=forms.Select(attrs={"class": "w-full border rounded px-2 py-1", "data-teilnahme-fahrzeug": ""}),
    )
    gruppenfuehrer = forms.BooleanField(required=False, label="Gruppenführer")
    maschinist = forms.BooleanField(required=False, label="Maschinist")
    agt_minuten = forms.IntegerField(
        required=False, min_value=0,
        # border-gray-200: gleicher heller Rahmen wie die Fahrzeugauswahl (Zahlenfelder sind sonst dunkler)
        widget=forms.NumberInput(attrs={"class": "w-full border border-gray-200 rounded px-2 py-1"}),
    )

    def __init__(self, *args, fahrzeuge=(), **kwargs):
        """fahrzeuge: die im Abschnitt "Fahrzeuge" gewählten Fahrzeuge; nur sie sind auswählbar."""
        super().__init__(*args, **kwargs)
        self.fields["fahrzeug"].choices = [("", "—"), (GERAETEHAUS, "Gerätehaus")] + [
            (str(f.pk), f.funkrufname) for f in fahrzeuge
        ]


class TeilnahmeAlleMitgliederBaseFormSet(BaseFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return

        member_ids = [form.cleaned_data["mitglied_id"] for form in self.forms]
        if len(member_ids) != len(set(member_ids)):
            raise forms.ValidationError("Mitglieder dürfen nicht mehrfach ausgewählt werden.")

        valid_ids = set(
            Mitglied.objects.filter(pk__in=member_ids).values_list("pk", flat=True)
        )
        if valid_ids != set(member_ids):
            raise forms.ValidationError(
                "Die Teilnehmerliste enthält ein nicht mehr verfügbares Mitglied. Bitte Seite neu laden."
            )
