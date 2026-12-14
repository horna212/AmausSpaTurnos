"""Verificación en dos pasos al ingresar, configuración del segundo factor y recuperación de contraseña por correo."""
import logging
import time
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.cache import cache
from django.db.models import Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import base36_to_int, url_has_allowed_host_and_scheme, urlsafe_base64_decode, urlsafe_base64_encode

from . import doble_factor as DF
from . import services as S
from .enlaces import url_absoluta
from .models import IntentoAcceso
from .permisos import destino_por_rol

log = logging.getLogger(__name__)
SEGUNDOS_PARA_VERIFICAR = 300
MAX_CODIGOS_ERRONEOS = 5
MAX_SOLICITUDES = 3  # solicitudes de recuperación por cuenta cada 15 minutos


def _estilo(form):
    for campo in form.fields.values():
        campo.widget.attrs.setdefault('class', 'w-full px-3 py-2 border rounded-lg mt-1')
    return form


# ----------------------------------------------------------------------------- paso 2 del inicio de sesión
def iniciar_verificacion(request, user, siguiente):
    """Llamado por el login cuando la contraseña es correcta y la cuenta tiene doble factor: aún no inicia sesión."""
    request.session['2fa'] = {'uid': user.pk, 't': int(time.time()), 'next': siguiente or '', 'errores': 0}
    return redirect('verificar-2fa')


def verificar_2fa(request):
    pendiente = request.session.get('2fa')
    if not pendiente or time.time() - pendiente['t'] > SEGUNDOS_PARA_VERIFICAR:
        request.session.pop('2fa', None)
        messages.error(request, 'La verificación venció. Vuelve a ingresar tu usuario y contraseña.')
        return redirect('login')
    user = User.objects.filter(pk=pendiente['uid'], is_active=True).first()
    if user is None:
        request.session.pop('2fa', None)
        return redirect('login')
    error = None
    if request.method == 'POST':
        tipo = DF.verificar(user, request.POST.get('codigo'))
        if tipo:
            request.session.pop('2fa', None)
            login(request, user, backend='django.contrib.auth.backends.ModelBackend')
            if tipo == 'respaldo':
                quedan = len(DF.activo(user).codigos_respaldo)
                messages.warning(request, f'Ingresaste con un código de respaldo. Te quedan {quedan}; '
                                          'si perdiste tu teléfono, genera códigos nuevos en Mi perfil.')
            destino = pendiente.get('next')
            if not (destino and url_has_allowed_host_and_scheme(destino, {request.get_host()}, request.is_secure())):
                destino = reverse(destino_por_rol(user))
            return redirect(destino)
        pendiente['errores'] += 1
        if pendiente['errores'] >= MAX_CODIGOS_ERRONEOS:
            request.session.pop('2fa', None)
            reg, _ = IntentoAcceso.objects.get_or_create(usuario=user.username.lower())
            reg.bloqueado_hasta = timezone.now() + timedelta(minutes=15)
            reg.intentos_fallidos = 0
            reg.save()
            S.registrar(user.username, 'BLOQUEO_DOBLE_FACTOR', None, {'minutos': 15})
            messages.error(request, 'Demasiados códigos incorrectos: la cuenta quedó bloqueada 15 minutos.')
            return redirect('login')
        request.session['2fa'] = pendiente
        error = f'Código incorrecto. Te quedan {MAX_CODIGOS_ERRONEOS - pendiente["errores"]} intentos.'
    return render(request, 'turno/verificar_2fa.html', {'error': error, 'usuario': user})


# ----------------------------------------------------------------------------- configuración en Mi perfil
@login_required
def doble_factor(request):
    user = request.user
    df = DF.activo(user)
    codigos = request.session.pop('2fa_codigos', None)
    if request.method == 'POST':
        accion = request.POST.get('action')
        if accion == 'activar' and not df:
            secreto = request.session.get('2fa_secreto')
            nuevos = DF.activar(user, secreto, request.POST.get('codigo')) if secreto else None
            if nuevos:
                request.session.pop('2fa_secreto', None)
                request.session['2fa_codigos'] = nuevos
                messages.success(request, 'Verificación en dos pasos activada.')
            else:
                messages.error(request, 'El código no coincide. Revisa que la hora de tu teléfono sea automática e inténtalo de nuevo.')
            return redirect('doble-factor')
        if accion == 'codigos' and df:
            if DF.verificar(user, request.POST.get('codigo')):
                request.session['2fa_codigos'] = DF.regenerar_codigos(user)
                messages.success(request, 'Se generaron códigos de respaldo nuevos; los anteriores dejaron de servir.')
            else:
                messages.error(request, 'Código incorrecto.')
            return redirect('doble-factor')
        if accion == 'desactivar' and df and not DF.requiere(user):
            if user.check_password(request.POST.get('password') or '') and DF.verificar(user, request.POST.get('codigo')):
                df.delete()
                S.registrar(user, 'DESACTIVAR_DOBLE_FACTOR')
                messages.success(request, 'Verificación en dos pasos desactivada.')
            else:
                messages.error(request, 'Contraseña o código incorrectos.')
            return redirect('doble-factor')
        return redirect('doble-factor')
    ctx = {'df': df, 'codigos': codigos, 'obligatorio': DF.requiere(user) and settings.DOBLE_FACTOR_OBLIGATORIO,
           'inicio_url': destino_por_rol(user)}
    if not df:
        secreto = request.session.get('2fa_secreto') or DF.nuevo_secreto()
        request.session['2fa_secreto'] = secreto
        ctx.update({'uri': DF.uri(user, secreto), 'secreto_grupos': ' '.join(secreto[i:i + 4] for i in range(0, len(secreto), 4))})
    else:
        ctx['quedan'] = len(df.codigos_respaldo)
    return render(request, 'turno/doble_factor.html', ctx)


# ----------------------------------------------------------------------------- «¿Olvidaste tu contraseña?»
class GeneradorRecuperacion(PasswordResetTokenGenerator):
    """Enlace de un solo uso (deja de servir al cambiar la contraseña) que vence en RECUPERACION_MINUTOS."""
    key_salt = 'turno.views_seguridad.GeneradorRecuperacion'

    def check_token(self, user, token):
        if not super().check_token(user, token):
            return False
        try:
            ts = base36_to_int(token.split('-')[0])
        except ValueError:
            return False
        return self._num_seconds(self._now()) - ts <= settings.RECUPERACION_MINUTOS * 60


recuperacion = GeneradorRecuperacion()


def _enviar(asunto, cuerpo, destinatario):
    from django.core.mail import send_mail
    try:
        send_mail(asunto, cuerpo, settings.DEFAULT_FROM_EMAIL, [destinatario])
        return True
    except Exception:  # servidor de correo caído o sin internet
        log.exception('No se pudo enviar «%s» a %s', asunto, destinatario)
        return False


def avisar_cambio_clave(user, motivo='cambió'):
    """Correo de seguridad tras un cambio de contraseña: si no fue el dueño, sabrá que debe avisar."""
    if user.email:
        _enviar('Tu contraseña de Amaus Turnos ' + motivo,
                f'Hola {user.first_name or user.username}:\n\nLa contraseña de tu cuenta ({user.username}) {motivo} el '
                f'{timezone.localtime():%d/%m/%Y a las %H:%M}.\n\nSi no fuiste tú, avisa de inmediato a RR. HH.',
                user.email)


def recuperar_clave(request):
    if request.method == 'POST':
        dato = (request.POST.get('identificador') or '').strip()
        if dato:
            clave_cache = 'recuperar:' + dato.lower()
            veces = cache.get(clave_cache, 0)
            if veces < MAX_SOLICITUDES:
                cache.set(clave_cache, veces + 1, 15 * 60)
                usuarios = User.objects.filter(Q(username__iexact=dato) | Q(email__iexact=dato), is_active=True).exclude(email='')
                for u in usuarios:
                    ruta = reverse('restablecer-clave', args=[urlsafe_base64_encode(force_bytes(u.pk)), recuperacion.make_token(u)])
                    _enviar('Recupera tu contraseña de Amaus Turnos',
                            f'Hola {u.first_name or u.username}:\n\nPediste recuperar la contraseña de tu cuenta ({u.username}). '
                            f'Para crear una nueva, ingresa a este enlace (vence en {settings.RECUPERACION_MINUTOS} minutos '
                            f'y sirve una sola vez):\n\n{url_absoluta(request, ruta)}\n\n'
                            'Si no lo pediste, ignora este correo: tu contraseña no cambiará.', u.email)
                    S.registrar(u, 'SOLICITAR_RECUPERACION')
        # misma respuesta exista o no la cuenta, para no revelar qué usuarios o correos están registrados
        return render(request, 'turno/recuperar.html', {'enviado': True, 'minutos': settings.RECUPERACION_MINUTOS})
    return render(request, 'turno/recuperar.html', {'minutos': settings.RECUPERACION_MINUTOS})


def restablecer_clave(request, uidb64, token):
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(uidb64)))
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None
    if user is None or not user.is_active or not recuperacion.check_token(user, token):
        return render(request, 'turno/restablecer.html', {'invalido': True, 'minutos': settings.RECUPERACION_MINUTOS}, status=400)
    if request.user.is_authenticated:
        logout(request)
    df = DF.activo(user)
    form = _estilo(SetPasswordForm(user, request.POST or None))
    error_codigo = None
    if request.method == 'POST':
        clave_cache = f'recuperar-codigo:{user.pk}'
        errores = cache.get(clave_cache, 0)
        if df and errores >= MAX_CODIGOS_ERRONEOS:
            error_codigo = 'Demasiados códigos incorrectos. Espera 15 minutos o pide ayuda a RR. HH.'
        elif df and not DF.verificar(user, request.POST.get('codigo')):
            cache.set(clave_cache, errores + 1, 15 * 60)
            error_codigo = 'El código de la app o de respaldo no es correcto.'
        elif form.is_valid():
            form.save()  # el enlace deja de servir y se cierran las demás sesiones abiertas
            perfil = S.perfil_de(user)
            perfil.debe_cambiar_clave = False
            perfil.save(update_fields=['debe_cambiar_clave'])
            S.registrar(user, 'RECUPERAR_CLAVE', None, {'con_doble_factor': bool(df)})
            avisar_cambio_clave(user, 'se restableció')
            messages.success(request, 'Contraseña restablecida. Ya puedes iniciar sesión.')
            return redirect('login')
    return render(request, 'turno/restablecer.html', {'form': form, 'usuario': user, 'pide_codigo': bool(df),
                                                      'error_codigo': error_codigo})
