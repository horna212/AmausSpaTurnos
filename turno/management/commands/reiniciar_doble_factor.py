"""Procedimiento de emergencia: quita la verificación en dos pasos de una cuenta que perdió su teléfono y sus
códigos de respaldo. Requiere acceso al servidor; al ingresar, la cuenta deberá configurarla de nuevo.

    docker compose exec web python manage.py reiniciar_doble_factor <usuario>
"""
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError

from turno import doble_factor as DF


class Command(BaseCommand):
    help = 'Reinicia la verificación en dos pasos de un usuario (procedimiento de emergencia).'

    def add_arguments(self, parser):
        parser.add_argument('usuario')

    def handle(self, *args, **opciones):
        user = User.objects.filter(username__iexact=opciones['usuario']).first()
        if user is None:
            raise CommandError(f'No existe el usuario {opciones["usuario"]}.')
        if DF.reiniciar(user, 'sistema (comando de servidor)'):
            self.stdout.write(self.style.SUCCESS(f'Se reinició la verificación en dos pasos de {user.username}. '
                                                 'Al ingresar deberá configurarla de nuevo.'))
        else:
            self.stdout.write(f'{user.username} no tenía la verificación en dos pasos configurada.')
