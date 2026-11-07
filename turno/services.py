from datetime import timedelta
from django.db.models import Sum
from .models import *

class MotorReglasDT:
    @staticmethod
    def validar_descanso_12_horas(empleado, nuevo_inicio):
        """Valida que existan 12 horas de descanso desde el último turno."""
        ultimo_turno = AsignacionTurno.objects.filter(
            empleado=empleado,
            rango_efectivo__endswith__lte=nuevo_inicio
        ).order_by('-rango_efectivo').first()
        
        if ultimo_turno:
            fin_ultimo_turno = ultimo_turno.rango_efectivo.upper
            diferencia = nuevo_inicio - fin_ultimo_turno
            if diferencia < timedelta(hours=12):
                return False, "Incumple descanso mínimo de 12 horas (Art. 35 DT)."
        return True, "Descanso validado."

    @staticmethod
    def validar_tope_semanal(empleado, horas_nuevo_turno, fecha_inicio_semana, fecha_fin_semana):
        """Valida que no se supere la jornada semanal máxima (ej. 40 horas)."""
        # Se obtiene el tope desde la tabla paramétrica o del empleado
        tope_horas = empleado.jornada_semanal_max 
        
        # Se suman las horas de los turnos ya asignados en esa semana
        turnos_semana = AsignacionTurno.objects.filter(
            empleado=empleado,
            fecha_ejecucion__range=[fecha_inicio_semana, fecha_fin_semana]
        )
        
        # Lógica simplificada de suma (asumiendo que se calcula la duración del rango)
        horas_acumuladas = 0 # Aquí iría la consulta de agregación
        
        if (horas_acumuladas + horas_nuevo_turno) > tope_horas:
            return False, f"Incumple tope semanal de {tope_horas} horas."
        return True, "Jornada semanal validada."