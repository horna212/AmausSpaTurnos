"""Turnos y reglas en tablas con ventanas, comunicados con confirmación de lectura e invitación por WhatsApp."""
import pytest
from django.core import mail

from turno.models import BitacoraAuditoria, Comunicado, Empleado, LecturaComunicado, ReglaNormativa
from turno import services as S
from turno.pruebas.conftest import _empleado

pytestmark = pytest.mark.django_db


# ---------------------------------------------------------------- Turnos y reglas
def test_turnos_y_reglas_se_muestran_como_tablas_con_ventanas(client, administrador, catalogo):
    client.force_login(administrador)
    html = client.get('/administrador/?vista=catalogo').content.decode()
    assert 'name="codigo_turno" value=' not in html  # ya no hay campos abiertos en la tabla
    assert 'id="modalTurno"' in html and 'id="modalRegla"' in html and '+ Nuevo turno' in html
    assert 'Valor inicial' in html


def test_la_tabla_muestra_el_ultimo_cambio_de_una_regla(client, administrador):
    regla = ReglaNormativa.objects.get(codigo='DESCANSO_MIN_HORAS')
    S.actualizar_regla(administrador, regla, '11', 'Prueba')
    client.force_login(administrador)
    html = client.get('/administrador/?vista=catalogo').content.decode()
    assert '11 <span class="text-sm font-normal text-gray-500">h</span>' in html
    assert (administrador.get_full_name() or administrador.username) in html


# ---------------------------------------------------------------- comunicados
@pytest.fixture
def equipo(db):
    return [_empleado(rut, cargo=cargo) for rut, cargo in [('11111111-1', 'Caja'), ('22222222-2', 'Caja'), ('33333333-3', 'Cocina')]]


def test_supervisor_envia_comunicado_al_cargo_y_ve_confirmaciones(client, supervisor, equipo):
    client.force_login(supervisor)
    r = client.post('/comunicados/', {'titulo': 'Inventario el jueves', 'mensaje': 'Llegar 30 min antes.',
                                       'sucursal': 'Local Centro', 'cargo': 'Caja'})
    c = Comunicado.objects.get()
    assert r.url == f'/comunicados/{c.pk}/'
    assert sorted(l.usuario.username for l in c.lecturas.all()) == ['11111111-1', '22222222-2']
    caja = equipo[0].usuario
    assert caja.notificaciones.filter(titulo__startswith='Comunicado').exists()
    client.force_login(caja)
    assert 'Entendido' in client.get(f'/comunicados/{c.pk}/').content.decode()
    client.post(f'/comunicados/{c.pk}/confirmar/')
    assert LecturaComunicado.objects.get(comunicado=c, usuario=caja).confirmado is not None
    client.force_login(supervisor)
    html = client.get(f'/comunicados/{c.pk}/').content.decode()
    assert '1 de 2' in html and 'Pendiente' in html
    assert BitacoraAuditoria.objects.filter(accion_realizada='CONFIRMAR_COMUNICADO').exists()


def test_solo_destinatarios_y_jefaturas_ven_el_comunicado(client, supervisor, equipo):
    c = S.crear_comunicado(supervisor, 'Solo caja', 'Mensaje', 'Local Centro', 'Caja')
    client.force_login(equipo[2].usuario)  # cocina
    assert client.get(f'/comunicados/{c.pk}/').status_code == 404
    assert client.post(f'/comunicados/{c.pk}/confirmar/').status_code == 404
    assert client.post('/comunicados/', {'titulo': 'x', 'mensaje': 'y'}).status_code == 404  # un operario no envía


def test_portal_avisa_comunicados_pendientes(client, supervisor, equipo):
    S.crear_comunicado(supervisor, 'Uniforme nuevo', 'Desde el lunes.')
    client.force_login(equipo[0].usuario)
    html = client.get('/portal/').content.decode()
    assert 'comunicado por confirmar' in html


def test_comunicado_validaciones_y_correo(supervisor, equipo):
    with pytest.raises(S.ErrorNegocio):
        S.crear_comunicado(supervisor, '', 'Mensaje')
    with pytest.raises(S.ErrorNegocio):
        S.crear_comunicado(supervisor, 'Título', 'Mensaje', cargo='Gerencia')  # nadie en el grupo
    equipo[0].email = 'caja@correo.cl'; equipo[0].save()
    equipo[0].usuario.email = 'caja@correo.cl'; equipo[0].usuario.save()
    S.crear_comunicado(supervisor, 'Con correo', 'Mensaje', cargo='Caja', por_correo=True, url_base='http://x/')
    assert [m.to for m in mail.outbox] == [['caja@correo.cl']] and 'http://x/comunicados/' in mail.outbox[0].body


# ---------------------------------------------------------------- invitación por WhatsApp
def test_alta_con_enlace_para_whatsapp_sin_correo(client, administrador):
    client.force_login(administrador)
    client.post('/administrador/', {'action': 'crear', 'rut': '12345678-5', 'nombre_completo': 'Pedro Sin Correo',
                                    'sucursal': 'Local Centro', 'cargo_operativo': 'Caja', 'tipo_jornada': 'FT',
                                    'rol': 'Operario', 'email': '', 'metodo': 'enlace'})
    emp = Empleado.objects.get(rut='12345678-5')
    assert not emp.usuario.has_usable_password() and not emp.usuario.perfil.debe_cambiar_clave
    html = client.get('/administrador/?vista=colaboradores').content.decode()
    assert 'https://wa.me/?text=' in html and '/activar/' in html and 'Compartir por WhatsApp' in html
    assert not mail.outbox


def test_url_publica_reemplaza_localhost_en_los_enlaces(client, supervisor, equipo, settings):
    settings.URL_PUBLICA = 'http://192.168.1.10:8000'
    equipo[0].usuario.email = 'caja@correo.cl'; equipo[0].usuario.save()
    client.force_login(supervisor)
    client.post('/comunicados/', {'titulo': 'Aviso', 'mensaje': 'Texto', 'cargo': 'Caja', 'por_correo': '1'}, HTTP_HOST='localhost:8000')
    assert 'http://192.168.1.10:8000/comunicados/' in mail.outbox[0].body


def test_aviso_si_se_trabaja_por_localhost_sin_url_publica(client, supervisor, settings):
    settings.URL_PUBLICA = ''
    client.force_login(supervisor)
    assert 'URL_PUBLICA' in client.get('/comunicados/', HTTP_HOST='localhost').content.decode()
