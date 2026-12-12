from django.db import migrations, models
from django.db.models import Max, Q


def kennungen_vergeben(apps, schema_editor):
    """Bestehende Berichte erhalten die Kennung D-<Jahr>-<seq>; der Zaehler startet beim hoechsten seq."""
    Bericht = apps.get_model("dienst", "Dienst")
    Nummernzaehler = apps.get_model("core", "Nummernzaehler")
    for obj in Bericht.objects.all().order_by("year", "seq"):
        obj.kennung = f"D-{obj.year}-{obj.seq:04d}"
        obj.save(update_fields=["kennung"])
    for row in Bericht.objects.values("year").annotate(m=Max("seq")):
        z, _ = Nummernzaehler.objects.get_or_create(typ="D", year=row["year"])
        if z.wert < row["m"]:
            z.wert = row["m"]
            z.save(update_fields=["wert"])


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0004_nummernzaehler"),
        ("dienst", "0002_alter_dienstteilnahme_options"),
    ]

    operations = [
        migrations.RemoveConstraint(model_name="dienst", name="unique_dienst_year_seq"),
        migrations.AddField(
            model_name="dienst",
            name="storniert",
            field=models.BooleanField(default=False, editable=False),
        ),
        migrations.AddField(
            model_name="dienst",
            name="storniert_am",
            field=models.DateTimeField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="dienst",
            name="kennung",
            field=models.CharField(editable=False, max_length=16, null=True),
        ),
        migrations.RunPython(kennungen_vergeben, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="dienst",
            name="kennung",
            field=models.CharField(editable=False, max_length=16, unique=True),
        ),
        migrations.AddConstraint(
            model_name="dienst",
            constraint=models.UniqueConstraint(
                condition=Q(storniert=False), fields=("year", "seq"), name="unique_dienst_year_seq"
            ),
        ),
    ]
