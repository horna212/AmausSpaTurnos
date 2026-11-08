from rest_framework import status, views
from rest_framework.response import Response
from django.utils.dateparse import parse_datetime
from django.shortcuts import render
from .models import Empleado, TurnoCatalogo, AsignacionTurno
from .services import MotorReglasDT



class AsignarTurnoAPIView(views.APIView):
    def post(self, request):
        empleado_id = request.data.get('empleado_id')
        turno_id = request.data.get('turno_id')
        fecha = request.data.get('fecha_ejecucion')
        inicio_str = request.data.get('inicio') # Espera formato: YYYY-MM-DD HH:MM:SS
        fin_str = request.data.get('fin') # Espera formato: YYYY-MM-DD HH:MM:SS
        
        try:
            empleado = Empleado.objects.get(pk=empleado_id)
            turno = TurnoCatalogo.objects.get(pk=turno_id)
            
            # Convertimos los textos a objetos datetime
            inicio = parse_datetime(inicio_str)
            fin = parse_datetime(fin_str)
            
            # Usamos una tupla estándar de Python en lugar de DateTimeTZRange
            rango_solicitado = (inicio, fin)
            
        except Exception:
            return Response({"error": "Datos incompletos o empleado/turno no encontrado"}, status=status.HTTP_400_BAD_REQUEST)

        # 1. Validar la regla de negocio (Capa lógica)
        es_valido, mensaje = MotorReglasDT.validar_descanso_12_horas(empleado, rango_solicitado)
        
        if not es_valido:
            return Response({"error": "Bloqueo Normativo DT", "detalle": mensaje}, status=status.HTTP_403_FORBIDDEN)
            
        # 2. Persistencia transaccional (Capa de datos)
        try:
            nueva_asignacion = AsignacionTurno.objects.create(
                empleado=empleado,
                turno=turno,
                fecha_ejecucion=fecha,
                rango_efectivo=rango_solicitado
            )
            return Response({"mensaje": "Turno asignado exitosamente", "id": nueva_asignacion.id_asignacion}, status=status.HTTP_201_CREATED)
        
        except Exception as e:
            # Si el turno se traslapa con otro simultáneo, PostgreSQL lanza una excepción de Integridad
            return Response({"error": "Conflicto de horario", "detalle": "El trabajador ya tiene un turno asignado en ese rango horario."}, status=status.HTTP_409_CONFLICT)

# renderidado interfaz principal de usuario
def portal_movil(request):
    return render(request, 'turno/index.html')

# Renderizado FullCalendar para jefatura
def panel_supervisor(request):
    return render(request, 'turno/supervisor.html')

