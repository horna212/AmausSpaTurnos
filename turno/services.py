"""Capa de servicios: reglas laborales (MotorReglasDT), auditoría y flujos de negocio.

Las vistas y la API solo llaman a estas funciones; así la lógica se prueba de forma aislada
(RNF-10) y cada cambio queda registrado en la bitácora (RNF-09)."""
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from .models import (AsignacionTurno, BitacoraAuditoria, Empleado, ReglaNormativa,
                     SolicitudPermuta, TurnoCatalogo)

# Valores por defecto: se cargan en la tabla ReglaNormativa al migrar (apps.py)
REGLAS_POR_DEFECTO = {
    'DESCANSO_MIN_HORAS': ('12', 'Descanso mínimo entre turnos', 'Política interna'),
    'TOPE_DIARIO_HORAS': ('10', 'Máximo de horas ordinarias por día', 'Código del Trabajo, art. 28'),
    'TOPE_SEMANAL_LEGAL': ('42', 'Jornada ordinaria máxima semanal', 'Ley 21.561 (42 h desde 26-04-2026; 40 h desde 26-04-2028)'),
    'TOPE_FT': ('40', 'Tope semanal del contrato Full-Time', 'Contrato Amaus SpA'),
    'TOPE_PT30': ('30', 'Tope semanal del contrato Part-Time 30', 'Código del Trabajo, art. 40 bis'),
    'TOPE_PT20': ('20', 'Tope semanal del contrato Part-Time 20', 'Código del Trabajo, art. 40 bis'),
    'DOTACION_MIN_DIA': ('3', 'Dotación mínima por día y sucursal', 'Política interna'),
}


class ErrorNegocio(Exception):
    """Error de regla de negocio. codigo: 'NORMATIVA', 'CONFLICTO', 'VALIDACION', 'PERMISO'."""

    def __init__(self, mensaje, codigo='VALIDACION', detalles=None):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.codigo = codigo
        self.detalles = detalles or []


# ----------------------------------------------------------------------------- auditoría
def registrar(usuario, accion, anterior=None, nuevo=None):
    """RNF-09: usuario, marca de tiempo UTC (auto), acción y valores anterior/nuevo."""
    nombre = getattr(usuario, 'username', None) or str(usuario or 'sistema')
    BitacoraAuditoria.objects.create(id_usuario=nombre, accion_realizada=accion,
                                     valor_anterior=anterior, valor_nuevo=nuevo)


def foto_asignacion(a):
    return {
        'id': str(a.id_asignacion), 'empleado': a.empleado.rut, 'turno': a.turno.codigo_turno,
        'inicio': a.rango_efectivo.lower.isoformat(), 'fin': a.rango_efectivo.upper.isoformat(),
        'publicado': a.publicado,
    }


# ----------------------------------------------------------------------------- motor de reglas
class MotorReglasDT:
    """Valida las reglas de jornada. Los valores se leen de ReglaNormativa (RNF-10)."""

    @staticmethod
    def regla(codigo):
        r = ReglaNormativa.objects.filter(codigo=codigo).first()
        return r.valor if r else Decimal(REGLAS_POR_DEFECTO[codigo][0])

    @staticmethod
    def obtener_tope_horas(empleado):
        """Tope semanal = el menor entre el contrato y el máximo legal vigente."""
        contrato = MotorReglasDT.regla(f'TOPE_{empleado.tipo_jornada}')
        legal = MotorReglasDT.regla('TOPE_SEMANAL_LEGAL')
        return float(min(contrato, legal))

    @staticmethod
    def _base(empleado, excluir_id):
        qs = AsignacionTurno.objects.filter(empleado=empleado)
        if excluir_id:
            qs = qs.exclude(pk=excluir_id)
        return qs

    @staticmethod
    def validar_descanso(empleado, inicio, fin, excluir_id=None):
        """RF-04: descanso mínimo respecto del turno ANTERIOR y del SIGUIENTE."""
        minimo = timedelta(hours=float(MotorReglasDT.regla('DESCANSO_MIN_HORAS')))
        base = MotorReglasDT._base(empleado, excluir_id)
        anterior = base.filter(rango_efectivo__endswith__lte=inicio).order_by('-rango_efectivo').first()
        if anterior and inicio - anterior.rango_efectivo.upper < minimo:
            d = inicio - anterior.rango_efectivo.upper
            return False, f'Incumple el descanso mínimo de {minimo.seconds // 3600 + minimo.days * 24} h respecto del turno anterior (descanso: {_horas(d)}).'
        siguiente = base.filter(rango_efectivo__startswith__gte=fin).order_by('rango_efectivo').first()
        if siguiente and siguiente.rango_efectivo.lower - fin < minimo:
            d = siguiente.rango_efectivo.lower - fin
            return False, f'Incumple el descanso mínimo de {minimo.seconds // 3600 + minimo.days * 24} h respecto del turno siguiente (descanso: {_horas(d)}).'
        return True, 'Descanso validado.'

    @staticmethod
    def validar_tope_diario(inicio, fin):
        tope = float(MotorReglasDT.regla('TOPE_DIARIO_HORAS'))
        horas = (fin - inicio).total_seconds() / 3600
        if horas > tope:
            return False, f'El turno dura {horas:.1f} h y supera el máximo diario de {tope:.0f} h.'
        return True, 'Jornada diaria validada.'

    @staticmethod
    def horas_semana(empleado, inicio, excluir_id=None):
        local = timezone.localtime(inicio)
        lunes = (local - timedelta(days=local.weekday())).date()
        desde = timezone.make_aware(datetime.combine(lunes, time.min))
        hasta = desde + timedelta(days=7)
        total = 0.0
        for a in MotorReglasDT._base(empleado, excluir_id).filter(
                rango_efectivo__startswith__gte=desde, rango_efectivo__startswith__lt=hasta):
            total += (a.rango_efectivo.upper - a.rango_efectivo.lower).total_seconds() / 3600
        return total

    @staticmethod
    def validar_tope_semanal(empleado, inicio, fin, excluir_id=None):
        """RF-05: la suma semanal (lunes a domingo) no puede exceder el tope del contrato."""
        tope = MotorReglasDT.obtener_tope_horas(empleado)
        acumulado = MotorReglasDT.horas_semana(empleado, inicio, excluir_id)
        nuevo = (fin - inicio).total_seconds() / 3600
        if acumulado + nuevo > tope + 1e-9:
            return False, f'Supera el tope semanal de {tope:.0f} h: lleva {acumulado:.1f} h y el turno suma {nuevo:.1f} h.'
        return True, 'Jornada semanal validada.'

    @staticmethod
    def validar(empleado, inicio, fin, excluir_id=None):
        """Devuelve la lista de incumplimientos (vacía si el turno es válido)."""
        if fin <= inicio:
            return ['La hora de término debe ser posterior a la de inicio.']
        errores = []
        for ok, msg in (MotorReglasDT.validar_tope_diario(inicio, fin),
                        MotorReglasDT.validar_descanso(empleado, inicio, fin, excluir_id),
                        MotorReglasDT.validar_tope_semanal(empleado, inicio, fin, excluir_id)):
            if not ok:
                errores.append(msg)
        return errores

    # compatibilidad con la versión anterior
    @staticmethod
    def validar_descanso_12_horas(empleado, rango):
        return MotorReglasDT.validar_descanso(empleado, rango[0], rango[1])


def _horas(td):
    total = int(td.total_seconds() // 60)
    return f'{total // 60} h {total % 60:02d} min'


# ----------------------------------------------------------------------------- planificación
def rango_desde_catalogo(turno, fecha):
    inicio = timezone.make_aware(datetime.combine(fecha, turno.hora_inicio))
    fin = timezone.make_aware(datetime.combine(fecha, turno.hora_fin))
    if fin <= inicio:  # turno que cruza la medianoche
        fin += timedelta(days=1)
    return inicio, fin


def asignar_turno(usuario, empleado, turno, inicio, fin):
    if not empleado.estado_activo:
        raise ErrorNegocio('El colaborador está inactivo.', 'VALIDACION')
    errores = MotorReglasDT.validar(empleado, inicio, fin)
    if errores:
        raise ErrorNegocio('Bloqueo normativo', 'NORMATIVA', errores)
    try:
        with transaction.atomic():
            a = AsignacionTurno.objects.create(
                empleado=empleado, turno=turno, fecha_ejecucion=timezone.localtime(inicio).date(),
                rango_efectivo=(inicio, fin))
            a.refresh_from_db()
            registrar(usuario, 'ASIGNAR_TURNO', None, foto_asignacion(a))
    except IntegrityError:
        raise ErrorNegocio('Conflicto de horario', 'CONFLICTO',
                           ['El trabajador ya tiene un turno asignado en ese rango horario.'])
    return a


def mover_turno(usuario, asignacion, inicio, fin, empleado=None):
    empleado = empleado or asignacion.empleado
    errores = MotorReglasDT.validar(empleado, inicio, fin, excluir_id=asignacion.pk)
    if errores:
        raise ErrorNegocio('Bloqueo normativo', 'NORMATIVA', errores)
    anterior = foto_asignacion(asignacion)
    try:
        with transaction.atomic():
            asignacion.empleado = empleado
            asignacion.rango_efectivo = (inicio, fin)
            asignacion.fecha_ejecucion = timezone.localtime(inicio).date()
            asignacion.save()
            asignacion.refresh_from_db()
            accion = 'EDITAR_TURNO_PUBLICADO' if asignacion.publicado else 'EDITAR_TURNO'
            registrar(usuario, accion, anterior, foto_asignacion(asignacion))
    except IntegrityError:
        raise ErrorNegocio('Conflicto de horario', 'CONFLICTO',
                           ['El trabajador ya tiene un turno asignado en ese rango horario.'])
    return asignacion


def eliminar_turno(usuario, asignacion):
    if asignacion.permutas.filter(estado__in=['PENDIENTE_PAR', 'PENDIENTE_JEFATURA']).exists():
        raise ErrorNegocio('El turno tiene una permuta en curso.', 'VALIDACION')
    anterior = foto_asignacion(asignacion)
    with transaction.atomic():
        asignacion.permutas.all().delete()
        asignacion.delete()
        registrar(usuario, 'ELIMINAR_TURNO', anterior, None)


def publicar_malla(usuario, desde, hasta, sucursal=None, *, empleados=None):
    """RF-07: publica (y bloquea para el operario) los turnos del rango."""
    qs = AsignacionTurno.objects.filter(fecha_ejecucion__gte=desde, fecha_ejecucion__lte=hasta, publicado=False)
    if sucursal:
        qs = qs.filter(empleado__sucursal=sucursal)
    if empleados is not None:
        qs = qs.filter(empleado__in=empleados)
    n = qs.update(publicado=True)
    registrar(usuario, 'PUBLICAR_MALLA', None,
              {'desde': str(desde), 'hasta': str(hasta), 'sucursal': sucursal, 'turnos': n})
    return n


def cobertura(desde, hasta, sucursal=None):
    """RF-06: estado de dotación por día."""
    minimo = int(MotorReglasDT.regla('DOTACION_MIN_DIA'))
    qs = AsignacionTurno.objects.filter(fecha_ejecucion__gte=desde, fecha_ejecucion__lte=hasta)
    if sucursal:
        qs = qs.filter(empleado__sucursal=sucursal)
    conteo = {}
    for f in qs.values_list('fecha_ejecucion', flat=True):
        conteo[f] = conteo.get(f, 0) + 1
    dias, d = [], desde
    while d <= hasta:
        n = conteo.get(d, 0)
        dias.append({'fecha': d.isoformat(), 'asignados': n, 'minimo': minimo,
                     'estado': 'Completo' if n >= minimo else 'Subcobertura crítica'})
        d += timedelta(days=1)
    return dias


# ----------------------------------------------------------------------------- permutas
def crear_permuta(usuario, emisor, asignacion, receptor):
    """RF-09: el operario ofrece un turno propio a un compañero del mismo cargo y sucursal."""
    if asignacion.empleado_id != emisor.pk:
        raise ErrorNegocio('Solo puede ofrecer turnos propios.', 'PERMISO')
    if receptor.pk == emisor.pk:
        raise ErrorNegocio('Debe elegir a otro compañero.', 'VALIDACION')
    if (receptor.cargo_operativo, receptor.sucursal) != (emisor.cargo_operativo, emisor.sucursal) or not receptor.estado_activo:
        raise ErrorNegocio('El compañero debe estar activo y tener el mismo cargo y sucursal.', 'VALIDACION')
    if asignacion.rango_efectivo.lower <= timezone.now():
        raise ErrorNegocio('Solo se pueden permutar turnos futuros.', 'VALIDACION')
    if asignacion.permutas.filter(estado__in=['PENDIENTE_PAR', 'PENDIENTE_JEFATURA']).exists():
        raise ErrorNegocio('Ese turno ya tiene una solicitud en curso.', 'VALIDACION')
    s = SolicitudPermuta.objects.create(emisor=emisor, receptor=receptor, turno_original=asignacion)
    registrar(usuario, 'SOLICITAR_PERMUTA', None,
              {'solicitud': str(s.pk), 'turno': str(asignacion.pk), 'receptor': receptor.rut})
    return s


def responder_permuta(usuario, solicitud, receptor, acepta):
    """RF-10: confirmación bidireccional; solo si el par acepta pasa a jefatura."""
    if solicitud.receptor_id != receptor.pk:
        raise ErrorNegocio('La solicitud no está dirigida a usted.', 'PERMISO')
    if solicitud.estado != 'PENDIENTE_PAR':
        raise ErrorNegocio('La solicitud ya fue respondida.', 'VALIDACION')
    if acepta:
        a = solicitud.turno_original
        errores = MotorReglasDT.validar(receptor, a.rango_efectivo.lower, a.rango_efectivo.upper)
        if errores:
            solicitud.estado = 'RECHAZADA'
            solicitud.motivo_rechazo_jefatura = 'Bloqueo normativo: ' + ' '.join(errores)
        else:
            solicitud.estado = 'PENDIENTE_JEFATURA'
    else:
        solicitud.estado = 'CANCELADA'
    solicitud.save()
    registrar(usuario, 'RESPONDER_PERMUTA', None, {'solicitud': str(solicitud.pk), 'estado': solicitud.estado})
    return solicitud


def resolver_permuta(usuario, solicitud, aprobar, motivo=''):
    """RF-12: la jefatura aprueba o rechaza (motivo obligatorio). La reasignación es atómica (RNF-05)."""
    if solicitud.estado != 'PENDIENTE_JEFATURA':
        raise ErrorNegocio('La solicitud no está pendiente de jefatura.', 'VALIDACION')
    if not aprobar and not (motivo or '').strip():
        raise ErrorNegocio('El motivo de rechazo es obligatorio.', 'VALIDACION')
    with transaction.atomic():
        if aprobar:
            a = solicitud.turno_original
            mover_turno(usuario, a, a.rango_efectivo.lower, a.rango_efectivo.upper, empleado=solicitud.receptor)
            solicitud.estado = 'APROBADA'
        else:
            solicitud.estado = 'RECHAZADA'
            solicitud.motivo_rechazo_jefatura = motivo.strip()
        solicitud.resuelto_por = usuario
        solicitud.fecha_resolucion = timezone.now()
        solicitud.save()
        registrar(usuario, 'RESOLVER_PERMUTA', None,
                  {'solicitud': str(solicitud.pk), 'estado': solicitud.estado, 'motivo': solicitud.motivo_rechazo_jefatura})
    return solicitud
