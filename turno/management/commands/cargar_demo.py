"""Carga datos de demostración y de prueba de carga.

Uso:  python manage.py cargar_demo                    (12 colaboradores, 4 semanas)
      python manage.py cargar_demo --colaboradores 282 (volumen real de Amaus SpA)
"""
import random
from datetime import time, timedelta

from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand
from django.utils import timezone

from turno import services as S
from turno.apps import crear_roles_y_reglas
from turno.models import AsignacionTurno, Empleado, TurnoCatalogo

SUCURSALES = ['Local Centro', 'Local Norte', 'Local Sur']
CARGOS = ['Cocina', 'Caja', 'Salón']
NOMBRES = ['Ana', 'Benjamín', 'Camila', 'Diego', 'Elena', 'Felipe', 'Gabriela', 'Hugo', 'Isidora', 'Joaquín',
           'Karen', 'Luis', 'María', 'Nicolás', 'Olivia', 'Pedro', 'Rocío', 'Sebastián', 'Tamara', 'Vicente']
APELLIDOS = ['Pérez', 'González', 'Muñoz', 'Rojas', 'Díaz', 'Soto', 'Contreras', 'Silva', 'Martínez', 'Sepúlveda']
DIAS_POR_JORNADA = {'FT': 5, 'PT30': 3, 'PT20': 2}


def rut_demo(n):
    cuerpo = 20000000 + n
    s, m = 0, 2
    for d in reversed(str(cuerpo)):
        s += int(d) * m
        m = 2 if m == 7 else m + 1
    dv = 11 - s % 11
    return f'{cuerpo}-{"0" if dv == 11 else "K" if dv == 10 else dv}'


class Command(BaseCommand):
    help = 'Crea usuarios, colaboradores, catálogo y turnos de demostración'

    def add_arguments(self, parser):
        parser.add_argument('--colaboradores', type=int, default=12)
        parser.add_argument('--semanas', type=int, default=4)
        parser.add_argument('--clave', default='Amaus.2026!')

    def handle(self, *args, **o):
        random.seed(42)
        crear_roles_y_reglas(None)
        clave = o['clave']
        for nombre, rol, completo in (('admin', 'Administrador', 'Administrador RR. HH.'),
                                      ('supervisor', 'Supervisor', 'Supervisor de Local')):
            u, creado = User.objects.get_or_create(username=nombre, defaults={'first_name': completo})
            if creado:
                u.set_password(clave)
                u.save()
            u.groups.add(Group.objects.get(name=rol))

        cat = {}
        for cod, hi, hf in (('APERTURA', '08:00', '16:00'), ('INTERMEDIO', '11:00', '19:00'), ('CIERRE', '15:00', '23:00')):
            cat[cod], _ = TurnoCatalogo.objects.get_or_create(
                codigo_turno=cod, defaults={'hora_inicio': time.fromisoformat(hi), 'hora_fin': time.fromisoformat(hf)})

        operario = Group.objects.get(name='Operario')
        empleados = []
        for i in range(o['colaboradores']):
            rut = rut_demo(i + 1)
            jornada = 'FT' if i % 5 < 3 else ('PT30' if i % 5 == 3 else 'PT20')
            emp, creado = Empleado.objects.get_or_create(rut=rut, defaults={
                'nombre_completo': f'{NOMBRES[i % 20]} {APELLIDOS[(i // 2) % 10]} {APELLIDOS[(i * 3) % 10]}',
                'sucursal': SUCURSALES[(i // 3) % len(SUCURSALES)] if o['colaboradores'] > 12 else SUCURSALES[0],
                'cargo_operativo': CARGOS[i % len(CARGOS)], 'tipo_jornada': jornada})
            if emp.usuario is None:
                u = User.objects.create_user(username=rut.lower(), password=clave,
                                             first_name=emp.nombre_completo[:150])
                u.groups.add(operario)
                emp.usuario = u
                emp.save()
            empleados.append(emp)

        hoy = timezone.localdate()
        lunes = hoy - timedelta(days=hoy.weekday())
        hasta = lunes + timedelta(weeks=o['semanas'])
        creados = rechazados = 0
        for emp in empleados:
            turno = random.choice(list(cat.values()))
            fechas_ocupadas = set(AsignacionTurno.objects.filter(
                empleado=emp, fecha_ejecucion__gte=lunes, fecha_ejecucion__lt=hasta
            ).values_list('fecha_ejecucion', flat=True))
            for semana in range(o['semanas']):
                dias = sorted(random.sample(range(6), DIAS_POR_JORNADA[emp.tipo_jornada]))
                for d in dias:
                    fecha = lunes + timedelta(days=7 * semana + d)
                    if fecha in fechas_ocupadas:
                        continue
                    inicio, fin = S.rango_desde_catalogo(turno, fecha)
                    try:
                        S.asignar_turno('cargar_demo', emp, turno, inicio, fin)
                        creados += 1
                    except S.ErrorNegocio:
                        rechazados += 1
        n = S.publicar_malla('cargar_demo', lunes, lunes + timedelta(days=13), empleados=empleados)
        self.stdout.write(self.style.SUCCESS(
            f'Listo: {len(empleados)} colaboradores, {creados} turnos creados, {rechazados} rechazados por el motor, '
            f'{n} publicados (2 semanas). Usuarios: admin / supervisor / {empleados[0].rut.lower()} — clave: {clave}'))
