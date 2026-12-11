"""RNF-05: asignaciones simultáneas sobre el mismo colaborador y el mismo rango horario.

Veinte hilos, cada uno con su propia conexión a PostgreSQL, intentan asignar al mismo
tiempo turnos que se traslapan al mismo colaborador. Solo una asignación debe quedar
registrada; las demás deben rechazarse sin dejar datos a medias.
"""
import threading
from datetime import timedelta

import pytest
from django.db import connection

from turno import services as S
from turno.models import AsignacionTurno, BitacoraAuditoria, Empleado, TurnoCatalogo
from turno.pruebas.conftest import dt

USUARIOS = 20


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_asignaciones_simultaneas_solo_una_aceptada():
    catalogo = TurnoCatalogo.objects.create(codigo_turno='CONCURRENCIA', hora_inicio='08:00', hora_fin='16:00')
    empleado = Empleado.objects.create(rut='44444444-4', nombre_completo='Colaborador concurrencia',
                                       sucursal='Local Centro', cargo_operativo='Cocina', tipo_jornada='FT')
    barrera = threading.Barrier(USUARIOS)
    resultados = []
    candado = threading.Lock()

    def asignar(i):
        # Rangos distintos, pero todos se traslapan entre sí (08:00-16:00 desplazado hasta 19 min).
        inicio = dt(0, '08:00') + timedelta(minutes=i)
        fin = inicio + timedelta(hours=8)
        try:
            barrera.wait()  # todos los hilos parten en el mismo instante
            S.asignar_turno(f'supervisor{i}', empleado, catalogo, inicio, fin)
            r = 'aceptada'
        except S.ErrorNegocio as e:
            r = e.codigo
        finally:
            connection.close()
        with candado:
            resultados.append(r)

    hilos = [threading.Thread(target=asignar, args=(i,)) for i in range(USUARIOS)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(timeout=60)

    print(f'\nResultados de {USUARIOS} asignaciones simultáneas:',
          {r: resultados.count(r) for r in set(resultados)})
    assert len(resultados) == USUARIOS
    assert resultados.count('aceptada') == 1
    assert all(r in ('CONFLICTO', 'NORMATIVA') for r in resultados if r != 'aceptada')
    assert AsignacionTurno.objects.filter(empleado=empleado).count() == 1
    assert BitacoraAuditoria.objects.filter(accion_realizada='ASIGNAR_TURNO').count() == 1
