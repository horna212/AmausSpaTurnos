"""Perfil del usuario, cambio de contraseña, activación de cuenta por invitación y buzón de avisos."""
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.encoding import force_str
from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_decode
from django.views.decorators.http import require_POST

from .models import Notificacion, PerfilUsuario
from .permisos import destino_por_rol, roles_de
from . import services as S


def _estilo_formulario(form):
    for campo in form.fields.values():
        campo.widget.attrs.setdefault('class', 'w-full px-3 py-2 border rounded-lg mt-1')
    return form


@login_required
def perfil(request):
    p = S.perfil_de(request.user)
    if request.method == 'POST':
        tema = request.POST.get('tema')
        if tema in dict(PerfilUsuario.TEMAS):
            p.tema = tema
            p.save(update_fields=['tema'])
            messages.success(request, 'Preferencias guardadas.')
        return redirect('perfil')
    return render(request, 'turno/perfil.html', {
        'perfil': p, 'empleado': getattr(request.user, 'empleado', None),
        'roles': ', '.join(sorted(roles_de(request.user))) or '—',
        'inicio_url': destino_por_rol(request.user)})


@login_required
def cambiar_clave(request):
    p = S.perfil_de(request.user)
    form = _estilo_formulario(PasswordChangeForm(request.user, request.POST or None))
    from . import doble_factor as DF
    pide_codigo = bool(DF.activo(request.user))
    error_codigo = None
    if request.method == 'POST' and pide_codigo and not DF.verificar(request.user, request.POST.get('codigo')):
        error_codigo = 'El código de la app o de respaldo no es correcto.'
    elif request.method == 'POST' and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)  # mantiene la sesión abierta tras el cambio
        p.debe_cambiar_clave = False
        p.save(update_fields=['debe_cambiar_clave'])
        S.registrar(user, 'CAMBIAR_CLAVE')
        from .views_seguridad import avisar_cambio_clave
        avisar_cambio_clave(user)
        messages.success(request, 'Contraseña actualizada.')
        return redirect(destino_por_rol(user))
    return render(request, 'turno/cambiar_clave.html', {'form': form, 'obligatorio': p.debe_cambiar_clave,
                                                        'pide_codigo': pide_codigo, 'error_codigo': error_codigo,
                                                        'inicio_url': destino_por_rol(request.user)})


def activar_cuenta(request, uidb64, token):
    """El colaborador define su propia contraseña desde el enlace de invitación (vigente 72 h, un solo uso)."""
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(uidb64)))
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None
    if user is None or not user.is_active or not default_token_generator.check_token(user, token):
        return render(request, 'turno/activar.html', {'invalido': True}, status=400)
    if request.user.is_authenticated:
        # El enlace de invitación se abre fuera de cualquier sesión: si había otra cuenta abierta en este navegador
        # (por ejemplo, la del administrador que envió la invitación), se cierra para no mostrar su menú ni sus vistas.
        from django.contrib.auth import logout
        nombre = request.user.get_full_name() or request.user.username
        logout(request)
        messages.info(request, f'Se cerró la sesión de {nombre} en este navegador para activar la nueva cuenta.')
    form = _estilo_formulario(SetPasswordForm(user, request.POST or None))
    if request.method == 'POST' and form.is_valid():
        form.save()
        perfil = S.perfil_de(user)
        perfil.debe_cambiar_clave = False
        perfil.save(update_fields=['debe_cambiar_clave'])
        S.registrar(user, 'ACTIVAR_CUENTA')
        S.notificar([user], 'Bienvenido a Amaus Turnos', 'Tu cuenta quedó activa. Aquí recibirás los avisos de tus turnos.')
        messages.success(request, 'Contraseña creada. Ya puede iniciar sesión con su RUT.')
        return redirect('login')
    return render(request, 'turno/activar.html', {'form': form, 'usuario': user})


@login_required
def notificaciones(request):
    avisos = request.user.notificaciones.all()[:50]
    return render(request, 'turno/notificaciones.html', {'avisos': avisos, 'inicio_url': destino_por_rol(request.user)})


@login_required
def abrir_notificacion(request, pk):
    n = get_object_or_404(Notificacion, pk=pk, usuario=request.user)  # solo sus propios avisos
    if not n.leida:
        n.leida = True
        n.save(update_fields=['leida'])
    destino = n.enlace if n.enlace and url_has_allowed_host_and_scheme(n.enlace, allowed_hosts=None) else 'notificaciones'
    return redirect(destino)


@login_required
@require_POST
def leer_todas(request):
    request.user.notificaciones.filter(leida=False).update(leida=True)
    return redirect('notificaciones')
