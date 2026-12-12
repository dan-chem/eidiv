from django.db import migrations, models
from django.db.models import Max, Q


def kennungen_vergeben(apps, schema_editor):
    """Bestehende Berichte erhalten die Kennung E-<Jahr>-<seq>; der Zaehler startet beim hoechsten seq."""
    Bericht = apps.get_model("einsatz", "Einsatz")
    Nummernzaehler = apps.get_model("core", "Nummernzaehler")
    for obj in Bericht.objects.all().order_by("year", "seq"):
        obj.kennung = f"E-{obj.year}-{obj.seq:04d}"
        obj.save(update_fields=["kennung"])
    for row in Bericht.objects.values("year").annotate(m=Max("seq")):
        z, _ = Nummernzaehler.objects.get_or_create(typ="E", year=row["year"])
        if z.wert < row["m"]:
            z.wert = row["m"]
            z.save(update_fields=["wert"])


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0004_nummernzaehler"),
        ("einsatz", "0002_alter_einsatzteilnahme_options"),
    ]

    operations = [
        migrations.RemoveConstraint(model_name="einsatz", name="unique_einsatz_year_seq"),
        migrations.AddField(
            model_name="einsatz",
            name="storniert",
            field=models.BooleanField(default=False, editable=False),
        ),
        migrations.AddField(
            model_name="einsatz",
            name="storniert_am",
            field=models.DateTimeField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="einsatz",
            name="kennung",
            field=models.CharField(editable=False, max_length=16, null=True),
        ),
        migrations.RunPython(kennungen_vergeben, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="einsatz",
            name="kennung",
            field=models.CharField(editable=False, max_length=16, unique=True),
        ),
        migrations.AddConstraint(
            model_name="einsatz",
            constraint=models.UniqueConstraint(
                condition=Q(storniert=False), fields=("year", "seq"), name="unique_einsatz_year_seq"
            ),
        ),
    ]
