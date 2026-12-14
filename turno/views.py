import csv
from datetime import date, datetime, timedelta

from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group, User
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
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
        user = form.get_user()
        IntentoAcceso.objects.filter(usuario=user.username.lower()).update(
            intentos_fallidos=0, bloqueado_hasta=None)
        from . import doble_factor as DF
        if DF.activo(user):  # contraseña correcta: falta el segundo factor antes de abrir la sesión
            from .views_seguridad import iniciar_verificacion
            return iniciar_verificacion(self.request, user, self.get_redirect_url())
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
    empleados = list(Empleado.objects.filter(sucursal=sucursal, estado_activo=True))
    topes = {}
    for e in empleados:  # un cálculo por tipo de jornada, no por colaborador
        if e.tipo_jornada not in topes:
            topes[e.tipo_jornada] = S.MotorReglasDT.obtener_tope_horas(e)
    datos = [{'id': str(e.pk), 'nombre': e.nombre_completo, 'cargo': e.cargo_operativo,
              'jornada': e.get_tipo_jornada_display(), 'tope': topes[e.tipo_jornada]} for e in empleados]
    return render(request, 'turno/supervisor.html', {
        'sucursal': sucursal, 'sucursales': sucursales, 'pendientes': pendientes, 'empleados': empleados,
        'datos_empleados': datos, 'cargos': sorted({e.cargo_operativo for e in empleados}),
        'catalogo': TurnoCatalogo.objects.filter(activo=True),
        'codigos_catalogo': list(TurnoCatalogo.objects.order_by('id_turno').values_list('codigo_turno', flat=True)),
        'horarios_catalogo': [{'inicio': f'{t.hora_inicio:%H:%M}', 'fin': f'{t.hora_fin:%H:%M}'}
                              for t in TurnoCatalogo.objects.filter(activo=True)]})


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


# ----------------------------------------------------------------------------- administración (RF-02, RNF-10)
def _enviar_invitacion(request, user, conexion=None):
    """Envía al colaborador el enlace para definir su contraseña. Devuelve (enlace, enviado).
    Si el servidor de correo falla, la cuenta igual queda creada y el administrador recibe el enlace para entregarlo."""
    import logging
    from django.conf import settings
    from django.contrib.auth.tokens import default_token_generator
    from django.core.mail import send_mail
    from django.urls import reverse
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode
    enlace = _enlace_activacion(request, user)
    try:
        send_mail('Activa tu cuenta de Amaus Turnos',
                  f'Hola {user.first_name}:\n\nSe creó tu cuenta en Amaus Turnos. Tu usuario es tu RUT ({user.username}).\n'
                  f'Para crear tu contraseña, ingresa al siguiente enlace (vence en 72 horas y sirve una sola vez):\n\n{enlace}\n\n'
                  'Si no esperabas este correo, ignóralo.', settings.DEFAULT_FROM_EMAIL, [user.email], connection=conexion)
    except Exception:  # servidor de correo caído, credenciales erróneas o sin internet
        logging.getLogger(__name__).exception('No se pudo enviar la invitación a %s', user.email)
        return enlace, False
    return enlace, True


def _enlace_activacion(request, user):
    from django.contrib.auth.tokens import default_token_generator
    from django.urls import reverse
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode
    from .enlaces import url_absoluta
    return url_absoluta(request, reverse('activar-cuenta', args=[
        urlsafe_base64_encode(force_bytes(user.pk)), default_token_generator.make_token(user)]))


def _compartir_activacion(request, user, empleado):
    """Enlace de activación para entregar por WhatsApp u otro medio cuando el colaborador no tiene correo.
    Se comparte el enlace (un solo uso, 72 horas) y nunca una contraseña."""
    from urllib.parse import quote
    from .contexto import _marca
    enlace = _enlace_activacion(request, user)
    app = _marca()['nombre_app']
    texto = (f'Hola {empleado.nombre_completo.split()[0]}: se creó tu cuenta en {app}. Tu usuario es tu RUT ({user.username}). '
             f'Crea tu contraseña en este enlace (vence en 72 horas y sirve una sola vez): {enlace}')
    return {'enlace': enlace, 'whatsapp': 'https://wa.me/?text=' + quote(texto)}


def _correo_local():
    """True si los correos no salen del servidor (se escriben en el registro), como en desarrollo sin SMTP."""
    from django.conf import settings
    return not settings.EMAIL_BACKEND.endswith('smtp.EmailBackend')


def _informar_acceso(request, empleado, user, clave, metodo):
    """Guarda en la sesión (en el servidor, no en una cookie) el dato que el administrador debe ver una sola vez."""
    from django.conf import settings
    dato = {'nombre': empleado.nombre_completo, 'usuario': user.username, 'metodo': metodo}
    if metodo == 'temporal':
        dato['clave'] = clave
    elif metodo == 'enlace':
        dato.update(_compartir_activacion(request, user, empleado))
    else:
        enlace, enviado = _enviar_invitacion(request, user)
        dato['email'] = user.email
        dato['enviado'] = enviado
        if not enviado or _correo_local():
            dato['enlace'] = enlace  # en desarrollo o si el correo falló, para entregarlo de otra forma
    request.session['acceso_generado'] = dato


def _guardar_colaborador(request, form):
    """Crea la ficha y su cuenta de acceso en una sola transacción. Devuelve el colaborador o None si hubo conflicto."""
    colaborador = form.instance
    metodo, rol = form.cleaned_data['metodo'], form.cleaned_data['rol']
    try:
        with transaction.atomic():
            form.save()
            datos = {campo: form.cleaned_data[campo] for campo in ('rut', 'nombre_completo', 'sucursal',
                                                                   'cargo_operativo', 'tipo_jornada', 'email')}
            S.registrar(request.user, 'CREAR_COLABORADOR', None, {**datos, 'rol': rol, 'metodo': metodo})
            user, clave = S.preparar_acceso(request.user, colaborador, rol, metodo)
            _informar_acceso(request, colaborador, user, clave, metodo)
    except IntegrityError:
        if Empleado.objects.filter(rut=colaborador.rut).exists():
            form.add_error('rut', 'Ya existe un colaborador con este RUT.')
        elif User.objects.filter(username__iexact=colaborador.rut.lower()).exists():
            form.add_error('rut', 'Ya existe una cuenta con este RUT.')
        else:
            raise
        return None
    except S.ErrorNegocio as e:
        form.add_error(None, e.mensaje)
        return None
    return colaborador


def _contexto_catalogo():
    """Datos de la vista «Turnos y reglas», compartida por el administrador y el supervisor."""
    ctx = {}
    ctx['catalogo'] = TurnoCatalogo.objects.all()
    unidades = {'DOTACION_MIN_DIA': 'personas', 'DOMINGOS_LIBRES_MES': 'domingos'}
    cambios = {}
    for b in BitacoraAuditoria.objects.filter(accion_realizada='EDITAR_REGLA').order_by('-marca_temporal_utc')[:200]:
        codigo = (b.valor_nuevo or {}).get('codigo')
        if codigo and codigo not in cambios:
            cambios[codigo] = b
    nombres = {u.username: (u.get_full_name() or u.username)
               for u in User.objects.filter(username__in=[b.id_usuario for b in cambios.values()])}
    ctx['reglas'] = [{'r': r, 'limites': S.LIMITES_REGLAS.get(r.codigo, (0, 999, False)),
                      'unidad': unidades.get(r.codigo, 'h'),
                      'cambio': cambios.get(r.codigo), 'autor': nombres.get(getattr(cambios.get(r.codigo), 'id_usuario', ''), '')}
                     for r in ReglaNormativa.objects.order_by('codigo')]
    ctx['tope_diario'] = float(S.MotorReglasDT.regla('TOPE_DIARIO_HORAS'))
    ctx['en_uso'] = set(AsignacionTurno.objects.values_list('turno_id', flat=True).distinct())
    return ctx


@rol_requerido('Administrador')
def panel_administrador(request):
    accion = request.POST.get('action') if request.method == 'POST' else None
    form_crear = AltaColaboradorForm(request.POST if accion == 'crear' else None)
    if accion == 'crear' and form_crear.is_valid() and _guardar_colaborador(request, form_crear):
        messages.success(request, f'Colaborador {form_crear.instance.nombre_completo} registrado.')
        return redirect('panel-administrador')
    if accion in ('acceso', 'editar'):
        action = accion
        datos = {k: (request.POST.get(k) or '').strip() for k in
                 ('nombre_completo', 'sucursal', 'cargo_operativo', 'tipo_jornada', 'email')}
        try:
            if action == 'acceso':
                emp = get_object_or_404(Empleado, id_empleado=request.POST.get('id_empleado'))
                metodo = request.POST.get('metodo') or 'temporal'
                with transaction.atomic():
                    user, clave = S.preparar_acceso(request.user, emp, request.POST.get('rol') or 'Operario', metodo)
                    _informar_acceso(request, emp, user, clave, metodo)
                messages.success(request, f'Acceso de {emp.nombre_completo} actualizado.')
            elif action == 'editar':
                emp = get_object_or_404(Empleado, id_empleado=request.POST.get('id_empleado'))
                anterior = {k: getattr(emp, k) for k in datos} | {'estado_activo': emp.estado_activo}
                for k, v in datos.items():
                    setattr(emp, k, v)
                emp.estado_activo = request.POST.get('estado_activo') == 'True'
                emp.full_clean(exclude=['usuario'])
                emp.save()
                if emp.usuario:
                    emp.usuario.is_active = emp.estado_activo  # baja lógica también bloquea el acceso
                    emp.usuario.email = emp.email
                    emp.usuario.save(update_fields=['is_active', 'email'])
                S.registrar(request.user, 'EDITAR_COLABORADOR', anterior,
                            {k: getattr(emp, k) for k in datos} | {'estado_activo': emp.estado_activo})
                messages.success(request, f'Datos de {emp.nombre_completo} actualizados.')
        except S.ErrorNegocio as e:
            messages.error(request, e.mensaje)
        except Exception:  # noqa: BLE001 - se informa al usuario sin detalles internos
            messages.error(request, 'No se pudo guardar: revise que los datos sean válidos (por ejemplo, el formato del correo).')
        return redirect('panel-administrador')

    vista = 'colaboradores' if form_crear.is_bound else request.GET.get('vista', 'colaboradores')
    ctx = {'vista': vista, 'acceso_generado': request.session.pop('acceso_generado', None), 'form_crear': form_crear,
           'importacion': request.session.get('importacion'),
           'importacion_resultado': request.session.pop('importacion_resultado', None)}
    if vista == 'catalogo':
        ctx.update(_contexto_catalogo())
    elif vista == 'apariencia':
        from .models import Marca
        from . import marcas as MK
        disenos = list(Marca.objects.all())
        ctx['disenos'] = [{'m': m, 'texto': MK.texto_para(m.color_primario)} for m in disenos]
        ctx['editando'] = next((m for m in disenos if str(m.pk) == request.GET.get('editar')), None)
        ctx['nuevo'] = request.GET.get('nuevo') == '1'
        ctx['modos'] = Marca.MODOS
    elif vista == 'auditoria':
        from django.core.paginator import Paginator
        from urllib.parse import urlencode
        from . import auditoria as AU
        filtros = {k: (request.GET.get(k) or '').strip() for k in ('usuario', 'categoria', 'desde', 'hasta')}
        qs = BitacoraAuditoria.objects.all()
        if filtros['usuario']:
            qs = qs.filter(id_usuario=filtros['usuario'])
        if filtros['categoria']:
            qs = qs.filter(accion_realizada__in=[k for k, v in AU.ACCIONES.items() if v[2] == filtros['categoria']])
        if parse_date(filtros['desde']):
            qs = qs.filter(marca_temporal_utc__date__gte=parse_date(filtros['desde']))
        if parse_date(filtros['hasta']):
            qs = qs.filter(marca_temporal_utc__date__lte=parse_date(filtros['hasta']))
        pagina = Paginator(qs, 40).get_page(request.GET.get('pagina'))
        hoy = timezone.localdate()
        ctx.update({'filas': AU.preparar(pagina.object_list), 'pagina': pagina, 'filtros': filtros,
                    'hoy': hoy, 'ayer': hoy - timedelta(days=1),
                    'usuarios_bitacora': BitacoraAuditoria.objects.order_by('id_usuario').values_list('id_usuario', flat=True).distinct(),
                    'categorias': [(k, v[0]) for k, v in AU.CATEGORIAS.items() if k != 'otros'],
                    'qs_filtros': urlencode({'vista': 'auditoria', **{k: v for k, v in filtros.items() if v}})})
    else:
        q = (request.GET.get('q') or '').strip()
        empleados = Empleado.objects.select_related('usuario__perfil')
        if q:
            from django.db.models import Q
            empleados = empleados.filter(Q(nombre_completo__icontains=q) | Q(rut__icontains=q) |
                                         Q(sucursal__icontains=q) | Q(cargo_operativo__icontains=q))
        ctx.update({'empleados': empleados, 'q': q})
    return render(request, 'turno/admin_dashboard.html', ctx)


@rol_requerido('Supervisor', 'Administrador')
def catalogo_supervisor(request):
    """El supervisor ve el catálogo de turnos (que puede editar y desactivar) y las reglas normativas (solo lectura)."""
    if tiene_rol(request.user, 'Administrador'):
        return redirect('/administrador/?vista=catalogo')
    return render(request, 'turno/catalogo_supervisor.html', _contexto_catalogo())


@rol_requerido('Administrador', 'Supervisor')
def catalogo_turnos(request):
    """Alta, edición y desactivación de turnos del catálogo sin entrar a /admin. Solo el administrador elimina."""
    es_admin = tiene_rol(request.user, 'Administrador')
    volver = '/administrador/?vista=catalogo' if es_admin else reverse('catalogo-supervisor')
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'eliminar' and not es_admin:
            raise PermissionDenied('Solo el administrador puede eliminar turnos del catálogo; puede desactivarlo.')
        turno = None
        if request.POST.get('id_turno'):
            turno = get_object_or_404(TurnoCatalogo, pk=request.POST.get('id_turno'))
        try:
            if action in ('crear', 'editar'):
                t = S.guardar_turno_catalogo(request.user, request.POST, turno if action == 'editar' else None)
                messages.success(request, f'Turno {t.codigo_turno} guardado.')
            elif action in ('activar', 'desactivar') and turno:
                S.cambiar_estado_turno_catalogo(request.user, turno, action == 'activar')
                messages.success(request, f'Turno {turno.codigo_turno} {"activado" if action == "activar" else "desactivado"}.')
            elif action == 'eliminar' and turno:
                S.eliminar_turno_catalogo(request.user, turno)
                messages.success(request, 'Turno eliminado.')
        except S.ErrorNegocio as e:
            messages.error(request, e.mensaje)
    return redirect(volver)


@rol_requerido('Administrador')
def editar_regla(request, pk):
    if request.method == 'POST':
        regla = get_object_or_404(ReglaNormativa, pk=pk)
        try:
            S.actualizar_regla(request.user, regla, request.POST.get('valor'), request.POST.get('fuente'))
            messages.success(request, f'Regla «{regla.descripcion}» actualizada a {regla.valor.normalize():f}.')
        except S.ErrorNegocio as e:
            messages.error(request, e.mensaje)
    return redirect('/administrador/?vista=catalogo#reglas')


# ----------------------------------------------------------------------------- importación de colaboradores
@rol_requerido('Administrador')
def plantilla_importacion(request):
    from .importacion import plantilla
    r = HttpResponse(plantilla(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    r['Content-Disposition'] = 'attachment; filename="plantilla-colaboradores.xlsx"'
    return r


@rol_requerido('Administrador')
def importar_colaboradores(request):
    """Paso 1 (revisar): lee la planilla y guarda la vista previa en la sesión, sin crear nada.
    Paso 2 (confirmar): crea las fichas válidas con su cuenta y envía las invitaciones."""
    from django.core.mail import get_connection
    from . import importacion as I
    volver = redirect('/administrador/?vista=colaboradores')
    if request.method != 'POST':
        return volver
    accion = request.POST.get('action')
    if accion == 'cancelar':
        request.session.pop('importacion', None)
        return volver
    if accion == 'revisar':
        try:
            filas = I.leer(request.FILES.get('archivo'))
        except S.ErrorNegocio as e:
            messages.error(request, e.mensaje)
            return volver
        validas, errores = I.revisar(filas)
        request.session['importacion'] = {'archivo': request.FILES['archivo'].name[:80], 'validas': validas, 'errores': errores}
        return volver
    if accion != 'confirmar':
        return volver
    previa = request.session.pop('importacion', None)
    if not previa:
        messages.error(request, 'La revisión expiró. Vuelva a cargar la planilla.')
        return volver
    creados, fallidos = [], []
    conexion = get_connection()  # una sola conexión al servidor de correo para todas las invitaciones
    for fila in previa['validas']:
        form = I.formulario(fila['valores'])
        if not form.is_valid():  # alguien pudo registrar el mismo RUT entre la revisión y la confirmación
            fallidos.append({'fila': fila['fila'], 'nombre': fila['nombre'], 'error': ' '.join(e for l in form.errors.values() for e in l)})
            continue
        metodo, rol = form.cleaned_data['metodo'], form.cleaned_data['rol']
        try:
            with transaction.atomic():
                empleado = form.save()
                datos = {c: form.cleaned_data[c] for c in ('rut', 'nombre_completo', 'sucursal', 'cargo_operativo', 'tipo_jornada', 'email')}
                S.registrar(request.user, 'CREAR_COLABORADOR', None, {**datos, 'rol': rol, 'metodo': metodo, 'origen': 'importación'})
                user, clave = S.preparar_acceso(request.user, empleado, rol, metodo)
        except (IntegrityError, S.ErrorNegocio) as e:
            fallidos.append({'fila': fila['fila'], 'nombre': fila['nombre'], 'error': getattr(e, 'mensaje', 'Ya existe un colaborador o una cuenta con este RUT.')})
            continue
        dato = {'nombre': empleado.nombre_completo, 'usuario': user.username, 'metodo': metodo}
        if metodo == 'temporal':
            dato['clave'] = clave
        else:
            from django.conf import settings
            enlace, enviado = _enviar_invitacion(request, user, conexion)
            dato.update(email=user.email, enviado=enviado)
            if not enviado or _correo_local():
                dato['enlace'] = enlace
        creados.append(dato)
    S.registrar(request.user, 'IMPORTAR_COLABORADORES', None,
                {'archivo': previa['archivo'], 'creados': len(creados), 'con_error': len(previa['errores']) + len(fallidos)})
    request.session['importacion_resultado'] = {'creados': creados, 'fallidos': fallidos}
    return volver


# ----------------------------------------------------------------------------- apariencia: diseños de marca
@rol_requerido('Administrador')
def disenos_marca(request):
    """Crear, editar, aplicar, cargar (JSON), eliminar diseños y volver al diseño original."""
    from .models import Marca
    from . import marcas as MK
    destino = '/administrador/?vista=apariencia'
    if request.method != 'POST':
        return redirect(destino)
    accion = request.POST.get('action')
    marca = get_object_or_404(Marca, pk=request.POST['id']) if request.POST.get('id') else None
    try:
        if accion in ('crear', 'editar'):
            archivo = request.FILES.get('logo')
            m = MK.guardar(request.user, request.POST, archivo.read(MK.MAX_LOGO + 1) if archivo else None,
                           marca if accion == 'editar' else None, quitar_logo=request.POST.get('quitar_logo') == '1')
            if request.POST.get('aplicar') == '1':
                MK.aplicar(request.user, m)
            messages.success(request, f'Diseño «{m.nombre}» guardado' + (' y aplicado.' if request.POST.get('aplicar') == '1' else '.'))
        elif accion == 'aplicar' and marca:
            MK.aplicar(request.user, marca)
            messages.success(request, f'Diseño «{marca.nombre}» aplicado en toda la plataforma.')
        elif accion == 'original':
            MK.aplicar(request.user, None)
            messages.success(request, 'Se restauró el diseño original de Amaus.')
        elif accion == 'eliminar' and marca:
            MK.eliminar(request.user, marca)
            messages.success(request, 'Diseño eliminado.')
        elif accion == 'importar':
            archivo = request.FILES.get('archivo')
            if not archivo:
                raise S.ErrorNegocio('Seleccione un archivo de diseño (.json).', 'VALIDACION')
            m = MK.importar(request.user, archivo.read(MK.MAX_ARCHIVO + 1), aplicar_ahora=request.POST.get('aplicar') == '1')
            messages.success(request, f'Diseño «{m.nombre}» cargado' + (' y aplicado.' if m.activa else '.'))
        elif accion == 'ejemplos':
            import pathlib
            n = 0
            for ruta in sorted((pathlib.Path(__file__).parent / 'disenos_ejemplo').glob('*.json')):
                MK.importar(request.user, ruta.read_bytes())
                n += 1
            messages.success(request, f'Se agregaron {n} diseños de ejemplo.')
    except S.ErrorNegocio as e:
        messages.error(request, e.mensaje)
        if accion in ('crear', 'editar'):
            return redirect(destino + (f'&editar={marca.pk}' if marca else '&nuevo=1'))
    return redirect(destino)


@rol_requerido('Administrador')
def exportar_diseno(request, pk):
    """Descarga el diseño como archivo JSON para llevarlo a otra instalación o compartirlo."""
    import json
    from django.utils.text import slugify
    from .models import Marca
    from . import marcas as MK
    m = get_object_or_404(Marca, pk=pk)
    resp = HttpResponse(json.dumps(MK.exportar(m), ensure_ascii=False, indent=2), content_type='application/json; charset=utf-8')
    resp['Content-Disposition'] = f'attachment; filename="diseno-{slugify(m.nombre) or m.pk}.json"'
    return resp
