"""Comunicados del supervisor o de RR. HH. a los colaboradores, con confirmación de lectura."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .models import Comunicado, Empleado, LecturaComunicado
from .permisos import roles_de
from . import services as S
from .enlaces import es_local, url_absoluta


def _es_jefatura(user):
    return bool(roles_de(user) & {'Supervisor', 'Administrador'})


@login_required
def comunicados(request):
    jefatura = _es_jefatura(request.user)
    if request.method == 'POST':
        if not jefatura:
            raise Http404
        try:
            c = S.crear_comunicado(request.user, request.POST.get('titulo'), request.POST.get('mensaje'),
                                   request.POST.get('sucursal'), request.POST.get('cargo'),
                                   request.POST.get('por_correo') == '1', url_absoluta(request, '/'))
            messages.success(request, f'Comunicado enviado a {c.lecturas.count()} colaboradores.')
            return redirect('comunicado', pk=c.pk)
        except S.ErrorNegocio as e:
            messages.error(request, e.mensaje)
            return redirect('comunicados')
    ctx = {'jefatura': jefatura, 'enlace_local': es_local(request)}
    if jefatura:
        ctx['enviados'] = (Comunicado.objects.select_related('autor')
                           .annotate(total=Count('lecturas'), confirmados=Count('lecturas', filter=Q(lecturas__confirmado__isnull=False)))[:50])
        activos = Empleado.objects.filter(estado_activo=True)
        ctx['sucursales'] = sorted(set(activos.values_list('sucursal', flat=True)))
        ctx['cargos'] = sorted(set(activos.values_list('cargo_operativo', flat=True)))
    ctx['recibidos'] = (LecturaComunicado.objects.filter(usuario=request.user).select_related('comunicado__autor')
                        .order_by('confirmado', '-comunicado__creado')[:50])
    return render(request, 'turno/comunicados.html', ctx)


@login_required
def comunicado(request, pk):
    c = get_object_or_404(Comunicado.objects.select_related('autor'), pk=pk)
    lectura = c.lecturas.filter(usuario=request.user).first()
    jefatura = _es_jefatura(request.user)
    if lectura is None and not jefatura:
        raise Http404  # solo los destinatarios y las jefaturas ven el comunicado
    ctx = {'c': c, 'lectura': lectura, 'jefatura': jefatura}
    if jefatura:
        lecturas = list(c.lecturas.select_related('usuario', 'usuario__empleado').order_by('confirmado', 'usuario__first_name'))
        ctx.update(lecturas=lecturas, confirmados=sum(1 for l in lecturas if l.confirmado), total=len(lecturas))
    return render(request, 'turno/comunicado.html', ctx)


@login_required
@require_POST
def confirmar_comunicado(request, pk):
    c = get_object_or_404(Comunicado, pk=pk)
    try:
        S.confirmar_comunicado(request.user, c)
        messages.success(request, 'Gracias: quedó registrado que leíste el comunicado.')
    except S.ErrorNegocio:
        raise Http404
    return redirect('comunicado', pk=pk)
