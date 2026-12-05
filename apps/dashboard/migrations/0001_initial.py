from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Camera",
            fields=[
                ("code", models.CharField(max_length=32, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=120)),
                ("short", models.CharField(max_length=40)),
                ("source_url", models.TextField()),
                ("speed_limit", models.PositiveIntegerField()),
                ("dir_a", models.CharField(max_length=100)),
                ("dir_b", models.CharField(max_length=100)),
                ("created_at", models.CharField(max_length=40)),
                ("calibration", models.JSONField(blank=True, default=dict)),
            ],
            options={"ordering": ["created_at", "code"]},
        ),
        migrations.CreateModel(
            name="AppConfig",
            fields=[
                ("key", models.CharField(max_length=64, primary_key=True, serialize=False)),
                ("value", models.JSONField(default=dict)),
            ],
        ),
        migrations.CreateModel(
            name="CameraState",
            fields=[
                ("code", models.CharField(max_length=32, primary_key=True, serialize=False)),
                ("data", models.JSONField(default=dict)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
        migrations.CreateModel(
            name="Recording",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("camera", models.CharField(max_length=32)),
                ("started_at", models.FloatField()),
                ("ended_at", models.FloatField(blank=True, null=True)),
                ("duration", models.FloatField(default=0)),
                ("frames", models.PositiveIntegerField(default=0)),
                ("size_bytes", models.BigIntegerField(default=0)),
                ("path", models.CharField(max_length=255)),
                ("width", models.PositiveIntegerField(blank=True, null=True)),
                ("height", models.PositiveIntegerField(blank=True, null=True)),
                ("fps", models.FloatField(blank=True, null=True)),
                ("codec", models.CharField(blank=True, default="", max_length=16)),
                ("status", models.CharField(default="recording", max_length=16)),
            ],
        ),
        migrations.CreateModel(
            name="Violation",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("camera", models.CharField(max_length=32)),
                ("t", models.FloatField()),
                ("type", models.CharField(max_length=16)),
                ("detail", models.CharField(blank=True, default="", max_length=255)),
                ("lane", models.CharField(blank=True, default="", max_length=100)),
                ("severity", models.CharField(default="low", max_length=8)),
                ("speed", models.FloatField(blank=True, null=True)),
                ("cls", models.CharField(blank=True, default="", max_length=32)),
                ("clip_path", models.CharField(blank=True, max_length=255, null=True)),
                ("thumb_path", models.CharField(blank=True, max_length=255, null=True)),
                ("clip_bytes", models.BigIntegerField(default=0)),
                ("status", models.CharField(default="pending", max_length=16)),
                ("verification", models.CharField(default="unverified", max_length=16)),
                ("verified_at", models.FloatField(blank=True, null=True)),
                ("verified_note", models.CharField(blank=True, default="", max_length=300)),
            ],
        ),
        migrations.AddIndex(
            model_name="recording",
            index=models.Index(fields=["camera", "-started_at"], name="rec_camera_time"),
        ),
        migrations.AddIndex(
            model_name="violation",
            index=models.Index(fields=["-t"], name="vio_time"),
        ),
        migrations.AddIndex(
            model_name="violation",
            index=models.Index(fields=["camera", "-t"], name="vio_camera_time"),
        ),
    ]
