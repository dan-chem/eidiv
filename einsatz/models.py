from django.db import models
from django.db.models import Sum, Q

# Create your models here.
# einsatz/models.py
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from core.models import (
    Mitglied, Fahrzeug, Abrollbehaelter, Anhaenger, Zusatzstelle, Einsatzmittel,
    MeldendeStelle, Brandumfang, Brandausbreitung, Brandgut, Brandobjekt,
    Loeschwasserentnahmestelle, Schadensereignis, PersonenrettungTyp,
    Sicherheitswache, Fehlalarm, Sonstige, Ortsfeuerwehr, Einsatzstichwort,
    BerichtQuerySet, TeilnahmeStatus,
)
from core.services.nummern import pruefe_jahr_unveraendert

class Einsatz(models.Model):
    year = models.PositiveIntegerField(editable=False)
    seq = models.PositiveIntegerField(editable=False)
    # Darstellung 001/2025 via property
    # Eindeutige Kennung (E-2026-0012), wird nie wiederverwendet
    kennung = models.CharField(max_length=16, unique=True, editable=False)
    storniert = models.BooleanField(default=False, editable=False)
    storniert_am = models.DateTimeField(null=True, blank=True, editable=False)

    stichwort = models.ForeignKey(Einsatzstichwort, on_delete=models.PROTECT)
    start_dt = models.DateTimeField(verbose_name="Beginn")
    ende_dt = models.DateTimeField(verbose_name="Ende")

    einsatzleiter = models.ForeignKey(Mitglied, on_delete=models.SET_NULL, null=True, blank=True)
    einsatzleiter_text = models.CharField(max_length=120, blank=True)

    meldende_stelle = models.ForeignKey(MeldendeStelle, on_delete=models.SET_NULL, null=True, blank=True)

    # Einsatzort
    objektname = models.CharField(max_length=120, blank=True)
    strasse_hausnr = models.CharField(max_length=120, blank=True)
    plz_ort = models.CharField(max_length=120, blank=True)
    einsatzgemeinde = models.CharField(max_length=120, blank=True)
    landkreis = models.CharField(max_length=120, default="Mühldorf am Inn")

    # Brand
    brandumfang = models.ForeignKey(Brandumfang, on_delete=models.SET_NULL, null=True, blank=True)
    brandausbreitung = models.ForeignKey(Brandausbreitung, on_delete=models.SET_NULL, null=True, blank=True)
    brandgut = models.ForeignKey(Brandgut, on_delete=models.SET_NULL, null=True, blank=True)
    brandobjekt = models.ForeignKey(Brandobjekt, on_delete=models.SET_NULL, null=True, blank=True)

    # THL
    schadensereignis = models.ForeignKey(Schadensereignis, on_delete=models.SET_NULL, null=True, blank=True)
    personenrettung_typ = models.ForeignKey(PersonenrettungTyp, on_delete=models.SET_NULL, null=True, blank=True)
    personenrettung_anzahl = models.PositiveIntegerField(null=True, blank=True)
    sicherheitswache = models.ForeignKey(Sicherheitswache, on_delete=models.SET_NULL, null=True, blank=True)
    fehlalarm = models.ForeignKey(Fehlalarm, on_delete=models.SET_NULL, null=True, blank=True)
    sonstige = models.ForeignKey(Sonstige, on_delete=models.SET_NULL, null=True, blank=True)

    # Freitext
    einsatzmassnahmen = models.TextField(blank=True, verbose_name="Einsatzmaßnahmen / Verwendetes Material")

    # Throughs:
    fahrzeuge = models.ManyToManyField(Fahrzeug, through="EinsatzFahrzeug", blank=True)
    abrollbehaelter = models.ManyToManyField(Abrollbehaelter, through="EinsatzAbrollbehaelter", blank=True)
    anhaenger = models.ManyToManyField(Anhaenger, through="EinsatzAnhaenger", blank=True)
    ortsfeuerwehren = models.ManyToManyField(Ortsfeuerwehr, through="EinsatzOrtsfeuerwehr", blank=True)
    zusatzstellen = models.ManyToManyField(Zusatzstelle, through="EinsatzZusatzstelle", blank=True)
    einsatzmittel = models.ManyToManyField(Einsatzmittel, through="EinsatzEinsatzmittel", blank=True)
    teilnahmen = models.ManyToManyField(Mitglied, through="EinsatzTeilnahme", related_name="einsatz_teilnahmen", blank=True)

    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Angelegt am")
    # Nur im Admin sichtbar; bei Berichten vor Einfuehrung des Felds leer
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        editable=False, related_name="+", verbose_name="Angelegt von",
    )

    objects = BerichtQuerySet.as_manager()

    class Meta:
        constraints = [
            # Stornierte Berichte geben ihre sichtbare Nummer frei
            models.UniqueConstraint(
                fields=["year", "seq"], condition=Q(storniert=False), name="unique_einsatz_year_seq"
            ),
        ]
        ordering = ["-year", "-seq"]

    def __str__(self):
        return f"Einsatz {self.nummer_formatiert}"

    @property
    def nummer_formatiert(self):
        if self.seq is None or self.year is None:
            return "—"  # noch nicht vergeben (z. B. Admin-Formular "Hinzufügen")
        return f"{self.seq:03d}/{self.year}"

    # Welche Abschnitte zur Kategorie gehoeren (wie static/js/einsatz-form.js). Angaben aus dem
    # anderen Abschnitt bleiben gespeichert, erscheinen aber nicht im PDF.
    @property
    def zeigt_brand(self):
        return self.stichwort.kategorie == Einsatzstichwort.KAT_BRAND

    @property
    def zeigt_thl(self):
        return self.stichwort.kategorie in (Einsatzstichwort.KAT_THL, Einsatzstichwort.KAT_ABC)

    @property
    def dauer_minuten(self):
        if self.start_dt and self.ende_dt:
            delta = self.ende_dt - self.start_dt
            return max(int(delta.total_seconds() // 60), 0)
        return 0

    @property
    def dauer_stunden(self):
        return round(self.dauer_minuten / 60.0, 2)

    def clean(self):
        pruefe_jahr_unveraendert(self)
        if self.start_dt and self.ende_dt and self.start_dt >= self.ende_dt:
            raise ValidationError("Einsatzende muss nach Einsatzbeginn liegen.")
        if not (self.einsatzleiter or self.einsatzleiter_text):
            raise ValidationError("Bitte Einsatzleiter (Mitglied) oder Einsatzleiter (Text) angeben.")
        if self.personenrettung_anzahl is not None and self.personenrettung_anzahl < 0:
            raise ValidationError("Personenrettung: Anzahl darf nicht negativ sein.")
    
    @property
    def teilnehmer_anzahl(self):
        return self.einsatzteilnahme_set.count()

    @property
    def teilnehmer_hauptamtlich(self):
        return self.einsatzteilnahme_set.filter(hauptamtlich=True).count()

    @property
    def teilnehmer_ehrenamtlich(self):
        return self.teilnehmer_anzahl - self.teilnehmer_hauptamtlich

    @property
    def gesamtstunden(self):
        # einfache Metrik: Dauer in Stunden x Teilnehmeranzahl
        return round(self.dauer_stunden * self.teilnehmer_anzahl, 2)

    @property
    def summe_kilometer(self):
        ef_km = self.einsatzfahrzeug_set.aggregate(s=Sum("kilometer"))["s"] or 0
        ea_km = self.einsatzanhaenger_set.aggregate(s=Sum("kilometer"))["s"] or 0
        return (ef_km or 0) + (ea_km or 0)

    @property
    def summe_fahrzeugstunden(self):
        ef_st = self.einsatzfahrzeug_set.aggregate(s=Sum("stunden"))["s"] or 0
        ea_st = self.einsatzanhaenger_set.aggregate(s=Sum("stunden"))["s"] or 0
        # Decimal -> float für Anzeige ok
        return float(ef_st or 0) + float(ea_st or 0)

class EinsatzPerson(models.Model):
    TYP_CHOICES = [
        ("geschaedigter", "Geschädigter"),
        ("kostentraeger", "Kostenträger"),
        ("eigentuerer", "Eigentümer"),
        ("verursacher", "Verursacher"),
    ]
    einsatz = models.OneToOneField(Einsatz, on_delete=models.CASCADE, related_name="person")
    typ = models.CharField(max_length=20, choices=TYP_CHOICES, blank=True)
    name_vorname = models.CharField(max_length=120, blank=True)
    strasse_hausnr = models.CharField(max_length=120, blank=True)
    plz_ort = models.CharField(max_length=120, blank=True)
    telefon = models.CharField(max_length=60, blank=True)
    kfz_kennz = models.CharField(max_length=30, blank=True)
    kostenbefreit = models.BooleanField(default=False)
    begruendung = models.CharField(max_length=180, blank=True)

class EinsatzLoeschwasser(models.Model):
    einsatz = models.ForeignKey(Einsatz, on_delete=models.CASCADE, related_name="loeschwasser")
    entnahmestelle = models.ForeignKey(Loeschwasserentnahmestelle, on_delete=models.PROTECT)
    menge = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True, help_text="z. B. m³")

class EinsatzFahrzeug(models.Model):
    einsatz = models.ForeignKey(Einsatz, on_delete=models.CASCADE)
    fahrzeug = models.ForeignKey(Fahrzeug, on_delete=models.PROTECT)
    kilometer = models.PositiveIntegerField(null=True, blank=True)
    stunden = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    erforderlich = models.BooleanField(default=False)

    class Meta:
        unique_together = [("einsatz", "fahrzeug")]

class EinsatzAbrollbehaelter(models.Model):
    einsatz = models.ForeignKey(Einsatz, on_delete=models.CASCADE)
    abrollbehaelter = models.ForeignKey(Abrollbehaelter, on_delete=models.PROTECT)
    erforderlich = models.BooleanField(default=False)

    class Meta:
        unique_together = [("einsatz", "abrollbehaelter")]

class EinsatzAnhaenger(models.Model):
    einsatz = models.ForeignKey(Einsatz, on_delete=models.CASCADE)
    anhaenger = models.ForeignKey(Anhaenger, on_delete=models.PROTECT)
    kilometer = models.PositiveIntegerField(null=True, blank=True)
    stunden = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    erforderlich = models.BooleanField(default=False)

    class Meta:
        unique_together = [("einsatz", "anhaenger")]

class EinsatzOrtsfeuerwehr(models.Model):
    einsatz = models.ForeignKey(Einsatz, on_delete=models.CASCADE)
    ortsfeuerwehr = models.ForeignKey(Ortsfeuerwehr, on_delete=models.PROTECT)
    erforderlich = models.BooleanField(default=False)

    class Meta:
        unique_together = [("einsatz", "ortsfeuerwehr")]

class EinsatzZusatzstelle(models.Model):
    einsatz = models.ForeignKey(Einsatz, on_delete=models.CASCADE)
    zusatzstelle = models.ForeignKey(Zusatzstelle, on_delete=models.PROTECT)

    class Meta:
        unique_together = [("einsatz", "zusatzstelle")]

class EinsatzEinsatzmittel(models.Model):
    einsatz = models.ForeignKey(Einsatz, on_delete=models.CASCADE)
    einsatzmittel = models.ForeignKey(Einsatzmittel, on_delete=models.PROTECT)
    anzahl = models.PositiveIntegerField()

    class Meta:
        unique_together = [("einsatz", "einsatzmittel")]

class EinsatzTeilnahme(TeilnahmeStatus):
    einsatz = models.ForeignKey(Einsatz, on_delete=models.CASCADE)
    mitglied = models.ForeignKey(Mitglied, on_delete=models.PROTECT)
    # Freitext aus Berichten vor v1.5; neue Berichte nutzen fahrzeug/geraetehaus/gruppenfuehrer/maschinist
    fahrzeug_funktion = models.CharField(max_length=80, blank=True, verbose_name="Fahrzeug/Funktion (Freitext, alt)")
    agt_minuten = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        unique_together = [("einsatz", "mitglied")]
        ordering = ["mitglied__name", "mitglied__vorname"]
