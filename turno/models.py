from django.db import models
from django.contrib.postgres.fields import DateTimeRangeField
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeOperators
import uuid

class Empleado(models.Model):
    id_empleado = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    rut = models.CharField(max_length=12, unique=True)
    nombre_completo = models.CharField(max_length=100)
    jornada_semanal_max = models.IntegerField(default=40) # Ley 40 horas
    estado_activo = models.BooleanField(default=True)

class TurnoCatalogo(models.Model):
    id_turno = models.AutoField(primary_key=True)
    codigo_turno = models.CharField(max_length=20, unique=True)
    hora_inicio = models.TimeField()
    hora_fin = models.TimeField()

class ReglaNormativaDT(models.Model):
    id_regla = models.AutoField(primary_key=True)
    codigo_ley = models.CharField(max_length=50, unique=True)
    descripcion = models.CharField(max_length=200)
    valor_tope = models.DecimalField(max_digits=5, decimal_places=2)

class AsignacionTurno(models.Model):
    id_asignacion = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    empleado = models.ForeignKey(Empleado, on_delete=models.PROTECT)
    turno = models.ForeignKey(TurnoCatalogo, on_delete=models.PROTECT)
    fecha_ejecucion = models.DateField()
    rango_efectivo = DateTimeRangeField() # Soporte para TSRANGE
    estado_asistencia = models.CharField(max_length=20, default='Programado')

    class Meta:
        db_table = 'asignacion_turno'
        constraints = [
            ExclusionConstraint(
                name='evitar_traslape_turnos',
                expressions=[
                    ('empleado', '='),
                    ('rango_efectivo', RangeOperators.OVERLAPS),
                ],
            )
        ]