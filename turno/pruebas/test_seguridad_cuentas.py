"""Verificación en dos pasos (TOTP + códigos de respaldo) y recuperación de contraseña por correo."""
import re
import time

import pytest
from django.contrib.auth.models import Group, User
from django.core import mail

from turno import doble_factor as DF
from turno.models import BitacoraAuditoria, DobleFactor, IntentoAcceso

CLAVE = 'Clave.Segura.2026'


@pytest.fixture(autouse=True)
def _limpiar_cache():
    from django.core.cache import cache
    cache.clear()  # el límite de solicitudes de recuperación se guarda en la caché
NUEVA = 'Turnos.Amaus.2027'


def codigo_actual(secreto, desfase=0):
    return DF.codigo_totp(secreto, DF.paso_actual() + desfase)


def con_doble_factor(user):
    secreto = DF.nuevo_secreto()
    codigos = DF.activar(user, secreto, codigo_actual(secreto))
    DobleFactor.objects.filter(usuario=user).update(ultimo_paso=0)  # permite usar de nuevo el código actual en la prueba
    return secreto, codigos


# ----------------------------------------------------------------------------- TOTP
def test_totp_vector_de_la_rfc_6238():
    # RFC 6238, anexo B: clave ASCII "12345678901234567890", t = 59 s -> 94287082 (8 dígitos) -> 287082 (6 dígitos)
    import base64
    secreto = base64.b32encode(b'12345678901234567890').decode()
    assert DF.codigo_totp(secreto, 59 // 30) == '287082'


def test_codigo_no_se_puede_reutilizar(administrador):
    secreto, _ = con_doble_factor(administrador)
    c = codigo_actual(secreto)
    assert DF.verificar(administrador, c) == 'app'
    assert DF.verificar(administrador, c) is None  # mismo código: rechazado (repetición)


def test_codigo_de_respaldo_sirve_una_vez(administrador):
    _, codigos = con_doble_factor(administrador)
    assert len(codigos) == 10
    assert DF.verificar(administrador, codigos[0].upper()) == 'respaldo'
    assert DF.verificar(administrador, codigos[0]) is None
    assert len(DF.activo(administrador).codigos_respaldo) == 9
    assert codigos[1] not in str(DF.activo(administrador).codigos_respaldo)  # se guardan como hash


# ----------------------------------------------------------------------------- inicio de sesión en dos pasos
def test_login_pide_codigo_y_luego_abre_sesion(client, administrador):
    secreto, _ = con_doble_factor(administrador)
    r = client.post('/login/', {'username': 'admin', 'password': CLAVE})
    assert r.url == '/login/verificar/'
    assert '_auth_user_id' not in client.session  # la contraseña sola no abre la sesión
    r = client.post('/login/verificar/', {'codigo': '000000' if codigo_actual(secreto) != '000000' else '111111'})
    assert 'Código incorrecto' in r.content.decode()
    r = client.post('/login/verificar/', {'codigo': codigo_actual(secreto)})
    assert r.status_code == 302 and client.session['_auth_user_id'] == str(administrador.pk)


def test_cinco_codigos_erroneos_bloquean_la_cuenta(client, administrador):
    secreto, _ = con_doble_factor(administrador)
    malo = '123456' if codigo_actual(secreto) != '123456' else '654321'
    client.post('/login/', {'username': 'admin', 'password': CLAVE})
    for _ in range(5):
        r = client.post('/login/verificar/', {'codigo': malo})
    assert r.url == '/login/'
    assert IntentoAcceso.objects.get(usuario='admin').bloqueado_hasta is not None
    assert BitacoraAuditoria.objects.filter(accion_realizada='BLOQUEO_DOBLE_FACTOR').exists()


def test_verificacion_vence_a_los_cinco_minutos(client, administrador):
    con_doble_factor(administrador)
    client.post('/login/', {'username': 'admin', 'password': CLAVE})
    s = client.session
    s['2fa'] = {**s['2fa'], 't': int(time.time()) - 301}
    s.save()
    assert client.get('/login/verificar/').url == '/login/'


def test_operario_sin_doble_factor_entra_directo(client, empleado):
    r = client.post('/login/', {'username': empleado.usuario.username, 'password': CLAVE})
    assert r.url == '/portal/'


# ----------------------------------------------------------------------------- obligatoriedad y configuración
def test_admin_y_supervisor_deben_configurarlo(client, settings, supervisor):
    settings.DOBLE_FACTOR_OBLIGATORIO = True
    client.force_login(supervisor)
    assert client.get('/supervisor/').url == '/perfil/doble-factor/'
    r = client.get('/perfil/doble-factor/')
    assert r.status_code == 200 and 'otpauth://totp/' in r.content.decode()
    secreto = client.session['2fa_secreto']
    client.post('/perfil/doble-factor/', {'action': 'activar', 'codigo': codigo_actual(secreto)})
    html = client.get('/perfil/doble-factor/').content.decode()
    assert len(re.findall(r'[0-9a-f]{4}-[0-9a-f]{4}', html)) == 10  # códigos de respaldo, mostrados una vez
    assert client.get('/supervisor/').status_code == 200
    assert not re.findall(r'[0-9a-f]{4}-[0-9a-f]{4}', client.get('/perfil/doble-factor/').content.decode())


def test_activar_con_codigo_erroneo_no_activa(client, supervisor):
    client.force_login(supervisor)
    client.get('/perfil/doble-factor/')
    client.post('/perfil/doble-factor/', {'action': 'activar', 'codigo': '12'})
    assert not DobleFactor.objects.filter(usuario=supervisor, activo=True).exists()


def test_cambiar_clave_exige_el_codigo(client, administrador):
    secreto, _ = con_doble_factor(administrador)
    client.force_login(administrador)
    datos = {'old_password': CLAVE, 'new_password1': NUEVA, 'new_password2': NUEVA}
    client.post('/perfil/clave/', {**datos, 'codigo': '999999' if codigo_actual(secreto) != '999999' else '888888'})
    administrador.refresh_from_db()
    assert administrador.check_password(CLAVE)
    client.post('/perfil/clave/', {**datos, 'codigo': codigo_actual(secreto)})
    administrador.refresh_from_db()
    assert administrador.check_password(NUEVA)


def test_comando_de_emergencia(administrador):
    from django.core.management import call_command
    con_doble_factor(administrador)
    call_command('reiniciar_doble_factor', 'admin')
    assert not DobleFactor.objects.filter(usuario=administrador).exists()
    assert BitacoraAuditoria.objects.filter(accion_realizada='REINICIAR_DOBLE_FACTOR').exists()


# ----------------------------------------------------------------------------- recuperación por correo
def _enlace(correo):
    return re.search(r'http://testserver(/recuperar/\S+/)', correo.body).group(1)


def test_recuperar_misma_respuesta_exista_o_no(client, administrador):
    administrador.email = 'admin@amaus.cl'
    administrador.save()
    a = client.post('/recuperar/', {'identificador': 'admin@amaus.cl'}).content
    b = client.post('/recuperar/', {'identificador': 'nadie@amaus.cl'}).content
    assert a == b and len(mail.outbox) == 1


def test_recuperar_con_doble_factor_pide_codigo(client, administrador):
    administrador.email = 'admin@amaus.cl'
    administrador.save()
    secreto, codigos = con_doble_factor(administrador)
    client.post('/recuperar/', {'identificador': 'admin'})
    url = _enlace(mail.outbox[0])
    # solo con el correo no basta
    client.post(url, {'new_password1': NUEVA, 'new_password2': NUEVA, 'codigo': ''})
    administrador.refresh_from_db()
    assert administrador.check_password(CLAVE)
    # con un código de respaldo sí
    r = client.post(url, {'new_password1': NUEVA, 'new_password2': NUEVA, 'codigo': codigos[0]})
    administrador.refresh_from_db()
    assert r.url == '/login/' and administrador.check_password(NUEVA)
    assert 'se restableció' in mail.outbox[-1].subject
    assert client.get(url).status_code == 400  # el enlace ya no sirve


def test_enlace_de_recuperacion_vence(client, administrador, settings):
    administrador.email = 'admin@amaus.cl'
    administrador.save()
    client.post('/recuperar/', {'identificador': 'admin'})
    url = _enlace(mail.outbox[0])
    settings.RECUPERACION_MINUTOS = -1
    assert client.get(url).status_code == 400


def test_limite_de_solicitudes(client, administrador):
    from django.core.cache import cache
    cache.clear()
    administrador.email = 'admin@amaus.cl'
    administrador.save()
    for _ in range(5):
        client.post('/recuperar/', {'identificador': 'admin'})
    assert len(mail.outbox) == 3
