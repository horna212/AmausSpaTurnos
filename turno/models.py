import uuid

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeOperators
from django.db import models


class Empleado(models.Model):
    # RF-02: Gestión de ficha (Full-Time o Part-Time 20/30 hrs)
    TIPO_JORNADA = [
        ('FT', 'Full-Time (40 hrs)'),
        ('PT30', 'Part-Time (30 hrs)'),
        ('PT20', 'Part-Time (20 hrs)'),
    ]
    id_empleado = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # RF-01: cuenta de acceso del colaborador (el operario solo ve sus propios datos)
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name='empleado')
    rut = models.CharField(max_length=12, unique=True)
    nombre_completo = models.CharField(max_length=100)
    email = models.EmailField(blank=True)  # invitación para activar la cuenta y avisos
    sucursal = models.CharField(max_length=100, default='S/N')
    cargo_operativo = models.CharField(max_length=100, default='S/N')
    tipo_jornada = models.CharField(max_length=4, choices=TIPO_JORNADA, default='FT')
    estado_activo = models.BooleanField(default=True)

    class Meta:
        ordering = ['nombre_completo']
        indexes = [models.Index(fields=['sucursal', 'cargo_operativo'])]

    def __str__(self):
        return f'{self.nombre_completo} ({self.rut})'


class TurnoCatalogo(models.Model):
    id_turno = models.AutoField(primary_key=True)
    codigo_turno = models.CharField(max_length=20, unique=True)
    hora_inicio = models.TimeField()
    hora_fin = models.TimeField()  # si es menor que hora_inicio, el turno termina al día siguiente
    activo = models.BooleanField(default=True)  # un turno en uso no se borra: se desactiva

    class Meta:
        ordering = ['hora_inicio']

    @property
    def duracion_horas(self):
        from datetime import datetime, timedelta
        i = datetime.combine(datetime.min, self.hora_inicio)
        f = datetime.combine(datetime.min, self.hora_fin)
        if f <= i:
            f += timedelta(days=1)
        return (f - i).total_seconds() / 3600

    def __str__(self):
        return f'{self.codigo_turno} ({self.hora_inicio:%H:%M}-{self.hora_fin:%H:%M})'


class ReglaNormativa(models.Model):
    """RNF-10: los topes legales y de la empresa se leen desde esta tabla,
    de modo que un cambio de ley (p. ej. 42 -> 40 horas en 2028) no requiere tocar el código."""
    codigo = models.CharField(max_length=40, unique=True)
    descripcion = models.CharField(max_length=200)
    valor = models.DecimalField(max_digits=6, decimal_places=2)
    fuente = models.CharField(max_length=200, blank=True)

    class Meta:
        verbose_name = 'Regla normativa'
        verbose_name_plural = 'Reglas normativas'

    def __str__(self):
        return f'{self.codigo} = {self.valor}'


class AsignacionTurno(models.Model):
    id_asignacion = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    empleado = models.ForeignKey(Empleado, on_delete=models.PROTECT, related_name='asignaciones')
    turno = models.ForeignKey(TurnoCatalogo, on_delete=models.PROTECT)
    fecha_ejecucion = models.DateField()
    rango_efectivo = DateTimeRangeField()
    publicado = models.BooleanField(default=False)  # RF-07: publicación de la malla

    class Meta:
        db_table = 'asignacion_turno'
        indexes = [models.Index(fields=['fecha_ejecucion'])]
        constraints = [
            ExclusionConstraint(
                name='evitar_traslape_turnos',
                expressions=[
                    ('empleado', RangeOperators.EQUAL),
                    ('rango_efectivo', RangeOperators.OVERLAPS),  # RNF-05: exclusión horaria
                ],
            )
        ]

    def __str__(self):
        return f'{self.empleado.nombre_completo} - {self.fecha_ejecucion}'


# RF-09, RF-10 y RF-12: flujo bidireccional de permutas y jefatura
class SolicitudPermuta(models.Model):
    ESTADOS = [
        ('PENDIENTE_PAR', 'Pendiente de respuesta del compañero'),
        ('PENDIENTE_JEFATURA', 'Pendiente de jefatura'),
        ('APROBADA', 'Aprobada'),
        ('RECHAZADA', 'Rechazada'),
        ('CANCELADA', 'Cancelada'),
    ]
    id_solicitud = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    emisor = models.ForeignKey(Empleado, on_delete=models.PROTECT, related_name='permutas_emitidas')
    receptor = models.ForeignKey(Empleado, on_delete=models.PROTECT, related_name='permutas_recibidas')
    turno_original = models.ForeignKey(AsignacionTurno, on_delete=models.PROTECT, related_name='permutas')
    estado = models.CharField(max_length=20, choices=ESTADOS, default='PENDIENTE_PAR')
    motivo_rechazo_jefatura = models.TextField(blank=True, null=True)  # RF-12: motivo obligatorio
    fecha_creacion = models.DateTimeField(auto_now_add=True, null=True)
    fecha_resolucion = models.DateTimeField(null=True, blank=True)
    resuelto_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                     null=True, blank=True, related_name='+')

    class Meta:
        ordering = ['-fecha_creacion']


# RNF-09: trazabilidad y registro de auditoría inmutable
class BitacoraAuditoria(models.Model):
    id_auditoria = models.AutoField(primary_key=True)
    id_usuario = models.CharField(max_length=100)
    marca_temporal_utc = models.DateTimeField(auto_now_add=True)
    accion_realizada = models.CharField(max_length=100)
    valor_anterior = models.JSONField(null=True, blank=True)
    valor_nuevo = models.JSONField(null=True, blank=True)

    class Meta:
        ordering = ['-marca_temporal_utc']


# RF-01: bloqueo de 15 minutos tras 3 intentos fallidos
class IntentoAcceso(models.Model):
    usuario = models.CharField(max_length=150, unique=True)
    intentos_fallidos = models.PositiveSmallIntegerField(default=0)
    bloqueado_hasta = models.DateTimeField(null=True, blank=True)


class PerfilUsuario(models.Model):
    """Preferencias de cada cuenta y obligación de cambiar la contraseña temporal."""
    TEMAS = [('claro', 'Claro'), ('oscuro', 'Oscuro'), ('sistema', 'Según el dispositivo')]
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='perfil')
    tema = models.CharField(max_length=10, choices=TEMAS, default='sistema')
    debe_cambiar_clave = models.BooleanField(default=False)

    def __str__(self):
        return f'Perfil de {self.usuario.username}'


class DobleFactor(models.Model):
    """Verificación en dos pasos: secreto TOTP (RFC 6238, app autenticadora) y códigos de respaldo de un solo uso."""
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='doble_factor')
    secreto = models.CharField(max_length=64)
    activo = models.BooleanField(default=False)
    ultimo_paso = models.BigIntegerField(default=0)  # impide reutilizar un código que ya se aceptó
    codigos_respaldo = models.JSONField(default=list, blank=True)  # SHA-256 de los códigos aún no usados
    activado = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f'Doble factor de {self.usuario.username}'


class Notificacion(models.Model):
    """Buzón de avisos dentro de la plataforma (publicación de la malla, permutas, cambios de turno)."""
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notificaciones')
    titulo = models.CharField(max_length=120)
    mensaje = models.TextField(blank=True)
    enlace = models.CharField(max_length=200, blank=True)
    leida = models.BooleanField(default=False)
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha']
        indexes = [models.Index(fields=['usuario', 'leida'])]

    def __str__(self):
        return self.titulo


class Marca(models.Model):
    """Diseño de marca de la plataforma (nombre, logo y colores). Solo uno puede estar aplicado a la vez;
    si ninguno lo está, se usa el diseño original de Amaus."""
    nombre = models.CharField('Nombre del diseño', max_length=60, unique=True)
    nombre_app = models.CharField('Nombre visible de la aplicación', max_length=40, default='Amaus Turnos')
    empresa = models.CharField('Empresa', max_length=60, blank=True)
    color_primario = models.CharField(max_length=7, default='#1e40af')  # encabezados
    color_acento = models.CharField(max_length=7, default='#2563eb')    # botones y enlaces
    color_menu = models.CharField(max_length=7, default='#111827')      # menú lateral
    MODOS = [('libre', 'Cada usuario elige (claro, oscuro o del sistema)'), ('claro', 'Siempre claro'), ('oscuro', 'Siempre oscuro')]
    modo = models.CharField('Modo de color', max_length=6, choices=MODOS, default='libre')
    logo = models.TextField(blank=True)  # imagen PNG, JPEG o WebP como data URI (máx. 300 KB)
    activa = models.BooleanField(default=False)
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['nombre']
        constraints = [models.UniqueConstraint(fields=['activa'], condition=models.Q(activa=True), name='una_marca_activa')]

    def __str__(self):
        return self.nombre


class Comunicado(models.Model):
    """Mensaje del supervisor o de RR. HH. a un grupo de colaboradores, con confirmación de lectura.
    Deja constancia de qué se informó, a quién y quién lo confirmó."""
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='comunicados_enviados')
    titulo = models.CharField(max_length=120)
    mensaje = models.TextField(max_length=2000)
    sucursal = models.CharField(max_length=60, blank=True)  # vacío = todas
    cargo = models.CharField(max_length=60, blank=True)     # vacío = todos
    por_correo = models.BooleanField(default=False)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado']

    def __str__(self):
        return self.titulo

    @property
    def destino(self):
        return ' · '.join([self.sucursal or 'Todas las sucursales', self.cargo or 'todos los cargos'])


class LecturaComunicado(models.Model):
    comunicado = models.ForeignKey(Comunicado, on_delete=models.CASCADE, related_name='lecturas')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='lecturas_comunicados')
    confirmado = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['comunicado', 'usuario'], name='una_lectura_por_persona')]
