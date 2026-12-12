from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0003_mitglied_jugendfeuerwehr"),
    ]

    operations = [
        migrations.CreateModel(
            name="Nummernzaehler",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("typ", models.CharField(max_length=1)),
                ("year", models.PositiveIntegerField()),
                ("wert", models.PositiveIntegerField(default=0)),
            ],
            options={
                "verbose_name": "Nummernzähler",
                "verbose_name_plural": "Nummernzähler",
                "constraints": [
                    models.UniqueConstraint(fields=("typ", "year"), name="unique_nummernzaehler_typ_year")
                ],
            },
        ),
    ]
