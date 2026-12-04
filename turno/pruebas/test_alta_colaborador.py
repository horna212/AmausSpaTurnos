import pytest
from django.contrib.auth.models import User

from turno.models import BitacoraAuditoria, Empleado

pytestmark = pytest.mark.django_db


@pytest.fixture
def alta(client, administrador):
    client.force_login(administrador)

    def enviar(**cambios):
        datos = {
            'action': 'crear', 'rut': '12.345.678-5', 'nombre_completo': ' María José O’Neill ',
            'sucursal': ' Local Centro ', 'cargo_operativo': 'Caja', 'tipo_jornada': 'FT',
        }
        return client.post('/administrador/', {**datos, **cambios})

    return enviar


def test_alta_normaliza_rut_y_permite_registrar_sin_cuenta(alta):
    r = alta(rut=' 12.345.678-5 ')
    assert r.status_code == 302
    colaborador = Empleado.objects.get(rut='12345678-5')
    assert colaborador.nombre_completo == 'María José O’Neill'
    assert colaborador.sucursal == 'Local Centro'
    assert colaborador.usuario is None
    assert colaborador.estado_activo


def test_alta_crea_cuenta_con_rol_y_registra_auditoria(alta):
    clave = 'Bodega.verano.537'
    assert alta(rut='10000013k', rol='Supervisor', password=clave).status_code == 302
    cuenta = Empleado.objects.get(rut='10000013-K').usuario
    assert cuenta.username == '10000013-k'
    assert cuenta.check_password(clave)
    assert list(cuenta.groups.values_list('name', flat=True)) == ['Supervisor']
    auditoria = BitacoraAuditoria.objects.get(accion_realizada='CREAR_COLABORADOR')
    assert auditoria.valor_nuevo['cuenta'] is True
    assert 'password' not in auditoria.valor_nuevo


@pytest.mark.parametrize(
    'campo,valor',
    [
        ('rut', '12345678-9'), ('rut', '12abc345-5'), ('nombre_completo', '1234'),
        ('sucursal', '   '), ('cargo_operativo', 'A' * 101), ('tipo_jornada', 'Completa'),
        ('rol', 'Rol inventado'), ('password', '12345678'),
    ],
)
def test_alta_rechaza_datos_invalidos_y_conserva_campos(alta, campo, valor):
    r = alta(**{campo: valor})
    assert r.status_code == 200
    assert campo in r.context['form_crear'].errors
    assert b'Revisa los campos indicados' in r.content
    if campo != 'nombre_completo':
        assert 'María José O’Neill' in r.content.decode()
    if campo == 'password':
        assert b'name="password" value=' not in r.content
    assert not Empleado.objects.exists()
    assert not BitacoraAuditoria.objects.filter(accion_realizada='CREAR_COLABORADOR').exists()


def test_alta_detecta_rut_duplicado_guardado_con_otro_formato(alta):
    Empleado.objects.create(rut='10.000.013-k', nombre_completo='Colaborador anterior')
    r = alta(rut='10000013-K')
    assert 'Ya existe un colaborador con este RUT.' in r.context['form_crear'].errors['rut']
    assert Empleado.objects.count() == 1


def test_alta_con_cuenta_existente_no_deja_ficha_a_medias(alta):
    User.objects.create(username='10000013-K')
    r = alta(rut='10000013-k', password='Bodega.verano.537')
    assert 'Ya existe una cuenta con este RUT.' in r.context['form_crear'].errors['rut']
    assert not Empleado.objects.exists()
