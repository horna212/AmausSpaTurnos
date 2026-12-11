"""API REST (Django REST Framework). Toda la API exige sesión (settings) y rol de jefatura."""
import zlib
from datetime import timedelta

from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import AsignacionTurno, Empleado, TurnoCatalogo
from .permisos import EsJefatura
from . import services as S

COLORES = ['#1e40af', '#047857', '#b45309', '#7c3aed', '#be185d', '#0e7490', '#4d7c0f', '#9f1239']


def _error(e):
    codigo = {'NORMATIVA': status.HTTP_403_FORBIDDEN, 'CONFLICTO': status.HTTP_409_CONFLICT,
              'PERMISO': status.HTTP_403_FORBIDDEN}.get(e.codigo, status.HTTP_400_BAD_REQUEST)
    titulo = 'Bloqueo Normativo DT' if e.codigo == 'NORMATIVA' else e.mensaje
    return Response({'error': titulo, 'detalle': ' '.join(e.detalles) or e.mensaje}, status=codigo)


def _aware(valor):
    dt = parse_datetime(valor or '')
    if dt is None:
        return None
    return timezone.make_aware(dt) if timezone.is_naive(dt) else dt


def evento(a):
    e = a.empleado
    color = COLORES[zlib.crc32(e.rut.encode()) % len(COLORES)]
    return {
        'id': str(a.id_asignacion), 'title': f'{e.nombre_completo} · {a.turno.codigo_turno}',
        'start': timezone.localtime(a.rango_efectivo.lower).isoformat(),
        'end': timezone.localtime(a.rango_efectivo.upper).isoformat(),
        'backgroundColor': color, 'borderColor': '#dc2626' if a.publicado else color,
        'extendedProps': {'empleado': str(e.pk), 'rut': e.rut, 'cargo': e.cargo_operativo, 'nombre': e.nombre_completo,
                          'turno': a.turno.codigo_turno, 'publicado': a.publicado},
    }


class TurnosAPIView(APIView):
    """GET: eventos para FullCalendar. POST: asignar turno (RF-03, RF-04, RF-05, RNF-05)."""
    permission_classes = [EsJefatura]

    def get(self, request):
        desde, hasta = _aware(request.GET.get('start')), _aware(request.GET.get('end'))
        qs = AsignacionTurno.objects.select_related('empleado', 'turno')
        if desde and hasta:
            qs = qs.filter(rango_efectivo__overlap=(desde, hasta))
        if request.GET.get('sucursal'):
            qs = qs.filter(empleado__sucursal=request.GET['sucursal'])
        if request.GET.get('cargo'):
            qs = qs.filter(empleado__cargo_operativo=request.GET['cargo'])
        return Response([evento(a) for a in qs])

    def post(self, request):
        empleado = Empleado.objects.filter(pk=request.data.get('empleado_id')).first()
        turno = TurnoCatalogo.objects.filter(pk=request.data.get('turno_id')).first()
        if not empleado or not turno:
            return Response({'error': 'Datos incompletos o empleado/turno no encontrado'}, status=400)
        inicio, fin = _aware(request.data.get('inicio')), _aware(request.data.get('fin'))
        if not inicio:
            fecha = parse_date(request.data.get('fecha_ejecucion') or '')
            if not fecha:
                return Response({'error': 'Debe indicar la fecha o el rango del turno'}, status=400)
            inicio, fin = S.rango_desde_catalogo(turno, fecha)
        try:
            a = S.asignar_turno(request.user, empleado, turno, inicio, fin)
        except S.ErrorNegocio as e:
            return _error(e)
        return Response({'mensaje': 'Turno asignado exitosamente', 'id': str(a.pk), 'evento': evento(a)},
                        status=status.HTTP_201_CREATED)


class TurnoDetalleAPIView(APIView):
    """PATCH: mover o cambiar duración (arrastre en la grilla). DELETE: eliminar."""
    permission_classes = [EsJefatura]

    def patch(self, request, pk):
        a = get_object_or_404(AsignacionTurno.objects.select_related('empleado', 'turno'), pk=pk)
        inicio, fin = _aware(request.data.get('inicio')), _aware(request.data.get('fin'))
        if not inicio or not fin:
            return Response({'error': 'Debe indicar inicio y fin'}, status=400)
        try:
            a = S.mover_turno(request.user, a, inicio, fin)
        except S.ErrorNegocio as e:
            return _error(e)
        return Response({'mensaje': 'Turno actualizado', 'evento': evento(a)})

    def delete(self, request, pk):
        a = get_object_or_404(AsignacionTurno, pk=pk)
        try:
            S.eliminar_turno(request.user, a)
        except S.ErrorNegocio as e:
            return _error(e)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PublicarAPIView(APIView):
    permission_classes = [EsJefatura]

    def post(self, request):
        desde, hasta = parse_date(request.data.get('desde') or ''), parse_date(request.data.get('hasta') or '')
        if not desde or not hasta:
            return Response({'error': 'Debe indicar desde y hasta'}, status=400)
        n = S.publicar_malla(request.user, desde, hasta, request.data.get('sucursal') or None)
        return Response({'mensaje': f'{n} turnos publicados'})


class CoberturaAPIView(APIView):
    permission_classes = [EsJefatura]

    def get(self, request):
        desde = parse_date(request.GET.get('desde') or '') or timezone.localdate()
        hasta = parse_date(request.GET.get('hasta') or '') or desde + timedelta(days=6)
        return Response(S.cobertura(desde, hasta, request.GET.get('sucursal') or None))


class AsignarTurnoAPIView(TurnosAPIView):
    """Ruta anterior /api/asignar-turno/, se mantiene por compatibilidad."""
    http_method_names = ['post', 'options']
