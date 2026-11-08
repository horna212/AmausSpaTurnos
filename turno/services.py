from datetime import timedelta
from .models import AsignacionTurno

class MotorReglasDT:
    @staticmethod
    def validar_descanso_12_horas(empleado, nuevo_rango_efectivo):
        """
        Valida que existan al menos 12 horas de descanso ininterrumpido 
        entre el fin del último turno y el inicio del nuevo.
        """
        # Extraemos el inicio del nuevo turno (el primer elemento de la tupla enviada por la API)
        nuevo_inicio = nuevo_rango_efectivo[0]
        
        # Buscamos el turno inmediatamente anterior de este trabajador
        ultimo_turno = AsignacionTurno.objects.filter(
            empleado=empleado,
            rango_efectivo__endswith__lte=nuevo_inicio
        ).order_by('-rango_efectivo').first()
        
        if ultimo_turno:
            # En PostgreSQL, el límite superior del rango se obtiene con .upper
            fin_ultimo_turno = ultimo_turno.rango_efectivo.upper
            diferencia = nuevo_inicio - fin_ultimo_turno
            
            if diferencia < timedelta(hours=12):
                return False, f"Incumple descanso mínimo de 12 horas. Descanso actual: {diferencia}."
                
        return True, "Descanso legal validado."

    @staticmethod
    def obtener_tope_horas(empleado):
        """Retorna el límite legal según el contrato (RF-02)"""
        if empleado.tipo_jornada == 'FT': 
            return 40
        elif empleado.tipo_jornada == 'PT30': 
            return 30
        elif empleado.tipo_jornada == 'PT20': 
            return 20
        return 40 # Por defecto

    @staticmethod
    def validar_tope_semanal(empleado, horas_nuevo_turno, horas_acumuladas_semana):
        """Bloquea asignaciones si superan el contrato (RF-05)"""
        tope_horas = MotorReglasDT.obtener_tope_horas(empleado)
        
        if (horas_acumuladas_semana + horas_nuevo_turno) > tope_horas:
            return False, f"Incumple tope semanal. Contrato: {tope_horas} hrs."
            
        return True, "Jornada semanal validada."