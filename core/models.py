# core/models.py
from django.core.exceptions import ValidationError
from django.db import models

class Mitglied(models.Model):
    name = models.CharField(max_length=80)
    vorname = models.CharField(max_length=80)
    agt = models.BooleanField(default=False, verbose_name="Atemschutzgeräteträger")
    hauptamtlich = models.BooleanField(default=False)
    kommandant = models.BooleanField(default=False)
    stv_kommandant = models.BooleanField(default=False)
    jugendfeuerwehr = models.BooleanField(default=False, verbose_name="Jugendfeuerwehr")
    aktiv = models.BooleanField(
        default=True, verbose_name="Aktiv",
        help_text="Ausgeschiedene Mitglieder deaktivieren: Sie erscheinen nicht mehr in neuen "
                  "Einsatz- und Dienstlisten, bleiben in bestehenden Listen aber erhalten.",
    )

    class Meta:
        ordering = ["name", "vorname"]

    def __str__(self):
        return f"{self.name}, {self.vorname}"

class Fahrzeug(models.Model):
    typ = models.CharField(max_length=80)
    funkrufname = models.CharField(max_length=80)
    kennzeichen = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ["funkrufname", "typ"]

    def __str__(self):
        return f"{self.funkrufname} ({self.typ})"

class Abrollbehaelter(models.Model):
    typ = models.CharField(max_length=80)

    def __str__(self):
        return self.typ

class Anhaenger(models.Model):
    typ = models.CharField(max_length=80)
    kennzeichen = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return f"{self.typ}"

class Zusatzstelle(models.Model):
    typ = models.CharField(max_length=120)

    def __str__(self):
        return self.typ

class Einsatzmittel(models.Model):
    typ = models.CharField(max_length=120)

    def __str__(self):
        return self.typ

class MeldendeStelle(models.Model):
    name = models.CharField(max_length=120)

    def __str__(self):
        return self.name

class Brandumfang(models.Model):
    typ = models.CharField(max_length=120)
    def __str__(self): return self.typ

class Brandausbreitung(models.Model):
    typ = models.CharField(max_length=120)
    def __str__(self): return self.typ

class Brandgut(models.Model):
    typ = models.CharField(max_length=120)
    def __str__(self): return self.typ

class Brandobjekt(models.Model):
    typ = models.CharField(max_length=120)
    def __str__(self): return self.typ

class Loeschwasserentnahmestelle(models.Model):
    typ = models.CharField(max_length=120)
    def __str__(self): return self.typ

class Schadensereignis(models.Model):
    typ = models.CharField(max_length=120)
    def __str__(self): return self.typ

class PersonenrettungTyp(models.Model):
    typ = models.CharField(max_length=120)
    def __str__(self): return self.typ

class Sicherheitswache(models.Model):
    typ = models.CharField(max_length=120)
    def __str__(self): return self.typ

class Fehlalarm(models.Model):
    typ = models.CharField(max_length=120)
    def __str__(self): return self.typ

class Sonstige(models.Model):
    typ = models.CharField(max_length=120)
    def __str__(self): return self.typ

class Ortsfeuerwehr(models.Model):
    typ = models.CharField(max_length=120)
    def __str__(self): return self.typ

class Einsatzstichwort(models.Model):
    KAT_BRAND = "brand"
    KAT_THL = "thl"
    KAT_SONST = "sonstig"
    KAT_ABC = "abc"
    KAT_INFO = "info"
    KATEGORIE_CHOICES = [
        (KAT_BRAND, "Brand"),
        (KAT_THL, "Technische Hilfeleistung"),
        (KAT_ABC, "ABC-Einsatz"),
        (KAT_INFO, "Infoeinsatz"),
        (KAT_SONST, "Sonstige"),
    ]
    code = models.CharField(max_length=40, blank=True)
    bezeichnung = models.CharField(max_length=120)
    aktiv = models.BooleanField(default=True)
    kategorie = models.CharField(max_length=16, choices=KATEGORIE_CHOICES, default=KAT_SONST)

    class Meta:
        ordering = ["bezeichnung"]

    def __str__(self):
        return f"{self.code + ' - ' if self.code else ''}{self.bezeichnung}"

class MailEmpfaenger(models.Model):
    email = models.EmailField(unique=True)
    aktiv = models.BooleanField(default=True)

    def __str__(self):
        return self.email


class Nummernzaehler(models.Model):
    """
    Zaehler fuer die eindeutige Kennung (z. B. E-2026-0012) je Berichtstyp und Jahr.
    Wird nur hochgezaehlt, nie zurueckgesetzt: Kennungen geloeschter oder
    stornierter Berichte werden dadurch nie erneut vergeben.
    """
    typ = models.CharField(max_length=1)  # "E" = Einsatz, "D" = Dienst
    year = models.PositiveIntegerField()
    wert = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "Nummernzähler"
        verbose_name_plural = "Nummernzähler"
        constraints = [models.UniqueConstraint(fields=["typ", "year"], name="unique_nummernzaehler_typ_year")]

    def __str__(self):
        return f"{self.typ}-{self.year}: {self.wert}"


class BerichtQuerySet(models.QuerySet):
    """Gemeinsamer QuerySet fuer Einsatz und Dienst."""

    def nicht_storniert(self):
        return self.filter(storniert=False)


class TeilnahmeStatus(models.Model):
    """
    Status des Mitglieds zum Zeitpunkt der Teilnahme (gemeinsame Basis der Teilnahme-Modelle).

    Wird beim Anlegen vom Mitglied kopiert und danach nicht mehr veraendert, damit bestehende
    Berichte gleich bleiben, wenn jemand z. B. von der Jugendfeuerwehr zu den Aktiven wechselt.
    Nur wenn in einer Zeile ein anderes Mitglied eingetragen wird, wird der Status neu kopiert.
    """
    STATUS_FELDER = ("agt", "hauptamtlich", "jugendfeuerwehr")

    agt = models.BooleanField(default=False, editable=False, verbose_name="Atemschutzgeräteträger")
    hauptamtlich = models.BooleanField(default=False, editable=False)
    jugendfeuerwehr = models.BooleanField(default=False, editable=False, verbose_name="Jugendfeuerwehr")

    class Meta:
        abstract = True

    def uebernehme_status(self):
        if self.mitglied_id is None:
            return
        if not self._state.adding:
            unveraendert = type(self).objects.filter(pk=self.pk, mitglied_id=self.mitglied_id).exists()
            if unveraendert:
                return
        for feld in self.STATUS_FELDER:
            setattr(self, feld, getattr(self.mitglied, feld))

    def clean(self):
        super().clean()
        self.uebernehme_status()
        if self.agt_minuten is not None and self.agt_minuten < 0:
            raise ValidationError("AGT-Minuten dürfen nicht negativ sein.")
        if self.agt_minuten is not None and self.mitglied_id and not self.agt:
            raise ValidationError("AGT-Minuten nur für AGT-Mitglieder erlaubt.")

    def save(self, *args, **kwargs):
        self.uebernehme_status()
        super().save(*args, **kwargs)
