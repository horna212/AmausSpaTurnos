import re
from itertools import cycle

from django import forms
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db.models import Value
from django.db.models.functions import Replace, Trim, Upper

from .apps import ROLES
from .models import Empleado


class AltaColaboradorForm(forms.ModelForm):
    rut = forms.CharField(
        label='RUT', max_length=12,
        widget=forms.TextInput(attrs={'placeholder': '12.345.678-5', 'autocapitalize': 'characters'}),
    )
    rol = forms.ChoiceField(
        label='Rol de acceso', choices=[(rol, rol) for rol in reversed(ROLES)],
        initial='Operario', required=False,
    )
    # Toda ficha nace con cuenta de acceso; el administrador nunca escribe ni conoce la contraseña definitiva.
    metodo = forms.ChoiceField(
        label='¿Cómo obtendrá su contraseña?', widget=forms.RadioSelect, initial='invitacion',
        choices=[('invitacion', 'Enviar invitación por correo (recomendado): crea su propia contraseña desde un enlace.'),
                 ('enlace', 'Generar enlace para compartir por WhatsApp: crea su propia contraseña; sirve si no tiene correo.'),
                 ('temporal', 'Generar contraseña temporal: se muestra una sola vez y deberá cambiarla al ingresar.')],
    )

    class Meta:
        model = Empleado
        fields = ('rut', 'nombre_completo', 'sucursal', 'cargo_operativo', 'tipo_jornada', 'rol', 'email', 'metodo')
        labels = {'tipo_jornada': 'Tipo de jornada', 'email': 'Correo electrónico'}
        error_messages = {'rut': {'unique': 'Ya existe un colaborador con este RUT.'}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nombre, campo in self.fields.items():
            if nombre != 'metodo':
                campo.widget.attrs['class'] = 'w-full px-3 py-2 border rounded-lg mt-1'
        if not self.is_bound:  # el modelo usa «S/N» como valor de respaldo; el formulario parte en blanco
            self.initial.update({'sucursal': '', 'cargo_operativo': ''})
        self.fields['email'].widget.attrs['placeholder'] = 'nombre@correo.cl'
        self.fields['sucursal'].widget.attrs['list'] = 'sucursales'
        self.fields['cargo_operativo'].widget.attrs['list'] = 'cargos'

    def clean_rut(self):
        valor = self.cleaned_data['rut'].upper()
        formato = r'(?:[0-9]{1,8}|[0-9]{1,2}\.[0-9]{3}\.[0-9]{3}|[0-9]{1,3}\.[0-9]{3})-?[0-9K]'
        if not re.fullmatch(formato, valor):
            raise ValidationError('Ingresa un RUT válido, por ejemplo 12.345.678-5.')
        compacto = valor.replace('.', '').replace('-', '')
        numero, digito = compacto[:-1].lstrip('0'), compacto[-1]
        if not numero:
            raise ValidationError('Ingresa un RUT válido, por ejemplo 12.345.678-5.')
        suma = sum(int(n) * peso for n, peso in zip(reversed(numero), cycle(range(2, 8))))
        esperado = '0123456789K'[-suma % 11]
        if digito != esperado:
            raise ValidationError('El dígito verificador del RUT es incorrecto.')
        rut_compacto = Upper(Replace(Replace(Trim('rut'), Value('.'), Value('')), Value('-'), Value('')))
        if Empleado.objects.alias(rut_compacto=rut_compacto).filter(rut_compacto__regex=rf'^0*{numero}{digito}$').exists():
            raise ValidationError('Ya existe un colaborador con este RUT.')
        return f'{numero}-{digito}'

    def clean_nombre_completo(self):
        nombre = self.cleaned_data['nombre_completo']
        if not any(letra.isalpha() for letra in nombre):
            raise ValidationError('El nombre debe contener letras.')
        return nombre

    def clean_rol(self):
        return self.cleaned_data['rol'] or 'Operario'

    def clean(self):
        datos = super().clean()
        rut = datos.get('rut')
        if rut and User.objects.filter(username__iexact=rut.lower()).exists():
            self.add_error('rut', 'Ya existe una cuenta con este RUT.')
        if datos.get('metodo') == 'invitacion' and not datos.get('email'):
            self.add_error('email', 'Para enviar la invitación, ingresa el correo del colaborador.')
        return datos
