"""Une las dos migraciones 0004 creadas en paralelo por el equipo (textos de reglas y perfil/notificaciones)."""
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ('turno', '0004_perfil_notificaciones_email'),
        ('turno', '0004_textos_visibles_reglas'),
    ]
    operations = []
