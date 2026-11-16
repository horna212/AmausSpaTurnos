"""Pruebas de carga (RNF-03, RNF-04) con Locust.

Requiere datos:  python manage.py cargar_demo --colaboradores 282
Ejecución (dentro del contenedor, contra Gunicorn en el puerto 8080):
  locust -f locustfile.py --headless -u 50 -r 10 -t 10m --host http://localhost:8080 --csv resultados/carga_50
  locust -f locustfile.py --headless -u 100 -r 10 -t 15m --host http://localhost:8080 --csv resultados/carga_100
"""
import random
from datetime import date, timedelta

from locust import HttpUser, between, task

CLAVE = 'Amaus.2026!'


def rut_demo(n):
    cuerpo = 20000000 + n
    s, m = 0, 2
    for d in reversed(str(cuerpo)):
        s += int(d) * m
        m = 2 if m == 7 else m + 1
    dv = 11 - s % 11
    return f'{cuerpo}-{"0" if dv == 11 else "k" if dv == 10 else dv}'


class Base(HttpUser):
    abstract = True
    usuario = None

    def on_start(self):
        self.client.get('/login/')
        token = self.client.cookies.get('csrftoken')
        self.client.post('/login/', {'username': self.usuario(), 'password': CLAVE, 'csrfmiddlewaretoken': token},
                         headers={'Referer': self.host + '/login/'}, name='/login/ [POST]')


class Operario(Base):
    """Colaboradores consultando su cuadrante desde el teléfono (mayoría del tráfico)."""
    weight = 8
    wait_time = between(2, 6)
    usuario = staticmethod(lambda: rut_demo(random.randint(1, 282)))

    @task(5)
    def ver_turnos(self):
        self.client.get('/portal/', name='/portal/')

    @task(1)
    def ver_solicitudes(self):
        self.client.get('/portal/?tab=solicitudes', name='/portal/?tab=solicitudes')


class Supervisor(Base):
    """Jefaturas revisando la grilla semanal y la cobertura."""
    weight = 2
    wait_time = between(3, 8)
    usuario = staticmethod(lambda: 'supervisor')

    @task(3)
    def grilla(self):
        lunes = date.today() - timedelta(days=date.today().weekday())
        self.client.get('/api/turnos/', params={'start': f'{lunes}T00:00:00', 'end': f'{lunes + timedelta(days=7)}T00:00:00',
                                                'sucursal': random.choice(['Local Centro', 'Local Norte', 'Local Sur'])},
                        name='/api/turnos/')

    @task(1)
    def cobertura(self):
        self.client.get('/api/cobertura/', params={'sucursal': 'Local Centro'}, name='/api/cobertura/')

    @task(1)
    def panel(self):
        self.client.get('/supervisor/', name='/supervisor/')
