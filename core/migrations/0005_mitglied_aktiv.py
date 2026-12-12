from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0004_nummernzaehler'),
    ]

    operations = [
        migrations.AddField(
            model_name='mitglied',
            name='aktiv',
            field=models.BooleanField(default=True, help_text='Ausgeschiedene Mitglieder deaktivieren: Sie erscheinen nicht mehr in neuen Einsatz- und Dienstlisten, bleiben in bestehenden Listen aber erhalten.', verbose_name='Aktiv'),
        ),
    ]
