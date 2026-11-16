from django.apps import AppConfig
from django.db.models.signals import post_migrate

ROLES = ('Administrador', 'Supervisor', 'Operario')


def crear_roles_y_reglas(sender, **kwargs):
    """Crea los grupos de roles (RBAC) y las reglas normativas por defecto después de migrar."""
    from django.contrib.auth.models import Group
    from .models import ReglaNormativa
    from .services import REGLAS_POR_DEFECTO
    for rol in ROLES:
        Group.objects.get_or_create(name=rol)
    for codigo, (valor, descripcion, fuente) in REGLAS_POR_DEFECTO.items():
        ReglaNormativa.objects.get_or_create(codigo=codigo, defaults={
            'valor': valor, 'descripcion': descripcion, 'fuente': fuente})


class TurnoConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'turno'

    def ready(self):
        post_migrate.connect(crear_roles_y_reglas, sender=self)
