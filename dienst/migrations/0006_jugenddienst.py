from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('dienst', '0005_bezeichnungen'),
    ]

    operations = [
        migrations.AddField(
            model_name='dienst',
            name='jugenddienst',
            field=models.BooleanField(default=False, verbose_name='Jugenddienst'),
        ),
    ]
