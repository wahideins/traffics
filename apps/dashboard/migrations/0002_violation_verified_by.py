from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="violation",
            name="verified_by",
            field=models.CharField(blank=True, default="", max_length=150),
        ),
    ]
