from datetime import datetime, timedelta

import pytest
from django.contrib.auth.models import Group, User
from django.utils import timezone

from turno.models import Empleado, TurnoCatalogo


def dt(dia, hora):
    """Fecha y hora local (America/Santiago) a partir de un lunes de referencia futuro."""
    base = timezone.localdate() + timedelta(days=(7 - timezone.localdate().weekday()) + 7)  # lunes de la semana subsiguiente
    return timezone.make_aware(datetime.combine(base + timedelta(days=dia), datetime.strptime(hora, '%H:%M').time()))


@pytest.fixture
def catalogo(db):
    return TurnoCatalogo.objects.create(codigo_turno='APERTURA', hora_inicio='08:00', hora_fin='16:00')


def _empleado(rut, jornada='FT', cargo='Cocina', sucursal='Local Centro', con_usuario=True):
    emp = Empleado.objects.create(rut=rut, nombre_completo=f'Colaborador {rut}', sucursal=sucursal,
                                  cargo_operativo=cargo, tipo_jornada=jornada)
    if con_usuario:
        u = User.objects.create_user(username=rut, password='Clave.Segura.2026')
        u.groups.add(Group.objects.get(name='Operario'))
        emp.usuario = u
        emp.save()
    return emp


@pytest.fixture
def empleado(db):
    return _empleado('11111111-1')


@pytest.fixture
def companero(db):
    return _empleado('22222222-2')


@pytest.fixture
def part_time(db):
    return _empleado('33333333-3', jornada='PT20')


def _usuario(nombre, rol):
    u = User.objects.create_user(username=nombre, password='Clave.Segura.2026')
    u.groups.add(Group.objects.get(name=rol))
    return u


@pytest.fixture
def supervisor(db):
    return _usuario('supervisor', 'Supervisor')


@pytest.fixture
def administrador(db):
    return _usuario('admin', 'Administrador')


@pytest.fixture
def cliente_supervisor(client, supervisor):
    client.force_login(supervisor)
    return client


@pytest.fixture(autouse=True)
def _doble_factor_opcional(settings):
    """Las pruebas anteriores entran con force_login; la obligatoriedad se prueba en test_seguridad_cuentas.py."""
    settings.DOBLE_FACTOR_OBLIGATORIO = False
