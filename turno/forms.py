import re
from itertools import cycle

from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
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
    password = forms.CharField(
        label='Contraseña inicial', required=False, strip=False, min_length=8,
        widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
    )

    class Meta:
        model = Empleado
        fields = ('rut', 'nombre_completo', 'sucursal', 'cargo_operativo', 'tipo_jornada', 'rol', 'password')
        labels = {'tipo_jornada': 'Tipo de jornada'}
        error_messages = {'rut': {'unique': 'Ya existe un colaborador con este RUT.'}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            campo.widget.attrs['class'] = 'w-full px-3 py-2 border rounded-lg mt-1'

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
        clave = datos.get('password')
        rut = datos.get('rut')
        if clave:
            cuenta = User(username=(rut or '').lower(), first_name=datos.get('nombre_completo', ''))
            try:
                validate_password(clave, user=cuenta)
            except ValidationError as error:
                self.add_error('password', error)
            if rut and User.objects.filter(username__iexact=cuenta.username).exists():
                self.add_error('rut', 'Ya existe una cuenta con este RUT.')
        return datos
