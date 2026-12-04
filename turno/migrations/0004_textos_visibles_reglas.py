from django.db import migrations


DESCRIPCIONES = {
    'DESCANSO_MIN_HORAS': (
        'Descanso mínimo entre turnos (política interna Amaus SpA, RF-04)',
        'Descanso mínimo entre turnos',
    ),
    'DOTACION_MIN_DIA': (
        'Dotación mínima por día y sucursal (RF-06)',
        'Dotación mínima por día y sucursal',
    ),
}


def limpiar_descripciones(apps, schema_editor):
    reglas = apps.get_model('turno', 'ReglaNormativa').objects.using(schema_editor.connection.alias)
    for codigo, (anterior, nueva) in DESCRIPCIONES.items():
        reglas.filter(codigo=codigo, descripcion=anterior).update(descripcion=nueva)


class Migration(migrations.Migration):
    dependencies = [('turno', '0003_intentoacceso_reglanormativa_and_more')]
    operations = [migrations.RunPython(limpiar_descripciones, migrations.RunPython.noop)]
