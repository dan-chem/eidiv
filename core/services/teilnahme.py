"""Speichert die Teilnehmerliste eines neuen Einsatz- oder Dienstberichts."""
from core.forms import GERAETEHAUS
from core.models import Mitglied


def teilnahmen_speichern(teilnahme_cls, tn_formset, **bericht):
    """bericht: der gespeicherte Bericht als Schluesselwort, z. B. einsatz=e oder dienst=d."""
    angaben = [cd for cd in tn_formset.cleaned_data if cd.get("selected")]
    mitglieder = Mitglied.objects.in_bulk([cd["mitglied_id"] for cd in angaben])
    for cd in angaben:
        mitglied = mitglieder[cd["mitglied_id"]]
        ort = cd.get("fahrzeug") or ""
        teilnahme = teilnahme_cls(
            mitglied=mitglied,
            geraetehaus=ort == GERAETEHAUS,
            fahrzeug_id=int(ort) if ort and ort != GERAETEHAUS else None,
            gruppenfuehrer=cd["gruppenfuehrer"],
            maschinist=cd["maschinist"],
            # AGT-Minuten nur fuer AGT-Mitglieder
            agt_minuten=cd.get("agt_minuten") if mitglied.agt else None,
            **bericht,
        )
        teilnahme.full_clean()
        teilnahme.save()
