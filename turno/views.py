import csv
from datetime import date, datetime, timedelta

from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group, User
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date

from .forms import AltaColaboradorForm
from .models import (AsignacionTurno, BitacoraAuditoria, Empleado, IntentoAcceso, ReglaNormativa,
                     SolicitudPermuta, TurnoCatalogo)
from .permisos import destino_por_rol, rol_requerido, tiene_rol
from . import services as S

MAX_INTENTOS = 3
MINUTOS_BLOQUEO = 15


# ----------------------------------------------------------------------------- acceso (RF-01)
class LoginConBloqueo(auth_views.LoginView):
    """Bloquea la cuenta 15 minutos tras 3 intentos fallidos y redirige según el rol."""
    template_name = 'turno/login.html'
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        nombre = (request.POST.get('username') or '').strip().lower()
        reg, _ = IntentoAcceso.objects.get_or_create(usuario=nombre)
        if reg.bloqueado_hasta and reg.bloqueado_hasta > timezone.now():
            minutos = int((reg.bloqueado_hasta - timezone.now()).total_seconds() // 60) + 1
            form = self.get_form()
            return self.render_to_response(self.get_context_data(
                form=form, bloqueado=True, minutos=minutos))
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        nombre = (self.request.POST.get('username') or '').strip().lower()
        reg, _ = IntentoAcceso.objects.get_or_create(usuario=nombre)
        reg.intentos_fallidos += 1
        bloqueado = False
        if reg.intentos_fallidos >= MAX_INTENTOS:
            reg.bloqueado_hasta = timezone.now() + timedelta(minutes=MINUTOS_BLOQUEO)
            reg.intentos_fallidos = 0
            bloqueado = True
            S.registrar(nombre, 'BLOQUEO_CUENTA', None, {'minutos': MINUTOS_BLOQUEO})
        reg.save()
        return self.render_to_response(self.get_context_data(
            form=form, bloqueado=bloqueado, minutos=MINUTOS_BLOQUEO,
            restantes=MAX_INTENTOS - reg.intentos_fallidos if not bloqueado else 0))

    def form_valid(self, form):
        IntentoAcceso.objects.filter(usuario=form.get_user().username.lower()).update(
            intentos_fallidos=0, bloqueado_hasta=None)
        return super().form_valid(form)

    def get_success_url(self):
        return self.get_redirect_url() or _url(destino_por_rol(self.request.user))


def _url(nombre):
    from django.urls import reverse
    return reverse(nombre)


def service_worker(request):
    """Sirve el Service Worker desde la raíz para que su alcance sea todo el sitio."""
    from django.contrib.staticfiles import finders
    ruta = finders.find('turno/sw.js')
    with open(ruta, encoding='utf-8') as f:
        return HttpResponse(f.read(), content_type='application/javascript')


@login_required
def inicio(request):
    return redirect(destino_por_rol(request.user))


# ----------------------------------------------------------------------------- portal (RF-08 a RF-10)
@rol_requerido('Operario')
def portal_movil(request):
    emp = getattr(request.user, 'empleado', None)
    if emp is None:
        return render(request, 'turno/index.html', {'sin_ficha': True})
    ahora = timezone.now()
    turnos = (AsignacionTurno.objects.filter(empleado=emp, publicado=True, rango_efectivo__endswith__gte=ahora)
              .select_related('turno').order_by('rango_efectivo')[:14])
    companeros = Empleado.objects.filter(cargo_operativo=emp.cargo_operativo, sucursal=emp.sucursal,
                                         estado_activo=True).exclude(pk=emp.pk)
    recibidas = SolicitudPermuta.objects.filter(receptor=emp, estado='PENDIENTE_PAR').select_related(
        'emisor', 'turno_original__turno')
    emitidas = SolicitudPermuta.objects.filter(emisor=emp).select_related(
        'receptor', 'turno_original__turno')[:10]
    return render(request, 'turno/index.html', {
        'empleado': emp, 'turnos': turnos, 'companeros': companeros,
        'recibidas': recibidas, 'emitidas': emitidas, 'tab': request.GET.get('tab', 'turnos')})


@rol_requerido('Operario')
def solicitar_permuta(request):
    if request.method == 'POST':
        emp = request.user.empleado
        try:
            a = get_object_or_404(AsignacionTurno, pk=request.POST.get('asignacion'))
            receptor = get_object_or_404(Empleado, pk=request.POST.get('receptor'))
            S.crear_permuta(request.user, emp, a, receptor)
            messages.success(request, f'Solicitud enviada a {receptor.nombre_completo}.')
        except S.ErrorNegocio as e:
            messages.error(request, e.mensaje)
    return redirect('/portal/?tab=solicitudes')


@rol_requerido('Operario')
def responder_permuta(request, pk):
    if request.method == 'POST':
        s = get_object_or_404(SolicitudPermuta, pk=pk)
        try:
            s = S.responder_permuta(request.user, s, request.user.empleado, request.POST.get('acepta') == '1')
            if s.estado == 'PENDIENTE_JEFATURA':
                messages.success(request, 'Aceptó la permuta; queda pendiente de aprobación de la jefatura.')
            elif s.estado == 'RECHAZADA':
                messages.error(request, s.motivo_rechazo_jefatura)
            else:
                messages.info(request, 'Rechazó la solicitud.')
        except S.ErrorNegocio as e:
            messages.error(request, e.mensaje)
    return redirect('/portal/?tab=solicitudes')


# ----------------------------------------------------------------------------- supervisor (RF-03 a RF-07, RF-12, RF-13)
@rol_requerido('Supervisor', 'Administrador')
def inicio_supervisor(request):
    hoy = timezone.localdate()
    lunes = hoy - timedelta(days=hoy.weekday())
    domingo = lunes + timedelta(days=6)
    turnos = AsignacionTurno.objects.filter(fecha_ejecucion__range=(lunes, domingo))
    return render(request, 'turno/inicio_supervisor.html', {
        'menu_administrador': tiene_rol(request.user, 'Administrador'),
        'lunes': lunes, 'domingo': domingo,
        'publicados': turnos.filter(publicado=True).count(),
        'borradores': turnos.filter(publicado=False).count(),
        'permutas': SolicitudPermuta.objects.filter(estado='PENDIENTE_JEFATURA').count(),
    })


def _sucursal_actual(request):
    sucursales = list(Empleado.objects.values_list('sucursal', flat=True).distinct().order_by('sucursal'))
    actual = request.GET.get('sucursal')
    if actual not in sucursales:
        actual = sucursales[0] if sucursales else ''
    return actual, sucursales


@rol_requerido('Supervisor', 'Administrador')
def panel_supervisor(request):
    sucursal, sucursales = _sucursal_actual(request)
    pendientes = SolicitudPermuta.objects.filter(estado='PENDIENTE_JEFATURA').select_related(
        'emisor', 'receptor', 'turno_original__turno')
    if sucursal:
        pendientes = pendientes.filter(emisor__sucursal=sucursal)
    return render(request, 'turno/supervisor.html', {
        'menu_administrador': tiene_rol(request.user, 'Administrador'),
        'sucursal': sucursal, 'sucursales': sucursales, 'pendientes': pendientes,
        'empleados': Empleado.objects.filter(sucursal=sucursal, estado_activo=True),
        'catalogo': TurnoCatalogo.objects.all()})


@rol_requerido('Supervisor', 'Administrador')
def resolver_permuta(request, pk):
    if request.method == 'POST':
        s = get_object_or_404(SolicitudPermuta, pk=pk)
        try:
            S.resolver_permuta(request.user, s, request.POST.get('aprobar') == '1', request.POST.get('motivo', ''))
            messages.success(request, 'Solicitud resuelta.')
        except S.ErrorNegocio as e:
            messages.error(request, e.mensaje + (': ' + ' '.join(e.detalles) if e.detalles else ''))
    return redirect(request.META.get('HTTP_REFERER') or 'panel-supervisor')


@rol_requerido('Supervisor', 'Administrador')
def exportar_csv(request):
    """RF-13: reporte de turnos por rango de fechas y sucursal en CSV (abre en Excel)."""
    hoy = timezone.localdate()
    desde = parse_date(request.GET.get('desde') or '') or hoy.replace(day=1)
    hasta = parse_date(request.GET.get('hasta') or '') or hoy
    sucursal = request.GET.get('sucursal')
    qs = AsignacionTurno.objects.filter(fecha_ejecucion__range=(desde, hasta)).select_related('empleado', 'turno')
    if sucursal:
        qs = qs.filter(empleado__sucursal=sucursal)
    resp = HttpResponse(content_type='text/csv; charset=utf-8')
    resp['Content-Disposition'] = f'attachment; filename="turnos_{desde}_{hasta}.csv"'
    resp.write('﻿')
    w = csv.writer(resp, delimiter=';')
    w.writerow(['Fecha', 'RUT', 'Colaborador', 'Sucursal', 'Cargo', 'Turno', 'Inicio', 'Término', 'Horas', 'Publicado'])
    for a in qs.order_by('fecha_ejecucion', 'empleado__nombre_completo'):
        i, f = timezone.localtime(a.rango_efectivo.lower), timezone.localtime(a.rango_efectivo.upper)
        w.writerow([a.fecha_ejecucion, a.empleado.rut, a.empleado.nombre_completo, a.empleado.sucursal,
                    a.empleado.cargo_operativo, a.turno.codigo_turno, f'{i:%H:%M}', f'{f:%H:%M}',
                    f'{(f - i).total_seconds() / 3600:.1f}'.replace('.', ','), 'Sí' if a.publicado else 'No'])
    S.registrar(request.user, 'EXPORTAR_REPORTE', None, {'desde': str(desde), 'hasta': str(hasta), 'sucursal': sucursal})
    return resp


# ----------------------------------------------------------------------------- administración (RF-02)
def _guardar_colaborador(autor, form):
    colaborador = form.instance
    usuario = colaborador.rut.lower()
    clave = form.cleaned_data['password']
    try:
        with transaction.atomic():
            form.save()
            if clave:
                cuenta = User.objects.create_user(
                    username=usuario, password=clave, first_name=colaborador.nombre_completo)
                cuenta.groups.add(Group.objects.get(name=form.cleaned_data['rol']))
                colaborador.usuario = cuenta
                colaborador.save(update_fields=['usuario'])
            datos = {campo: form.cleaned_data[campo] for campo in ('rut', 'nombre_completo', 'sucursal',
                                                                   'cargo_operativo', 'tipo_jornada')}
            S.registrar(autor, 'CREAR_COLABORADOR', None, {**datos, 'cuenta': bool(clave)})
    except IntegrityError:
        if Empleado.objects.filter(rut=colaborador.rut).exists():
            form.add_error('rut', 'Ya existe un colaborador con este RUT.')
        elif clave and User.objects.filter(username__iexact=usuario).exists():
            form.add_error('rut', 'Ya existe una cuenta con este RUT.')
        else:
            raise
        return False
    return True


@rol_requerido('Administrador')
def panel_administrador(request):
    accion = request.POST.get('action') if request.method == 'POST' else None
    form_crear = AltaColaboradorForm(request.POST if accion == 'crear' else None)
    if accion == 'crear' and form_crear.is_valid() and _guardar_colaborador(request.user, form_crear):
        messages.success(request, f'Colaborador {form_crear.instance.nombre_completo} registrado.')
        return redirect('panel-administrador')
    if accion == 'editar':
        datos = {k: (request.POST.get(k) or '').strip() for k in
                 ('rut', 'nombre_completo', 'sucursal', 'cargo_operativo', 'tipo_jornada')}
        try:
            emp = Empleado.objects.get(id_empleado=request.POST.get('id_empleado'))
            anterior = {k: getattr(emp, k) for k in datos} | {'estado_activo': emp.estado_activo}
            for k, v in datos.items():
                setattr(emp, k, v)
            emp.estado_activo = request.POST.get('estado_activo') == 'True'
            emp.save()
            if emp.usuario:
                emp.usuario.is_active = emp.estado_activo  # baja lógica también bloquea el acceso
                emp.usuario.save(update_fields=['is_active'])
            S.registrar(request.user, 'EDITAR_COLABORADOR', anterior,
                        {k: getattr(emp, k) for k in datos} | {'estado_activo': emp.estado_activo})
            messages.success(request, f'Datos de {emp.nombre_completo} actualizados.')
        except Exception as e:  # noqa: BLE001 - se informa al usuario sin detalles internos
            messages.error(request, 'No se pudo guardar: verifique que el RUT no esté repetido y que los datos sean válidos.')
        return redirect('panel-administrador')

    vista = 'colaboradores' if form_crear.is_bound else request.GET.get('vista', 'colaboradores')
    ctx = {'vista': vista, 'empleados': Empleado.objects.select_related('usuario').all(), 'form_crear': form_crear}
    if vista == 'catalogo':
        ctx['catalogo'] = TurnoCatalogo.objects.all()
        ctx['reglas'] = ReglaNormativa.objects.order_by('codigo')
    elif vista == 'auditoria':
        ctx['bitacora'] = BitacoraAuditoria.objects.all()[:200]
    return render(request, 'turno/admin_dashboard.html', ctx)
