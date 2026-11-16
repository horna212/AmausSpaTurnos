"""Pruebas unitarias del MotorReglasDT (RF-04, RF-05, RNF-10)."""
import pytest

from turno import services as S
from turno.models import ReglaNormativa
from .conftest import dt

pytestmark = pytest.mark.django_db


def asignar(emp, cat, dia, hi, hf):
    return S.asignar_turno('test', emp, cat, dt(dia, hi), dt(dia, hf))


def test_reglas_por_defecto_cargadas():
    assert ReglaNormativa.objects.get(codigo='DESCANSO_MIN_HORAS').valor == 12
    assert ReglaNormativa.objects.get(codigo='TOPE_SEMANAL_LEGAL').valor == 42


def test_descanso_respecto_turno_anterior(empleado, catalogo):
    asignar(empleado, catalogo, 0, '15:00', '23:00')
    ok, msg = S.MotorReglasDT.validar_descanso(empleado, dt(1, '08:00'), dt(1, '16:00'))
    assert not ok and 'anterior' in msg  # solo 9 h de descanso


def test_descanso_respecto_turno_siguiente(empleado, catalogo):
    asignar(empleado, catalogo, 1, '08:00', '16:00')
    ok, msg = S.MotorReglasDT.validar_descanso(empleado, dt(0, '15:00'), dt(0, '23:00'))
    assert not ok and 'siguiente' in msg


def test_descanso_exacto_de_12_horas_es_valido(empleado, catalogo):
    asignar(empleado, catalogo, 0, '12:00', '20:00')
    ok, _ = S.MotorReglasDT.validar_descanso(empleado, dt(1, '08:00'), dt(1, '16:00'))
    assert ok


def test_tope_diario_10_horas():
    ok, _ = S.MotorReglasDT.validar_tope_diario(dt(0, '08:00'), dt(0, '19:00'))
    assert not ok
    ok, _ = S.MotorReglasDT.validar_tope_diario(dt(0, '08:00'), dt(0, '18:00'))
    assert ok


def test_tope_semanal_full_time_40_horas(empleado, catalogo):
    for d in range(5):
        asignar(empleado, catalogo, d, '08:00', '16:00')  # 40 h
    assert S.MotorReglasDT.horas_semana(empleado, dt(0, '08:00')) == 40
    ok, msg = S.MotorReglasDT.validar_tope_semanal(empleado, dt(5, '08:00'), dt(5, '12:00'))
    assert not ok and '40' in msg


def test_tope_semanal_part_time_20_horas(part_time, catalogo):
    asignar(part_time, catalogo, 0, '08:00', '16:00')
    asignar(part_time, catalogo, 1, '08:00', '16:00')
    with pytest.raises(S.ErrorNegocio) as e:
        asignar(part_time, catalogo, 2, '08:00', '16:00')  # 24 h > 20 h
    assert e.value.codigo == 'NORMATIVA'


def test_tope_contrato_no_supera_maximo_legal(empleado):
    ReglaNormativa.objects.filter(codigo='TOPE_FT').update(valor=45)
    assert S.MotorReglasDT.obtener_tope_horas(empleado) == 42
    ReglaNormativa.objects.filter(codigo='TOPE_SEMANAL_LEGAL').update(valor=40)  # escenario 2028
    assert S.MotorReglasDT.obtener_tope_horas(empleado) == 40


def test_cambio_de_regla_sin_modificar_codigo(empleado, catalogo):
    ReglaNormativa.objects.filter(codigo='DESCANSO_MIN_HORAS').update(valor=8)
    asignar(empleado, catalogo, 0, '15:00', '23:00')
    ok, _ = S.MotorReglasDT.validar_descanso(empleado, dt(1, '08:00'), dt(1, '16:00'))
    assert ok  # 9 h de descanso ya es suficiente con la regla en 8 h


def test_fin_anterior_a_inicio(empleado):
    assert S.MotorReglasDT.validar(empleado, dt(0, '16:00'), dt(0, '08:00'))


def test_mover_turno_excluye_el_propio(empleado, catalogo):
    a = asignar(empleado, catalogo, 0, '08:00', '16:00')
    a = S.mover_turno('test', a, dt(0, '09:00'), dt(0, '17:00'))
    assert a.rango_efectivo.lower == dt(0, '09:00')
