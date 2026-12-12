"""
Nummernvergabe fuer Einsatz- und Dienstberichte.

Jeder Bericht hat zwei Nummern:
- die sichtbare laufende Nummer (seq/year, angezeigt als 007/2026). Sie zaehlt die
  nicht stornierten Berichte eines Jahres. Wird der neueste Bericht storniert oder
  geloescht, bekommt der naechste Bericht dieselbe Nummer.
- die Kennung (z. B. E-2026-0012). Sie kommt aus einem Zaehler, der nie
  zurueckgesetzt wird, und ordnet ein PDF eindeutig einem Datensatz zu.
"""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Max
from django.utils import timezone

from core.models import Nummernzaehler


def jahr_von(dt) -> int:
    """Kalenderjahr eines Zeitpunkts in der lokalen Zeitzone (nicht in UTC)."""
    if dt is None:
        return timezone.localdate().year
    if timezone.is_aware(dt):
        dt = timezone.localtime(dt)
    return dt.year


def formatiere_kennung(typ: str, year: int, wert: int) -> str:
    return f"{typ}-{year}-{wert:04d}"


def naechste_laufnummer(model_cls, year: int) -> int:
    max_seq = (
        model_cls.objects.filter(year=year, storniert=False)
        .aggregate(m=Max("seq"))["m"]
        or 0
    )
    return max_seq + 1


def vergib_nummern(instance, typ: str) -> None:
    """
    Setzt year, seq und kennung an einem noch nicht gespeicherten Bericht.
    Muss vor dem ersten save() aufgerufen werden. Die Sperre gegen gleichzeitige
    Vergabe liefert SQLite ueber transaction_mode=IMMEDIATE (siehe settings.py).
    """
    if instance.pk or (instance.year and instance.seq and instance.kennung):
        return
    model_cls = type(instance)
    year = jahr_von(instance.start_dt)
    with transaction.atomic():
        zaehler, _ = Nummernzaehler.objects.get_or_create(typ=typ, year=year)
        Nummernzaehler.objects.filter(pk=zaehler.pk).update(wert=F("wert") + 1)
        zaehler.refresh_from_db(fields=["wert"])

        instance.year = year
        instance.seq = naechste_laufnummer(model_cls, year)
        instance.kennung = formatiere_kennung(typ, year, zaehler.wert)


def pruefe_jahr_unveraendert(instance) -> None:
    """Das Datum eines gespeicherten Berichts darf nur innerhalb seines Jahres geaendert werden."""
    if instance.pk and instance.year and instance.start_dt:
        if jahr_von(instance.start_dt) != instance.year:
            raise ValidationError({
                "start_dt": (
                    f"Der Beginn muss im Jahr {instance.year} liegen. Die Nummer "
                    f"{instance.nummer_formatiert} gehört zu diesem Jahr und kann "
                    "nachträglich nicht in ein anderes Jahr verschoben werden."
                )
            })


def stornieren(instance) -> None:
    if instance.storniert:
        return
    instance.storniert = True
    instance.storniert_am = timezone.now()
    instance.save(update_fields=["storniert", "storniert_am"])


def stornierung_aufheben(instance) -> None:
    """
    Hebt eine Stornierung auf, solange die sichtbare Nummer noch frei ist.
    Wurde sie inzwischen an einen anderen Bericht vergeben, wird ValidationError ausgeloest.
    """
    if not instance.storniert:
        return
    model_cls = type(instance)
    with transaction.atomic():
        belegt = (
            model_cls.objects.filter(year=instance.year, seq=instance.seq, storniert=False)
            .exclude(pk=instance.pk)
            .first()
        )
        if belegt:
            raise ValidationError(
                f"Die Nummer {instance.nummer_formatiert} ist inzwischen an "
                f"{belegt.kennung} vergeben. Die Stornierung von {instance.kennung} "
                "kann deshalb nicht aufgehoben werden."
            )
        instance.storniert = False
        instance.storniert_am = None
        instance.save(update_fields=["storniert", "storniert_am"])
