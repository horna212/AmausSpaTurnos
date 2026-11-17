"""Pruebas del flujo de permutas con doble confirmación y jefatura (RF-09, RF-10, RF-12)."""
import pytest

from turno import services as S
from turno.models import SolicitudPermuta
from .conftest import dt, _empleado

pytestmark = pytest.mark.django_db


@pytest.fixture
def turno_emisor(empleado, catalogo):
    a = S.asignar_turno('t', empleado, catalogo, dt(2, '08:00'), dt(2, '16:00'))
    a.publicado = True
    a.save()
    return a


def test_flujo_completo_aprobado(client, empleado, companero, turno_emisor, supervisor):
    client.force_login(empleado.usuario)
    client.post('/permutas/solicitar/', {'asignacion': turno_emisor.pk, 'receptor': companero.pk})
    s = SolicitudPermuta.objects.get()
    assert s.estado == 'PENDIENTE_PAR'

    client.force_login(companero.usuario)
    client.post(f'/permutas/{s.pk}/responder/', {'acepta': '1'})
    s.refresh_from_db()
    assert s.estado == 'PENDIENTE_JEFATURA'

    client.force_login(supervisor)
    client.post(f'/permutas/{s.pk}/resolver/', {'aprobar': '1'})
    s.refresh_from_db()
    turno_emisor.refresh_from_db()
    assert s.estado == 'APROBADA' and turno_emisor.empleado == companero


def test_rechazo_exige_motivo(empleado, companero, turno_emisor, supervisor):
    s = S.crear_permuta('t', empleado, turno_emisor, companero)
    S.responder_permuta('t', s, companero, True)
    with pytest.raises(S.ErrorNegocio):
        S.resolver_permuta(supervisor, s, False, '')
    s = S.resolver_permuta(supervisor, s, False, 'Falta personal en caja')
    assert s.estado == 'RECHAZADA' and s.motivo_rechazo_jefatura


def test_receptor_rechaza(empleado, companero, turno_emisor):
    s = S.crear_permuta('t', empleado, turno_emisor, companero)
    assert S.responder_permuta('t', s, companero, False).estado == 'CANCELADA'


def test_solo_mismo_cargo(empleado, turno_emisor):
    otro = _empleado('44444444-4', cargo='Caja')
    with pytest.raises(S.ErrorNegocio):
        S.crear_permuta('t', empleado, turno_emisor, otro)


def test_no_puede_ofrecer_turno_ajeno(empleado, companero, turno_emisor):
    with pytest.raises(S.ErrorNegocio):
        S.crear_permuta('t', companero, turno_emisor, empleado)


def test_aceptacion_bloqueada_por_regla_del_receptor(empleado, companero, catalogo, turno_emisor):
    # el receptor ya trabaja hasta las 23:00 del día anterior: no tendría 12 h de descanso
    S.asignar_turno('t', companero, catalogo, dt(1, '15:00'), dt(1, '23:00'))
    s = S.crear_permuta('t', empleado, turno_emisor, companero)
    s = S.responder_permuta('t', s, companero, True)
    assert s.estado == 'RECHAZADA' and 'Bloqueo normativo' in s.motivo_rechazo_jefatura
