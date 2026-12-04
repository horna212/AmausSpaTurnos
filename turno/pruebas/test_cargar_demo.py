from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.utils import timezone

from turno import services as S
from turno.models import AsignacionTurno

from .conftest import dt


@pytest.mark.django_db
def test_cargar_demo_crea_turnos_desde_cero_y_puede_actualizarse(monkeypatch, empleado, catalogo):
    ajeno = S.asignar_turno('prueba', empleado, catalogo, dt(0, '08:00'), dt(0, '16:00'))
    hoy = ajeno.fecha_ejecucion
    monkeypatch.setattr(timezone, 'localdate', lambda: hoy)

    call_command('cargar_demo', colaboradores=1, semanas=1, stdout=StringIO())
    turnos = AsignacionTurno.objects.exclude(pk=ajeno.pk)
    assert turnos.count() == 5
    assert turnos.filter(publicado=True).count() == 5
    ajeno.refresh_from_db()
    assert not ajeno.publicado

    call_command('cargar_demo', colaboradores=1, semanas=1, stdout=StringIO())
    assert turnos.count() == 5

    hoy += timedelta(weeks=4)
    call_command('cargar_demo', colaboradores=1, semanas=1, stdout=StringIO())
    assert turnos.filter(fecha_ejecucion__gte=hoy, publicado=True).count() == 5
    assert turnos.count() == 10
