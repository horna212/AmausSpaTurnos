from django.db import models
from django.contrib.postgres.fields import DateTimeRangeField
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeOperators
import uuid

class Empleado(models.Model):
    # RF-02: Gestión de Ficha (Full-Time o Part-Time 20/30 hrs)
    TIPO_JORNADA = [
        ('FT', 'Full-Time (40 hrs)'),
        ('PT30', 'Part-Time (30 hrs)'),
        ('PT20', 'Part-Time (20 hrs)')
    ]
    id_empleado = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    rut = models.CharField(max_length=12, unique=True)
    nombre_completo = models.CharField(max_length=100)
    sucursal = models.CharField(max_length=100) # Requisito RF-02
    cargo_operativo = models.CharField(max_length=100) # Requisito RF-02
    tipo_jornada = models.CharField(max_length=4, choices=TIPO_JORNADA, default='FT')
    estado_activo = models.BooleanField(default=True)
    sucursal = models.CharField(max_length=100, default='S/N')        
    cargo_operativo = models.CharField(max_length=100, default='S/N') 

class TurnoCatalogo(models.Model):
    id_turno = models.AutoField(primary_key=True)
    codigo_turno = models.CharField(max_length=20, unique=True)
    hora_inicio = models.TimeField()
    hora_fin = models.TimeField()

class AsignacionTurno(models.Model):
    id_asignacion = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    empleado = models.ForeignKey(Empleado, on_delete=models.PROTECT)
    turno = models.ForeignKey(TurnoCatalogo, on_delete=models.PROTECT)
    fecha_ejecucion = models.DateField()
    rango_efectivo = DateTimeRangeField() 
    publicado = models.BooleanField(default=False) # RF-07: Publicación y bloqueo de cuadrantes
    
    class Meta:
        db_table = 'asignacion_turno'
        constraints = [
            ExclusionConstraint(
                name='evitar_traslape_turnos',
                expressions=[
                    ('empleado', '='),
                    ('rango_efectivo', RangeOperators.OVERLAPS), # RNF-05: Exclusión horaria
                ],
            )
        ]

# RF-09, RF-10 y RF-12: Flujo Bidireccional de Permutas y Jefatura
class SolicitudPermuta(models.Model):
    ESTADOS = [
        ('PENDIENTE_PAR', 'Pendiente de Respuesta por Par'), # RF-09
        ('PENDIENTE_JEFATURA', 'Pendiente de Jefatura'),     # RF-10
        ('APROBADA', 'Aprobada'),
        ('RECHAZADA', 'Rechazada'),
        ('CANCELADA', 'Cancelada')
    ]
    id_solicitud = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    emisor = models.ForeignKey(Empleado, on_delete=models.PROTECT, related_name='permutas_emitidas')
    receptor = models.ForeignKey(Empleado, on_delete=models.PROTECT, related_name='permutas_recibidas')
    turno_original = models.ForeignKey(AsignacionTurno, on_delete=models.PROTECT)
    estado = models.CharField(max_length=20, choices=ESTADOS, default='PENDIENTE_PAR')
    motivo_rechazo_jefatura = models.TextField(blank=True, null=True) # RF-12: Motivo obligatorio

# RNF-09: Trazabilidad y Registro de Auditoría Inmutable
class BitacoraAuditoria(models.Model):
    id_auditoria = models.AutoField(primary_key=True)
    id_usuario = models.CharField(max_length=100)
    marca_temporal_utc = models.DateTimeField(auto_now_add=True)
    accion_realizada = models.CharField(max_length=100)
    valor_anterior = models.JSONField(null=True, blank=True)
    valor_nuevo = models.JSONField(null=True, blank=True)