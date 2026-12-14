"""Capa de servicios: reglas laborales (MotorReglasDT), auditoría y flujos de negocio.

Las vistas y la API solo llaman a estas funciones; así la lógica se prueba de forma aislada
(RNF-10) y cada cambio queda registrado en la bitácora (RNF-09)."""
import calendar
import secrets
import string
from datetime import datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from .models import (AsignacionTurno, BitacoraAuditoria, Empleado, Notificacion, PerfilUsuario,
                     ReglaNormativa, SolicitudPermuta, TurnoCatalogo)

# Valores por defecto: se cargan en la tabla ReglaNormativa al migrar (apps.py)
REGLAS_POR_DEFECTO = {
    'DESCANSO_MIN_HORAS': ('12', 'Descanso mínimo entre turnos', 'Política interna'),
    'TOPE_DIARIO_HORAS': ('10', 'Máximo de horas ordinarias por día', 'Código del Trabajo, art. 28'),
    'TOPE_SEMANAL_LEGAL': ('42', 'Jornada ordinaria máxima semanal', 'Ley 21.561 (42 h desde 26-04-2026; 40 h desde 26-04-2028)'),
    'TOPE_FT': ('40', 'Tope semanal del contrato Full-Time', 'Contrato Amaus SpA'),
    'TOPE_PT30': ('30', 'Tope semanal del contrato Part-Time 30', 'Código del Trabajo, art. 40 bis'),
    'TOPE_PT20': ('20', 'Tope semanal del contrato Part-Time 20', 'Código del Trabajo, art. 40 bis'),
    'DOTACION_MIN_DIA': ('3', 'Dotación mínima por día y sucursal', 'Política interna'),
    'DOMINGOS_LIBRES_MES': ('2', 'Domingos de descanso mínimos al mes por colaborador',
                            'Código del Trabajo, arts. 38 inc. 4 y 38 bis'),
}

# Rango permitido al editar cada regla desde el Panel de Administración (mínimo, máximo, solo enteros)
LIMITES_REGLAS = {
    'DESCANSO_MIN_HORAS': (1, 24, False),
    'TOPE_DIARIO_HORAS': (1, 12, False),
    'TOPE_SEMANAL_LEGAL': (1, 45, False),
    'TOPE_FT': (1, 45, False),
    'TOPE_PT30': (1, 30, False),
    'TOPE_PT20': (1, 30, False),
    'DOTACION_MIN_DIA': (0, 100, True),
    'DOMINGOS_LIBRES_MES': (0, 4, True),
}


MESES = ['', 'enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
         'septiembre', 'octubre', 'noviembre', 'diciembre']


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


# ----------------------------------------------------------------------------- notificaciones (buzón)
def notificar(usuarios, titulo, mensaje='', enlace=''):
    """Deja un aviso en el buzón de cada usuario indicado (se omiten los vacíos y los repetidos)."""
    vistos, objs = set(), []
    for u in usuarios:
        if u is None or u.pk in vistos:
            continue
        vistos.add(u.pk)
        objs.append(Notificacion(usuario=u, titulo=titulo[:120], mensaje=mensaje, enlace=enlace))
    Notificacion.objects.bulk_create(objs)
    return len(objs)


def usuarios_con_rol(*roles):
    from django.contrib.auth.models import User
    return list(User.objects.filter(groups__name__in=roles, is_active=True).distinct())


def _fecha_turno(a):
    return timezone.localtime(a.rango_efectivo.lower).strftime('%d/%m %H:%M')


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
    def domingos_del_rango(inicio, fin):
        """Fechas (hora de Chile) de los domingos que toca un turno, incluido uno nocturno que cruza la medianoche."""
        desde = timezone.localtime(inicio).date()
        hasta = timezone.localtime(fin - timedelta(microseconds=1)).date()
        dias, d = [], desde
        while d <= hasta:
            if d.weekday() == 6:
                dias.append(d)
            d += timedelta(days=1)
        return dias

    @staticmethod
    def validar_domingos(empleado, inicio, fin, excluir_id=None):
        """Arts. 38 inc. 4 y 38 bis: el colaborador conserva un mínimo de domingos libres en cada mes."""
        minimo = int(MotorReglasDT.regla('DOMINGOS_LIBRES_MES'))
        if minimo <= 0:
            return True, 'Sin regla de domingos.'
        for domingo in MotorReglasDT.domingos_del_rango(inicio, fin):
            ultimo_dia = calendar.monthrange(domingo.year, domingo.month)[1]
            domingos_mes = [domingo.replace(day=n) for n in range(1, ultimo_dia + 1)
                            if domingo.replace(day=n).weekday() == 6]
            desde = timezone.make_aware(datetime.combine(domingos_mes[0], time.min))
            hasta = timezone.make_aware(datetime.combine(domingos_mes[-1] + timedelta(days=1), time.min))
            trabajados = {domingo}
            for a in MotorReglasDT._base(empleado, excluir_id).filter(rango_efectivo__overlap=(desde, hasta)):
                trabajados.update(d for d in MotorReglasDT.domingos_del_rango(a.rango_efectivo.lower, a.rango_efectivo.upper)
                                  if d in domingos_mes)
            libres = len(domingos_mes) - len(trabajados)
            if libres < minimo:
                return False, (f'Debe conservar al menos {minimo} domingos libres en {MESES[domingo.month]}: '
                               f'con este turno trabajaría {len(trabajados)} de {len(domingos_mes)} domingos.')
        return True, 'Domingos de descanso validados.'

    @staticmethod
    def validar(empleado, inicio, fin, excluir_id=None):
        """Devuelve la lista de incumplimientos (vacía si el turno es válido)."""
        if fin <= inicio:
            return ['La hora de término debe ser posterior a la de inicio.']
        errores = []
        for ok, msg in (MotorReglasDT.validar_tope_diario(inicio, fin),
                        MotorReglasDT.validar_descanso(empleado, inicio, fin, excluir_id),
                        MotorReglasDT.validar_tope_semanal(empleado, inicio, fin, excluir_id),
                        MotorReglasDT.validar_domingos(empleado, inicio, fin, excluir_id)):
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
    if not turno.activo:
        raise ErrorNegocio('Ese turno del catálogo está desactivado.', 'VALIDACION')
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


def mover_turno(usuario, asignacion, inicio, fin, empleado=None, avisar=True):
    anterior_empleado = asignacion.empleado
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
            if asignacion.publicado and avisar:
                notificar([empleado.usuario], 'Cambió uno de tus turnos',
                          f'Tu turno {asignacion.turno.codigo_turno} quedó el {_fecha_turno(asignacion)}.', '/portal/')
                if anterior_empleado.pk != empleado.pk:
                    notificar([anterior_empleado.usuario], 'Se reasignó uno de tus turnos',
                              f'El turno del {_fecha_turno(asignacion)} ya no está a tu cargo.', '/portal/')
    except IntegrityError:
        raise ErrorNegocio('Conflicto de horario', 'CONFLICTO',
                           ['El trabajador ya tiene un turno asignado en ese rango horario.'])
    return asignacion


def eliminar_turno(usuario, asignacion):
    if asignacion.permutas.filter(estado__in=['PENDIENTE_PAR', 'PENDIENTE_JEFATURA']).exists():
        raise ErrorNegocio('El turno tiene una permuta en curso.', 'VALIDACION')
    anterior = foto_asignacion(asignacion)
    with transaction.atomic():
        if asignacion.publicado:
            notificar([asignacion.empleado.usuario], 'Se eliminó uno de tus turnos',
                      f'El turno {asignacion.turno.codigo_turno} del {_fecha_turno(asignacion)} fue eliminado.', '/portal/')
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
    from django.contrib.auth.models import User
    destinatarios = list(User.objects.filter(empleado__asignaciones__in=qs).distinct())
    n = qs.update(publicado=True)
    if n:
        notificar(destinatarios, 'Se publicó tu malla de turnos',
                  f'Ya puedes ver tus turnos del {desde:%d/%m} al {hasta:%d/%m}.', '/portal/')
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
    notificar([receptor.usuario], 'Nueva solicitud de permuta',
              f'{emisor.nombre_completo} te ofrece su turno del {_fecha_turno(asignacion)}.', '/portal/?tab=solicitudes')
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
    fecha = _fecha_turno(solicitud.turno_original)
    textos = {'PENDIENTE_JEFATURA': f'{receptor.nombre_completo} aceptó tu permuta del {fecha}; falta la aprobación de la jefatura.',
              'CANCELADA': f'{receptor.nombre_completo} rechazó tu permuta del {fecha}.',
              'RECHAZADA': f'Tu permuta del {fecha} no se puede aplicar: {solicitud.motivo_rechazo_jefatura}'}
    notificar([solicitud.emisor.usuario], 'Respuesta a tu permuta', textos[solicitud.estado], '/portal/?tab=solicitudes')
    if solicitud.estado == 'PENDIENTE_JEFATURA':
        notificar(usuarios_con_rol('Supervisor'), 'Permuta por aprobar',
                  f'{solicitud.emisor.nombre_completo} y {receptor.nombre_completo} acordaron permutar el turno del {fecha}.',
                  '/supervisor/')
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
            mover_turno(usuario, a, a.rango_efectivo.lower, a.rango_efectivo.upper, empleado=solicitud.receptor, avisar=False)
            solicitud.estado = 'APROBADA'
        else:
            solicitud.estado = 'RECHAZADA'
            solicitud.motivo_rechazo_jefatura = motivo.strip()
        solicitud.resuelto_por = usuario
        solicitud.fecha_resolucion = timezone.now()
        solicitud.save()
        registrar(usuario, 'RESOLVER_PERMUTA', None,
                  {'solicitud': str(solicitud.pk), 'estado': solicitud.estado, 'motivo': solicitud.motivo_rechazo_jefatura})
        fecha = _fecha_turno(solicitud.turno_original)
        if aprobar:
            texto = f'La jefatura aprobó la permuta del turno del {fecha}: ahora lo trabaja {solicitud.receptor.nombre_completo}.'
        else:
            texto = f'La jefatura rechazó la permuta del turno del {fecha}. Motivo: {solicitud.motivo_rechazo_jefatura}'
        notificar([solicitud.emisor.usuario, solicitud.receptor.usuario], 'Permuta resuelta', texto, '/portal/?tab=solicitudes')
    return solicitud


# ----------------------------------------------------------------------------- cuentas de acceso (RF-01, RF-02)
def validar_rut(rut):
    """Normaliza un RUT chileno (sin puntos, con guion y dígito verificador en minúscula) y verifica el dígito."""
    limpio = (rut or '').replace('.', '').replace(' ', '').upper()
    if '-' not in limpio and len(limpio) > 1:
        limpio = limpio[:-1] + '-' + limpio[-1]
    cuerpo, _, dv = limpio.partition('-')
    if not cuerpo.isdigit() or len(dv) != 1 or not 6 <= len(cuerpo) <= 8:
        raise ErrorNegocio('El RUT debe tener el formato 12345678-9.', 'VALIDACION')
    suma, factor = 0, 2
    for c in reversed(cuerpo):
        suma += int(c) * factor
        factor = 2 if factor == 7 else factor + 1
    esperado = {11: '0', 10: 'K'}.get(11 - suma % 11, str(11 - suma % 11))
    if dv != esperado:
        raise ErrorNegocio('El dígito verificador del RUT no es válido.', 'VALIDACION')
    return f'{cuerpo}-{dv}'.lower()


def clave_temporal(largo=12):
    """Contraseña aleatoria criptográficamente segura (módulo secrets) con letras, dígitos y un símbolo."""
    alfabeto = string.ascii_letters + string.digits
    while True:
        base = [secrets.choice(alfabeto) for _ in range(largo - 1)] + [secrets.choice('#$%&*+-.?@')]
        secrets.SystemRandom().shuffle(base)
        clave = ''.join(base)
        if any(c.islower() for c in clave) and any(c.isupper() for c in clave) and any(c.isdigit() for c in clave):
            return clave


def perfil_de(user):
    return PerfilUsuario.objects.get_or_create(usuario=user)[0]


def preparar_acceso(admin, empleado, rol, metodo):
    """Crea (o restablece) la cuenta del colaborador. metodo: 'invitacion' o 'temporal'.
    Devuelve (usuario, clave) donde clave es la contraseña temporal o None si se usa invitación."""
    from django.contrib.auth.models import Group, User
    if metodo == 'invitacion' and not empleado.email:
        raise ErrorNegocio('Para enviar una invitación, el colaborador debe tener correo.', 'VALIDACION')
    user = empleado.usuario
    creada = user is None
    if creada:
        user = User(username=empleado.rut.lower(), first_name=empleado.nombre_completo[:150])
    user.email = empleado.email
    user.is_active = empleado.estado_activo
    clave = None
    if metodo == 'temporal':
        clave = clave_temporal()
        user.set_password(clave)
    else:
        user.set_unusable_password()  # la contraseña la define el colaborador desde el enlace
    user.save()
    if creada:
        user.groups.add(Group.objects.get(name=rol if rol in ('Operario', 'Supervisor', 'Administrador') else 'Operario'))
        empleado.usuario = user
        empleado.save(update_fields=['usuario'])
    perfil = perfil_de(user)
    perfil.debe_cambiar_clave = metodo == 'temporal'
    perfil.save(update_fields=['debe_cambiar_clave'])
    registrar(admin, 'CREAR_CUENTA' if creada else 'RESTABLECER_ACCESO', None,
              {'colaborador': empleado.rut, 'metodo': metodo, 'rol': rol if creada else None})
    return user, clave


# ----------------------------------------------------------------------------- catálogo de turnos y reglas
def guardar_turno_catalogo(usuario, datos, turno=None):
    """Crea o edita un turno del catálogo. datos: codigo_turno, hora_inicio, hora_fin (HH:MM)."""
    codigo = (datos.get('codigo_turno') or '').strip().upper()
    if not codigo or len(codigo) > 20:
        raise ErrorNegocio('El código del turno es obligatorio (máximo 20 caracteres).', 'VALIDACION')
    try:
        hi = datetime.strptime(datos.get('hora_inicio') or '', '%H:%M').time()
        hf = datetime.strptime(datos.get('hora_fin') or '', '%H:%M').time()
    except ValueError:
        raise ErrorNegocio('Las horas deben tener el formato HH:MM.', 'VALIDACION')
    if hi == hf:
        raise ErrorNegocio('La hora de término debe ser distinta de la de inicio.', 'VALIDACION')
    if TurnoCatalogo.objects.filter(codigo_turno=codigo).exclude(pk=getattr(turno, 'pk', None)).exists():
        raise ErrorNegocio(f'Ya existe un turno con el código {codigo}.', 'VALIDACION')
    nuevo = turno or TurnoCatalogo()
    anterior = None if turno is None else {'codigo': turno.codigo_turno, 'inicio': f'{turno.hora_inicio:%H:%M}',
                                           'fin': f'{turno.hora_fin:%H:%M}', 'activo': turno.activo}
    nuevo.codigo_turno, nuevo.hora_inicio, nuevo.hora_fin = codigo, hi, hf
    tope = float(MotorReglasDT.regla('TOPE_DIARIO_HORAS'))
    if nuevo.duracion_horas > tope:
        raise ErrorNegocio(f'El turno dura {nuevo.duracion_horas:.1f} h y supera el máximo diario de {tope:.0f} h.', 'NORMATIVA')
    nuevo.save()
    registrar(usuario, 'EDITAR_TURNO_CATALOGO' if turno else 'CREAR_TURNO_CATALOGO', anterior,
              {'codigo': codigo, 'inicio': f'{hi:%H:%M}', 'fin': f'{hf:%H:%M}', 'activo': nuevo.activo})
    return nuevo


def cambiar_estado_turno_catalogo(usuario, turno, activo):
    turno.activo = activo
    turno.save(update_fields=['activo'])
    registrar(usuario, 'ACTIVAR_TURNO_CATALOGO' if activo else 'DESACTIVAR_TURNO_CATALOGO', None, {'codigo': turno.codigo_turno})


def eliminar_turno_catalogo(usuario, turno):
    if AsignacionTurno.objects.filter(turno=turno).exists():
        raise ErrorNegocio('Ese turno ya se usó en la planificación; desactívelo en lugar de eliminarlo.', 'VALIDACION')
    registrar(usuario, 'ELIMINAR_TURNO_CATALOGO', {'codigo': turno.codigo_turno}, None)
    turno.delete()


def actualizar_regla(usuario, regla, valor, fuente=None):
    """RNF-10: cambia el valor de una regla normativa dentro de su rango permitido y lo audita."""
    try:
        nuevo = Decimal(str(valor).replace(',', '.'))
    except (InvalidOperation, ValueError):
        raise ErrorNegocio('El valor debe ser un número.', 'VALIDACION')
    minimo, maximo, entero = LIMITES_REGLAS.get(regla.codigo, (0, 999, False))
    if entero and nuevo != nuevo.to_integral_value():
        raise ErrorNegocio('Este valor debe ser un número entero.', 'VALIDACION')
    if not minimo <= nuevo <= maximo:
        raise ErrorNegocio(f'El valor debe estar entre {minimo} y {maximo}.', 'VALIDACION')
    anterior = {'codigo': regla.codigo, 'valor': str(regla.valor), 'fuente': regla.fuente}
    regla.valor = nuevo
    if fuente is not None:
        regla.fuente = fuente.strip()[:200]
    regla.save()
    registrar(usuario, 'EDITAR_REGLA', anterior, {'codigo': regla.codigo, 'valor': str(regla.valor), 'fuente': regla.fuente})
    if Decimal(anterior['valor']) != regla.valor:
        num = lambda d: f'{d.normalize():f}'.replace('.', ',')
        supervisores = usuarios_con_rol('Supervisor')
        notificar(supervisores, 'Cambió una regla normativa',
                  f'{regla.descripcion}: de {num(Decimal(anterior["valor"]))} a {num(regla.valor)}. '
                  'Se aplica desde la siguiente asignación.', '/supervisor/turnos-y-reglas/#reglas')
    return regla


# ----------------------------------------------------------------------------- comunicados con confirmación de lectura
def destinatarios_comunicado(sucursal='', cargo=''):
    """Usuarios activos de los colaboradores activos de la sucursal y el cargo indicados (vacío = todos)."""
    qs = Empleado.objects.filter(estado_activo=True, usuario__isnull=False, usuario__is_active=True)
    if sucursal:
        qs = qs.filter(sucursal=sucursal)
    if cargo:
        qs = qs.filter(cargo_operativo=cargo)
    return [e.usuario for e in qs.select_related('usuario')]


def crear_comunicado(autor, titulo, mensaje, sucursal='', cargo='', por_correo=False, url_base=''):
    from django.conf import settings
    from django.core.mail import get_connection, send_mail
    from .models import Comunicado, LecturaComunicado
    titulo, mensaje = ' '.join((titulo or '').split()), (mensaje or '').strip()
    if not titulo or len(titulo) > 120:
        raise ErrorNegocio('El título es obligatorio (máximo 120 caracteres).', 'VALIDACION')
    if not mensaje or len(mensaje) > 2000:
        raise ErrorNegocio('El mensaje es obligatorio (máximo 2.000 caracteres).', 'VALIDACION')
    sucursal, cargo = (sucursal or '').strip()[:60], (cargo or '').strip()[:60]
    usuarios = [u for u in destinatarios_comunicado(sucursal, cargo) if u.pk != autor.pk]
    if not usuarios:
        raise ErrorNegocio('No hay colaboradores activos con cuenta en ese grupo.', 'VALIDACION')
    with transaction.atomic():
        c = Comunicado.objects.create(autor=autor, titulo=titulo, mensaje=mensaje, sucursal=sucursal, cargo=cargo,
                                      por_correo=bool(por_correo))
        LecturaComunicado.objects.bulk_create([LecturaComunicado(comunicado=c, usuario=u) for u in usuarios])
        notificar(usuarios, f'Comunicado: {titulo}', 'Léelo y confirma que lo recibiste.', f'/comunicados/{c.pk}/')
        registrar(autor, 'ENVIAR_COMUNICADO', None, {'titulo': titulo, 'destino': c.destino, 'destinatarios': len(usuarios)})
    if por_correo:  # fuera de la transacción: un correo caído no impide el comunicado
        conexion = get_connection(fail_silently=True)
        firma = autor.get_full_name() or autor.username
        for u in usuarios:
            if u.email:
                send_mail(f'Comunicado: {titulo}', f'{mensaje}\n\n— {firma}\n\nConfirma que lo leíste en la plataforma: '
                          f'{url_base.rstrip("/")}/comunicados/{c.pk}/', settings.DEFAULT_FROM_EMAIL, [u.email],
                          connection=conexion, fail_silently=True)
    return c


def confirmar_comunicado(usuario, comunicado):
    from .models import LecturaComunicado
    lectura = LecturaComunicado.objects.filter(comunicado=comunicado, usuario=usuario).first()
    if lectura is None:
        raise ErrorNegocio('Este comunicado no está dirigido a usted.', 'PERMISO')
    if lectura.confirmado is None:
        lectura.confirmado = timezone.now()
        lectura.save(update_fields=['confirmado'])
        registrar(usuario, 'CONFIRMAR_COMUNICADO', None, {'titulo': comunicado.titulo})
    return lectura
