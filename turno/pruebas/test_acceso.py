"""Pruebas de autenticación y control de acceso (RF-01, RF-08, OWASP A01/A07)."""
import pytest
from django.contrib.auth.hashers import identify_hasher

from turno.models import BitacoraAuditoria

pytestmark = pytest.mark.django_db


def test_contrasena_con_argon2(empleado):
    assert identify_hasher(empleado.usuario.password).algorithm == 'argon2'


@pytest.mark.parametrize('url', ['/portal/', '/supervisor/', '/administrador/'])
def test_vistas_exigen_sesion(client, url):
    r = client.get(url)
    assert r.status_code == 302 and '/login/' in r.url


def test_operario_no_entra_a_supervisor(client, empleado):
    client.force_login(empleado.usuario)
    assert client.get('/supervisor/').status_code == 403
    assert client.get('/administrador/').status_code == 403
    assert client.get('/portal/').status_code == 200


def test_supervisor_no_entra_a_administracion(client, supervisor):
    client.force_login(supervisor)
    assert client.get('/administrador/').status_code == 403
    assert client.get('/supervisor/').status_code == 200


def test_redireccion_por_rol(client, supervisor):
    r = client.post('/login/', {'username': 'supervisor', 'password': 'Clave.Segura.2026'})
    assert r.status_code == 302 and r.url == '/supervisor/'
    assert client.get('/').url == '/supervisor/'


def test_bloqueo_tras_tres_intentos(client, supervisor):
    for _ in range(3):
        client.post('/login/', {'username': 'supervisor', 'password': 'mala'})
    r = client.post('/login/', {'username': 'supervisor', 'password': 'Clave.Segura.2026'})
    assert r.status_code == 200 and r.context['bloqueado']  # aun con la clave correcta
    assert BitacoraAuditoria.objects.filter(accion_realizada='BLOQUEO_CUENTA').exists()


def test_sesion_expira_por_inactividad(settings):
    assert settings.SESSION_COOKIE_AGE == 1800 and settings.SESSION_SAVE_EVERY_REQUEST


def test_portal_muestra_solo_turnos_propios_publicados(client, empleado, companero, catalogo):
    from turno import services as S
    from .conftest import dt
    a = S.asignar_turno('t', empleado, catalogo, dt(0, '08:00'), dt(0, '16:00'))
    S.asignar_turno('t', companero, catalogo, dt(1, '08:00'), dt(1, '16:00'))
    client.force_login(empleado.usuario)
    assert list(client.get('/portal/').context['turnos']) == []  # no publicado aún
    a.publicado = True
    a.save()
    turnos = list(client.get('/portal/').context['turnos'])
    assert turnos == [a]


def test_bitacora_no_editable_desde_admin(client, administrador):
    from django.contrib.admin.sites import site
    from turno.models import BitacoraAuditoria as B
    ma = site._registry[B]
    req = type('R', (), {'user': administrador})()
    assert not ma.has_change_permission(req) and not ma.has_delete_permission(req) and not ma.has_add_permission(req)
