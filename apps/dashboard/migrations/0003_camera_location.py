from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0002_violation_verified_by")]

    operations = [
        migrations.AddField(model_name="camera", name="lat", field=models.FloatField(blank=True, null=True)),
        migrations.AddField(model_name="camera", name="lng", field=models.FloatField(blank=True, null=True)),
    ]
