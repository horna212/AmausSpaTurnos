from django.db import models
from django.contrib.postgres.fields import DateTimeRangeField
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeOperators
import uuid

class AsignacionTurno(models.Model):
    id_asignacion = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    empleado = models.ForeignKey('Empleado', on_delete=models.PROTECT)
    turno = models.ForeignKey('TurnoCatalogo', on_delete=models.PROTECT)
    fecha_ejecucion = models.DateField()
    rango_efectivo = DateTimeRangeField() # Mapeo a TSRANGE
    estado_asistencia = models.CharField(max_length=20)

    class Meta:
        db_table = 'asignacion_turno'
        constraints = [
            ExclusionConstraint(
                name='evitar_traslape_turnos',
                expressions=[
                    ('empleado', '='), # Mismo empleado
                    ('rango_efectivo', RangeOperators.OVERLAPS), # Rango de tiempo superpuesto
                ],
            )
        ]