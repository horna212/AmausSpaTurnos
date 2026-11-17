"""Pruebas de integración de la API REST, la exclusión horaria y la auditoría (RF-03, RF-07, RNF-05, RNF-09)."""
import pytest

from turno import services as S
from turno.models import AsignacionTurno, BitacoraAuditoria
from .conftest import dt

pytestmark = pytest.mark.django_db


def body(emp, cat, dia, hi, hf):
    return {'empleado_id': str(emp.pk), 'turno_id': cat.pk,
            'inicio': dt(dia, hi).isoformat(), 'fin': dt(dia, hf).isoformat()}


def test_api_rechaza_anonimo(client, empleado, catalogo):
    r = client.post('/api/turnos/', body(empleado, catalogo, 0, '08:00', '16:00'), content_type='application/json')
    assert r.status_code == 403


def test_api_rechaza_operario(client, empleado, catalogo):
    client.force_login(empleado.usuario)
    r = client.get('/api/turnos/')
    assert r.status_code == 403


def test_asignar_turno_crea_y_audita(cliente_supervisor, empleado, catalogo):
    r = cliente_supervisor.post('/api/turnos/', body(empleado, catalogo, 0, '08:00', '16:00'), content_type='application/json')
    assert r.status_code == 201
    assert AsignacionTurno.objects.count() == 1
    assert BitacoraAuditoria.objects.filter(accion_realizada='ASIGNAR_TURNO', id_usuario='supervisor').exists()


def test_asignar_por_fecha_con_catalogo(cliente_supervisor, empleado, catalogo):
    r = cliente_supervisor.post('/api/turnos/', {'empleado_id': str(empleado.pk), 'turno_id': catalogo.pk,
                                                 'fecha_ejecucion': dt(0, '08:00').date().isoformat()},
                                content_type='application/json')
    assert r.status_code == 201


def test_bloqueo_normativo_403(cliente_supervisor, empleado, catalogo):
    cliente_supervisor.post('/api/turnos/', body(empleado, catalogo, 0, '15:00', '23:00'), content_type='application/json')
    r = cliente_supervisor.post('/api/turnos/', body(empleado, catalogo, 1, '08:00', '16:00'), content_type='application/json')
    assert r.status_code == 403 and r.json()['error'] == 'Bloqueo Normativo DT'


def test_traslape_bloqueado_por_postgresql(empleado, catalogo):
    """La restricción EXCLUDE impide el traslape aunque se salte el motor de reglas."""
    from django.db import IntegrityError, transaction
    AsignacionTurno.objects.create(empleado=empleado, turno=catalogo, fecha_ejecucion=dt(0, '08:00').date(),
                                   rango_efectivo=(dt(0, '08:00'), dt(0, '16:00')))
    with pytest.raises(IntegrityError), transaction.atomic():
        AsignacionTurno.objects.create(empleado=empleado, turno=catalogo, fecha_ejecucion=dt(0, '08:00').date(),
                                       rango_efectivo=(dt(0, '12:00'), dt(0, '20:00')))


def test_mover_turno_api_y_conflicto(cliente_supervisor, empleado, catalogo):
    a = S.asignar_turno('t', empleado, catalogo, dt(0, '08:00'), dt(0, '16:00'))
    r = cliente_supervisor.patch(f'/api/turnos/{a.pk}/', {'inicio': dt(0, '09:00').isoformat(), 'fin': dt(0, '17:00').isoformat()},
                                 content_type='application/json')
    assert r.status_code == 200
    r = cliente_supervisor.patch(f'/api/turnos/{a.pk}/', {'inicio': dt(0, '06:00').isoformat(), 'fin': dt(0, '18:00').isoformat()},
                                 content_type='application/json')
    assert r.status_code == 403  # 12 h > tope diario


def test_listar_eventos_para_fullcalendar(cliente_supervisor, empleado, catalogo):
    S.asignar_turno('t', empleado, catalogo, dt(0, '08:00'), dt(0, '16:00'))
    r = cliente_supervisor.get('/api/turnos/', {'start': dt(-1, '00:00').isoformat(), 'end': dt(6, '00:00').isoformat(),
                                                'sucursal': 'Local Centro'})
    assert r.status_code == 200 and len(r.json()) == 1


def test_publicar_y_editar_publicado_queda_auditado(cliente_supervisor, empleado, catalogo):
    a = S.asignar_turno('t', empleado, catalogo, dt(0, '08:00'), dt(0, '16:00'))
    r = cliente_supervisor.post('/api/publicar/', {'desde': str(dt(0, '08:00').date()), 'hasta': str(dt(6, '08:00').date())},
                                content_type='application/json')
    assert r.status_code == 200
    a.refresh_from_db()
    assert a.publicado
    cliente_supervisor.patch(f'/api/turnos/{a.pk}/', {'inicio': dt(0, '09:00').isoformat(), 'fin': dt(0, '17:00').isoformat()},
                             content_type='application/json')
    assert BitacoraAuditoria.objects.filter(accion_realizada='EDITAR_TURNO_PUBLICADO').exists()


def test_eliminar_turno(cliente_supervisor, empleado, catalogo):
    a = S.asignar_turno('t', empleado, catalogo, dt(0, '08:00'), dt(0, '16:00'))
    assert cliente_supervisor.delete(f'/api/turnos/{a.pk}/').status_code == 204
    assert not AsignacionTurno.objects.exists()


def test_cobertura(cliente_supervisor, empleado, companero, catalogo):
    S.asignar_turno('t', empleado, catalogo, dt(0, '08:00'), dt(0, '16:00'))
    d = str(dt(0, '08:00').date())
    r = cliente_supervisor.get('/api/cobertura/', {'desde': d, 'hasta': d})
    assert r.json()[0]['estado'] == 'Subcobertura crítica'


def test_exportar_csv(cliente_supervisor, empleado, catalogo):
    S.asignar_turno('t', empleado, catalogo, dt(0, '08:00'), dt(0, '16:00'))
    d = str(dt(0, '08:00').date())
    r = cliente_supervisor.get('/reportes/turnos.csv', {'desde': d, 'hasta': d})
    assert r.status_code == 200 and empleado.rut in r.content.decode('utf-8')
