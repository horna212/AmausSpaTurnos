"""Pruebas de la regla de domingos, el alta segura de cuentas, el catálogo y las reglas editables,
el perfil y el buzón de avisos."""
import re
from datetime import date, datetime, time, timedelta

import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from turno import services as S
from turno.models import (AsignacionTurno, BitacoraAuditoria, Empleado, Notificacion, PerfilUsuario,
                          ReglaNormativa, TurnoCatalogo)

CLAVE_NUEVA = 'Turnos.Amaus.2027'


def turno_en(empleado, catalogo, dia, hi='08:00', hf='16:00'):
    inicio = timezone.make_aware(datetime.combine(dia, time.fromisoformat(hi)))
    fin = timezone.make_aware(datetime.combine(dia, time.fromisoformat(hf)))
    if fin <= inicio:
        fin += timedelta(days=1)
    return S.asignar_turno('test', empleado, catalogo, inicio, fin)


# ----------------------------------------------------------------------------- regla de domingos
def test_mes_con_cuatro_domingos_bloquea_el_tercero(empleado, catalogo):
    # marzo de 2027: domingos 7, 14, 21 y 28 -> se pueden trabajar 2 y quedan 2 libres
    turno_en(empleado, catalogo, date(2027, 3, 7))
    turno_en(empleado, catalogo, date(2027, 3, 14))
    with pytest.raises(S.ErrorNegocio) as e:
        turno_en(empleado, catalogo, date(2027, 3, 21))
    assert e.value.codigo == 'NORMATIVA' and 'domingos libres en marzo' in e.value.detalles[0]


def test_mes_con_cinco_domingos_permite_tres(empleado, catalogo):
    # mayo de 2027: domingos 2, 9, 16, 23 y 30
    for d in (2, 9, 16):
        turno_en(empleado, catalogo, date(2027, 5, d))
    with pytest.raises(S.ErrorNegocio):
        turno_en(empleado, catalogo, date(2027, 5, 23))


def test_turno_nocturno_del_sabado_cuenta_el_domingo(empleado, catalogo):
    turno_en(empleado, catalogo, date(2027, 3, 7))
    turno_en(empleado, catalogo, date(2027, 3, 14))
    with pytest.raises(S.ErrorNegocio):  # sábado 20 a las 22:00 hasta el domingo 21 a las 06:00
        turno_en(empleado, catalogo, date(2027, 3, 20), '22:00', '06:00')


def test_regla_de_domingos_se_puede_desactivar(empleado, catalogo, administrador):
    S.actualizar_regla(administrador, ReglaNormativa.objects.get(codigo='DOMINGOS_LIBRES_MES'), '0')
    for d in (7, 14, 21, 28):
        turno_en(empleado, catalogo, date(2027, 3, d))
    assert AsignacionTurno.objects.filter(empleado=empleado).count() == 4


# ----------------------------------------------------------------------------- alta segura de cuentas
@pytest.mark.parametrize('rut,esperado', [('12.345.678-5', '12345678-5'), ('11111111-1', '11111111-1'), ('10000013k', '10000013-k'), ('7654321-6', '7654321-6')])
def test_validar_rut_acepta_y_normaliza(rut, esperado):
    assert S.validar_rut(rut) == esperado


@pytest.mark.parametrize('rut', ['12345678-9', 'abc', '123-4', ''])
def test_validar_rut_rechaza(rut):
    with pytest.raises(S.ErrorNegocio):
        S.validar_rut(rut)


def _alta(client, administrador, **extra):
    client.force_login(administrador)
    datos = {'action': 'crear', 'rut': '12.345.678-5', 'nombre_completo': 'Rosa Díaz', 'sucursal': 'Local Centro',
             'cargo_operativo': 'Caja', 'tipo_jornada': 'FT', 'rol': 'Operario', 'email': 'rosa@example.com',
             'metodo': 'invitacion'}
    datos.update(extra)
    return client.post('/administrador/', datos)


def test_alta_con_clave_temporal_obliga_a_cambiarla(client, administrador):
    _alta(client, administrador, metodo='temporal')
    clave = client.session['acceso_generado']['clave']
    assert len(clave) == 12 and client.get('/administrador/').status_code == 200
    assert 'acceso_generado' not in client.session  # se muestra una sola vez
    user = User.objects.get(username='12345678-5')
    assert user.check_password(clave) and user.perfil.debe_cambiar_clave
    client.logout()
    client.post('/login/', {'username': '12345678-5', 'password': clave})
    assert client.get('/portal/')['Location'].endswith('/perfil/clave/')  # no puede usar la plataforma
    r = client.post('/perfil/clave/', {'old_password': clave, 'new_password1': CLAVE_NUEVA, 'new_password2': CLAVE_NUEVA})
    assert r.status_code == 302 and client.get('/portal/').status_code == 200
    user.refresh_from_db()
    assert not user.perfil.debe_cambiar_clave and user.check_password(CLAVE_NUEVA)


def test_alta_con_invitacion_por_correo(client, administrador, mailoutbox):
    _alta(client, administrador)
    user = User.objects.get(username='12345678-5')
    assert not user.has_usable_password()  # nadie conoce una contraseña hasta que el colaborador la crea
    assert len(mailoutbox) == 1 and mailoutbox[0].to == ['rosa@example.com']
    enlace = re.search(r'(/activar/[^/\s]+/[^/\s]+/)', mailoutbox[0].body).group(1)
    client.logout()
    r = client.post(enlace, {'new_password1': CLAVE_NUEVA, 'new_password2': CLAVE_NUEVA})
    assert r.status_code == 302
    user.refresh_from_db()
    assert user.check_password(CLAVE_NUEVA)
    assert client.get(enlace).status_code == 400  # el enlace sirve una sola vez
    assert BitacoraAuditoria.objects.filter(accion_realizada='ACTIVAR_CUENTA').exists()


def test_invitacion_sin_correo_no_crea_nada(client, administrador):
    _alta(client, administrador, email='')
    assert not Empleado.objects.filter(rut='12345678-5').exists()
    assert not User.objects.filter(username='12345678-5').exists()


def test_rut_invalido_no_se_registra(client, administrador):
    _alta(client, administrador, rut='12345678-9', metodo='temporal')
    assert not Empleado.objects.filter(nombre_completo='Rosa Díaz').exists()


def test_restablecer_acceso_invalida_la_clave_anterior(client, administrador, empleado):
    client.force_login(administrador)
    client.post('/administrador/', {'action': 'acceso', 'id_empleado': empleado.pk, 'metodo': 'temporal'})
    empleado.usuario.refresh_from_db()
    assert not empleado.usuario.check_password('Clave.Segura.2026')
    assert empleado.usuario.perfil.debe_cambiar_clave


# ----------------------------------------------------------------------------- catálogo y reglas
def test_catalogo_crear_editar_y_desactivar(client, administrador, empleado):
    client.force_login(administrador)
    client.post('/administrador/turnos/', {'action': 'crear', 'codigo_turno': 'noche', 'hora_inicio': '22:00', 'hora_fin': '06:00'})
    t = TurnoCatalogo.objects.get(codigo_turno='NOCHE')
    assert t.duracion_horas == 8
    client.post('/administrador/turnos/', {'action': 'editar', 'id_turno': t.pk, 'codigo_turno': 'NOCHE',
                                           'hora_inicio': '21:00', 'hora_fin': '05:00'})
    t.refresh_from_db()
    assert t.hora_inicio == time(21, 0)
    client.post('/administrador/turnos/', {'action': 'desactivar', 'id_turno': t.pk})
    t.refresh_from_db()
    assert not t.activo
    with pytest.raises(S.ErrorNegocio):
        turno_en(empleado, t, date(2027, 3, 3), '21:00', '05:00')


def test_catalogo_rechaza_turno_mas_largo_que_el_tope_diario(client, administrador):
    client.force_login(administrador)
    client.post('/administrador/turnos/', {'action': 'crear', 'codigo_turno': 'LARGO', 'hora_inicio': '06:00', 'hora_fin': '20:00'})
    assert not TurnoCatalogo.objects.filter(codigo_turno='LARGO').exists()


def test_turno_en_uso_no_se_elimina(client, administrador, empleado, catalogo):
    turno_en(empleado, catalogo, date(2027, 3, 3))
    client.force_login(administrador)
    client.post('/administrador/turnos/', {'action': 'eliminar', 'id_turno': catalogo.pk})
    assert TurnoCatalogo.objects.filter(pk=catalogo.pk).exists()


def test_editar_regla_con_limites_y_auditoria(client, administrador):
    client.force_login(administrador)
    regla = ReglaNormativa.objects.get(codigo='TOPE_SEMANAL_LEGAL')
    client.post(f'/administrador/reglas/{regla.pk}/', {'valor': '40', 'fuente': 'Ley 21.561, desde el 26-04-2028'})
    regla.refresh_from_db()
    assert regla.valor == 40 and BitacoraAuditoria.objects.filter(accion_realizada='EDITAR_REGLA').exists()
    client.post(f'/administrador/reglas/{regla.pk}/', {'valor': '80'})
    regla.refresh_from_db()
    assert regla.valor == 40  # fuera de rango: no se guarda


def test_solo_el_administrador_edita_reglas(client, supervisor):
    # el catálogo de turnos lo puede editar el supervisor (ver test_catalogo_supervisor.py)
    client.force_login(supervisor)
    assert client.post('/administrador/reglas/1/', {'valor': '30'}).status_code == 403


# ----------------------------------------------------------------------------- perfil y buzón
def test_perfil_guarda_el_tema(client, empleado):
    client.force_login(empleado.usuario)
    client.post('/perfil/', {'tema': 'oscuro'})
    assert PerfilUsuario.objects.get(usuario=empleado.usuario).tema == 'oscuro'
    assert b"var tema = 'oscuro'" in client.get('/perfil/').content


def test_permuta_y_publicacion_llegan_al_buzon(empleado, companero, catalogo, supervisor):
    a = turno_en(empleado, catalogo, date(2027, 3, 3))
    S.publicar_malla(supervisor, date(2027, 3, 1), date(2027, 3, 7))
    assert Notificacion.objects.filter(usuario=empleado.usuario, titulo__startswith='Se publicó').exists()
    a.refresh_from_db()
    S.crear_permuta(empleado.usuario, empleado, a, companero)
    assert Notificacion.objects.filter(usuario=companero.usuario, titulo='Nueva solicitud de permuta').exists()


def test_buzon_solo_muestra_avisos_propios(client, empleado, companero):
    S.notificar([companero.usuario], 'Privado', enlace='/portal/')
    ajeno = Notificacion.objects.get(usuario=companero.usuario)
    client.force_login(empleado.usuario)
    assert client.get(f'/notificaciones/{ajeno.pk}/').status_code == 404
    client.force_login(companero.usuario)
    assert client.get(f'/notificaciones/{ajeno.pk}/')['Location'] == '/portal/'
    ajeno.refresh_from_db()
    assert ajeno.leida


def test_enlace_externo_en_aviso_no_redirige_fuera(client, empleado):
    S.notificar([empleado.usuario], 'Raro', enlace='https://sitio-malicioso.example/')
    n = Notificacion.objects.get(usuario=empleado.usuario)
    client.force_login(empleado.usuario)
    assert client.get(f'/notificaciones/{n.pk}/')['Location'] == '/notificaciones/'


# ----------------------------------------------------------------------------- historial legible
def test_historial_muestra_cambios_legibles_y_filtra(client, administrador, empleado, catalogo):
    from turno import auditoria as AU
    regla = ReglaNormativa.objects.get(codigo='TOPE_FT')
    S.actualizar_regla(administrador, regla, '38')
    turno_en(empleado, catalogo, date(2027, 3, 3))
    filas = AU.preparar(BitacoraAuditoria.objects.all())
    edicion = next(f for f in filas if f['b'].accion_realizada == 'EDITAR_REGLA')
    assert ('Valor', '40.00', '38') in edicion['d']['cambios']
    asignacion = next(f for f in filas if f['b'].accion_realizada == 'ASIGNAR_TURNO')
    assert ('Colaborador', f'{empleado.nombre_completo} ({empleado.rut})') in asignacion['d']['datos']
    assert AU.color_usuario('admin') == AU.color_usuario('admin')  # el color de cada usuario es fijo
    client.force_login(administrador)
    r = client.get('/administrador/', {'vista': 'auditoria', 'categoria': 'configuracion'})
    assert 'Cambió una regla normativa' in r.content.decode() and 'Asignó un turno' not in r.content.decode()


def test_grilla_del_supervisor_recibe_colaboradores_con_tope(client, supervisor, empleado, part_time):
    client.force_login(supervisor)
    r = client.get('/supervisor/', {'sucursal': 'Local Centro'})
    datos = {d['nombre']: d['tope'] for d in r.context['datos_empleados']}
    assert datos[empleado.nombre_completo] == 40 and datos[part_time.nombre_completo] == 20
