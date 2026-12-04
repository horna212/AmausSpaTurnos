"""RBAC (RF-01, OWASP A01): los permisos se verifican en el servidor, no solo en la interfaz."""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission


def roles_de(user):
    if not user.is_authenticated:
        return set()
    roles = set(user.groups.values_list('name', flat=True))
    if user.is_superuser:
        roles.add('Administrador')
    return roles


def tiene_rol(user, *roles):
    return bool(roles_de(user) & set(roles))


def rol_requerido(*roles):
    def deco(vista):
        @login_required
        @wraps(vista)
        def envuelta(request, *args, **kwargs):
            if not tiene_rol(request.user, *roles):
                raise PermissionDenied('No tiene permisos para acceder a esta sección.')
            return vista(request, *args, **kwargs)
        return envuelta
    return deco


def destino_por_rol(user):
    r = roles_de(user)
    if 'Administrador' in r:
        return 'panel-administrador'
    if 'Supervisor' in r:
        return 'inicio-supervisor'
    return 'portal-movil'


class EsJefatura(BasePermission):
    message = 'Requiere rol Supervisor o Administrador.'

    def has_permission(self, request, view):
        return tiene_rol(request.user, 'Supervisor', 'Administrador')


class EsOperario(BasePermission):
    message = 'Requiere rol Operario con ficha de colaborador.'

    def has_permission(self, request, view):
        return tiene_rol(request.user, 'Operario') and hasattr(request.user, 'empleado')
