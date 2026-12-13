"""Datos comunes a todas las plantillas: tema elegido y avisos sin leer del buzón."""
from .permisos import roles_de


def _marca():
    """Diseño de marca aplicado (o el original de Amaus si no hay ninguno)."""
    from django.db import DatabaseError
    from .marcas import activa, variables
    try:
        m = activa()
    except DatabaseError:  # base de datos sin la migración de diseños: se usa el diseño original
        m = None
    return {'marca': m, 'nombre_app': m.nombre_app if m else 'Amaus Turnos',
            'empresa_app': (m.empresa if m else 'Amaus SpA') or '',
            'marca_vars': variables(m) if m else None,
            'tema_forzado': m.modo if m and m.modo != 'libre' else ''}


def _comunicados_pendientes(user):
    from django.db import DatabaseError
    try:
        return user.lecturas_comunicados.filter(confirmado__isnull=True).count()
    except DatabaseError:  # base de datos sin la migración de comunicados
        return 0


def interfaz_usuario(request):
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return {'tema': '', 'avisos_sin_leer': 0, 'plantilla_base': 'turno/base_publica.html', **_marca()}
    perfil = getattr(user, 'perfil', None)
    roles = roles_de(user)
    jefatura = bool(roles & {'Supervisor', 'Administrador'})
    empleado = getattr(user, 'empleado', None)
    por_responder = 0
    if not jefatura and empleado is not None:
        from .models import SolicitudPermuta
        por_responder = SolicitudPermuta.objects.filter(receptor=empleado, estado='PENDIENTE_PAR').count()
    return {
        'tema': perfil.tema if perfil else 'sistema',
        'avisos_sin_leer': user.notificaciones.filter(leida=False).count(),
        'roles_usuario': roles,
        # perfil y avisos usan el mismo marco que el resto de la vista del rol: menú lateral o app de celular
        'plantilla_base': 'turno/base_panel.html' if jefatura else 'turno/base_movil.html',
        'permutas_por_responder': por_responder,
        'comunicados_pendientes': _comunicados_pendientes(user),
        **_marca(),
    }
