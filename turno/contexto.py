"""Datos comunes a todas las plantillas: tema elegido y avisos sin leer del buzón."""
from .permisos import roles_de


def interfaz_usuario(request):
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return {'tema': '', 'avisos_sin_leer': 0, 'plantilla_base': 'turno/base_publica.html'}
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
    }
