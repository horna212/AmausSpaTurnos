"""Revisión previa a una prueba con personas reales: configuración, correo y cuentas de demostración.

Uso:
    python manage.py revisar_prueba                      # solo revisa
    python manage.py revisar_prueba --correo yo@mail.cl  # además envía un correo de prueba
    python manage.py revisar_prueba --desactivar-demo    # bloquea las cuentas de demostración de clave conocida
"""
from django.conf import settings
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.core.management.base import BaseCommand

from turno.models import Empleado, ReglaNormativa, TurnoCatalogo

CLAVE_DEMO = 'Amaus.2026!'


class Command(BaseCommand):
    help = 'Revisa que la plataforma esté lista para una prueba con personas reales.'

    def add_arguments(self, parser):
        parser.add_argument('--correo', help='Envía un correo de prueba a esta dirección.')
        parser.add_argument('--desactivar-demo', action='store_true',
                            help='Deja sin contraseña (bloqueadas) las cuentas que usan la clave de demostración.')

    def handle(self, *args, **op):
        self.fallas = 0
        self.stdout.write(self.style.MIGRATE_HEADING('Configuración'))
        self.item(not settings.DEBUG, 'DEBUG=False', 'DEBUG está activo: use DEBUG=False si la dirección es pública.', aviso=True)
        clave = settings.SECRET_KEY or ''
        self.item(len(clave) >= 40 and 'insecure' not in clave, 'SECRET_KEY larga y propia',
                  'SECRET_KEY corta o de ejemplo: genere una nueva (README, paso 3).')
        hosts = [h for h in settings.ALLOWED_HOSTS if h not in ('localhost', '127.0.0.1')]
        self.item(bool(hosts), f'Direcciones permitidas: {", ".join(settings.ALLOWED_HOSTS)}',
                  'ALLOWED_HOSTS solo tiene localhost: agregue la IP del PC o el dominio por el que entrarán las personas.')
        publica = settings.URL_PUBLICA
        self.item(bool(publica) and not any(x in publica for x in ('localhost', '127.0.0.1')),
                  f'URL_PUBLICA para los enlaces de correos y WhatsApp: {publica}',
                  'Falta URL_PUBLICA en el .env (por ejemplo http://192.168.1.10:8000): sin ella, los enlaces enviados '
                  'desde localhost no abren en los teléfonos.')
        self.item(bool(getattr(settings, 'CSRF_TRUSTED_ORIGINS', [])), 'CSRF_TRUSTED_ORIGINS configurado',
                  'Falta CSRF_TRUSTED_ORIGINS con la dirección completa (http://IP:8000 o https://dominio).')

        self.stdout.write(self.style.MIGRATE_HEADING('Correo para las invitaciones'))
        smtp = settings.EMAIL_BACKEND.endswith('smtp.EmailBackend')
        self.item(smtp, f'Servidor SMTP: {settings.EMAIL_HOST} como {settings.EMAIL_HOST_USER}',
                  'Los correos no salen (se escriben en el registro): complete los datos EMAIL_* del .env.')
        if op.get('correo'):
            try:
                send_mail('Prueba de correo - Amaus Turnos', 'Si recibes este correo, las invitaciones funcionarán.',
                          settings.DEFAULT_FROM_EMAIL, [op['correo']])
                self.item(True, f'Correo de prueba enviado a {op["correo"]} (revise también spam)', '')
            except Exception as e:
                self.item(False, '', f'No se pudo enviar el correo de prueba: {e}')

        self.stdout.write(self.style.MIGRATE_HEADING('Cuentas'))
        demo = [u for u in User.objects.filter(is_active=True) if u.has_usable_password() and u.check_password(CLAVE_DEMO)]
        es_admin = lambda u: u.is_superuser or u.groups.filter(name='Administrador').exists()
        otros_admins = [u for u in User.objects.filter(is_active=True) if es_admin(u) and u.has_usable_password() and u not in demo]
        if demo and op.get('desactivar_demo') and not otros_admins:
            self.item(False, '', 'No se bloquearon las cuentas de demostración: primero cree su propio administrador con '
                                 'python manage.py createsuperuser, para no quedar sin acceso.')
        elif demo and op.get('desactivar_demo'):
            for u in demo:
                u.set_unusable_password(); u.save(update_fields=['password'])
            self.item(True, f'Cuentas de demostración bloqueadas: {", ".join(u.username for u in demo)}', '')
            demo = []
        self.item(not demo, 'Ninguna cuenta usa la clave de demostración',
                  f'Estas cuentas usan la clave pública {CLAVE_DEMO}: {", ".join(u.username for u in demo)}. '
                  'Cámbielas o use --desactivar-demo.')
        admins = [u for u in User.objects.filter(is_active=True) if u.has_usable_password()
                  and (u.is_superuser or u.groups.filter(name='Administrador').exists())]
        self.item(bool(admins), f'Administradores con acceso: {", ".join(u.username for u in admins)}',
                  'No hay un administrador con contraseña: cree uno con python manage.py createsuperuser.')
        activos = Empleado.objects.filter(estado_activo=True)
        pendientes = activos.filter(usuario__isnull=False, usuario__password__startswith='!').count()
        self.stdout.write(f'  · Colaboradores activos: {activos.count()} '
                          f'({activos.filter(usuario__isnull=True).count()} sin cuenta, {pendientes} con invitación sin activar)')

        self.stdout.write(self.style.MIGRATE_HEADING('Planificación'))
        self.item(TurnoCatalogo.objects.filter(activo=True).exists(), f'Turnos activos en el catálogo: {TurnoCatalogo.objects.filter(activo=True).count()}',
                  'No hay turnos activos en el catálogo.')
        self.item(ReglaNormativa.objects.exists(), f'Reglas normativas cargadas: {ReglaNormativa.objects.count()}',
                  'No hay reglas normativas: ejecute migrate.')
        self.stdout.write(f'  · Zona horaria: {settings.TIME_ZONE}')

        if self.fallas:
            self.stdout.write(self.style.ERROR(f'\n{self.fallas} punto(s) por resolver antes de la prueba.'))
        else:
            self.stdout.write(self.style.SUCCESS('\nTodo listo para la prueba.'))

    def item(self, ok, bien, mal, aviso=False):
        if ok:
            self.stdout.write(self.style.SUCCESS('  ✔ ') + bien)
        else:
            self.stdout.write((self.style.WARNING('  ! ') if aviso else self.style.ERROR('  ✖ ')) + mal)
            if not aviso:
                self.fallas += 1
