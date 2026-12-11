"""Importación masiva de colaboradores, correo que falla y revisión previa a una prueba real."""
import io

import pytest
from django.contrib.auth.models import User
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command

from turno.models import BitacoraAuditoria, Empleado

pytestmark = pytest.mark.django_db
URL = '/administrador/colaboradores/importar/'


def planilla_xlsx(filas):
    from openpyxl import Workbook
    libro = Workbook(); hoja = libro.active
    hoja.append(['RUT', 'Nombre completo', 'Sucursal', 'Cargo', 'Jornada', 'Correo', 'Rol'])
    for f in filas:
        hoja.append(f)
    salida = io.BytesIO(); libro.save(salida)
    return SimpleUploadedFile('personal.xlsx', salida.getvalue())


FILAS = [
    ['11111111-1', 'Ana Prueba', 'Local Norte', 'Caja', 'FT', 'ana@correo.cl', 'Operario'],
    ['12345678-5', 'Bruno Prueba', 'Local Norte', 'Cocina', 'PT30', '', ''],
    ['22222222-2', 'Carla Prueba', 'Local Norte', 'Salón', 'Part-Time (20 hrs)', 'carla@correo.cl', 'supervisor'],
    ['12345678-9', 'RUT malo', 'Local Norte', 'Caja', 'FT', '', ''],
    ['11111111-1', 'Ana Repetida', 'Local Norte', 'Caja', 'FT', '', ''],
    ['33333333-3', 'Sin jornada', 'Local Norte', 'Caja', 'nocturna', '', ''],
]


def test_revisar_no_guarda_y_muestra_errores_por_fila(client, administrador):
    client.force_login(administrador)
    client.post(URL, {'action': 'revisar', 'archivo': planilla_xlsx(FILAS)})
    previa = client.session['importacion']
    assert [v['rut'] for v in previa['validas']] == ['11111111-1', '12345678-5', '22222222-2']
    errores = {e['fila']: ' '.join(e['errores']) for e in previa['errores']}
    assert 'dígito verificador' in errores[5] and 'repetido' in errores[6] and 'Jornada' in errores[7]
    assert not Empleado.objects.filter(nombre_completo__endswith='Prueba').exists()
    html = client.get('/administrador/?vista=colaboradores').content.decode()
    assert 'Importar 3 colaboradores' in html and 'Fila 5' in html


def test_confirmar_crea_cuentas_e_invitaciones(client, administrador):
    client.force_login(administrador)
    client.post(URL, {'action': 'revisar', 'archivo': planilla_xlsx(FILAS)})
    client.post(URL, {'action': 'confirmar'})
    ana = Empleado.objects.get(rut='11111111-1')
    assert ana.usuario.username == '11111111-1' and not ana.usuario.has_usable_password()
    assert Empleado.objects.get(rut='22222222-2').usuario.groups.filter(name='Supervisor').exists()
    bruno = Empleado.objects.get(rut='12345678-5')
    assert bruno.tipo_jornada == 'PT30' and bruno.usuario.perfil.debe_cambiar_clave
    assert sorted(m.to[0] for m in mail.outbox) == ['ana@correo.cl', 'carla@correo.cl']
    resultado = client.get('/administrador/?vista=colaboradores').content.decode()
    assert 'Contraseña temporal' in resultado and 'solo esta vez' in resultado
    assert 'solo esta vez' not in client.get('/administrador/?vista=colaboradores').content.decode()  # se muestra una vez
    assert BitacoraAuditoria.objects.filter(accion_realizada='IMPORTAR_COLABORADORES').exists()
    assert BitacoraAuditoria.objects.filter(accion_realizada='CREAR_COLABORADOR').count() == 3


def test_csv_con_punto_y_coma_y_encabezados_con_tildes(client, administrador):
    client.force_login(administrador)
    contenido = 'RUT;Nombre completo;Sucursal;Cargo;Tipo de jornada;Correo electrónico\n44444444-4;Diego Csv;Local Sur;Caja;PT20;\n'
    client.post(URL, {'action': 'revisar', 'archivo': SimpleUploadedFile('p.csv', contenido.encode('utf-8-sig'))})
    client.post(URL, {'action': 'confirmar'})
    assert Empleado.objects.get(rut='44444444-4').tipo_jornada == 'PT20'


@pytest.mark.parametrize('archivo,mensaje', [
    (SimpleUploadedFile('x.csv', b'a;b;c\n1;2;3\n'), 'encabezados'),
    (SimpleUploadedFile('x.xlsx', b'PK\x03\x04basura'), 'No se pudo leer'),
])
def test_archivos_invalidos(client, administrador, archivo, mensaje):
    client.force_login(administrador)
    r = client.post(URL, {'action': 'revisar', 'archivo': archivo}, follow=True)
    assert mensaje in r.content.decode() and 'importacion' not in client.session


def test_plantilla_y_permisos(client, administrador, supervisor):
    client.force_login(administrador)
    r = client.get('/administrador/colaboradores/plantilla.xlsx')
    assert r.status_code == 200 and r.content[:2] == b'PK'
    client.force_login(supervisor)
    assert client.post(URL, {'action': 'cancelar'}).status_code == 403


def test_si_el_correo_falla_la_cuenta_se_crea_y_se_muestra_el_enlace(client, administrador, settings):
    settings.EMAIL_BACKEND = 'turno.pruebas.test_importacion.CorreoCaido'
    client.force_login(administrador)
    client.post(URL, {'action': 'revisar', 'archivo': planilla_xlsx([FILAS[0]])})
    client.post(URL, {'action': 'confirmar'})
    html = client.get('/administrador/?vista=colaboradores').content.decode()
    assert Empleado.objects.filter(rut='11111111-1').exists()
    assert 'No se pudo enviar el correo' in html and '/activar/' in html


class CorreoCaido:
    def __init__(self, *a, **k):
        pass

    def open(self):
        pass

    def close(self):
        pass

    def send_messages(self, mensajes):
        raise ConnectionRefusedError('sin servidor de correo')


def test_revisar_prueba_detecta_cuentas_demo(administrador):
    administrador.set_password('Amaus.2026!'); administrador.save()
    salida = io.StringIO()
    call_command('revisar_prueba', stdout=salida)
    assert 'clave pública' in salida.getvalue()
    salida = io.StringIO()
    call_command('revisar_prueba', '--desactivar-demo', stdout=salida)  # sin otro administrador no se bloquea
    administrador.refresh_from_db()
    assert administrador.has_usable_password() and 'createsuperuser' in salida.getvalue()
    User.objects.create_superuser('jefa', 'jefa@correo.cl', 'Otra.Clave.Segura.2026')
    call_command('revisar_prueba', '--desactivar-demo', stdout=io.StringIO())
    administrador.refresh_from_db()
    assert not administrador.has_usable_password()


def test_enlace_de_invitacion_se_abre_fuera_de_la_sesion_del_administrador(client, administrador, empleado):
    from django.contrib.auth.tokens import default_token_generator
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode
    usuario = empleado.usuario
    usuario.set_unusable_password(); usuario.save()
    url = f'/activar/{urlsafe_base64_encode(force_bytes(usuario.pk))}/{default_token_generator.make_token(usuario)}/'
    client.force_login(administrador)
    html = client.get(url).content.decode()
    assert 'Activa tu cuenta' in html and 'Se cerró la sesión' in html
    assert 'Historial de auditoría' not in html  # sin el menú del administrador
    assert '_auth_user_id' not in client.session
