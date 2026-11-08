from django.contrib import admin
from .models import Empleado, TurnoCatalogo, AsignacionTurno, SolicitudPermuta, BitacoraAuditoria

# Modificar el texto de la cabecera del panel de administración
admin.site.site_header = "Administración Amaus Turnos"
admin.site.site_title = "Portal Admin Amaus"
admin.site.index_title = "Gestión de Personal y Operaciones"

@admin.register(Empleado)
class EmpleadoAdmin(admin.ModelAdmin):
    list_display = ('rut', 'nombre_completo', 'sucursal', 'cargo_operativo', 'tipo_jornada', 'estado_activo')
    list_filter = ('sucursal', 'tipo_jornada', 'estado_activo', 'cargo_operativo')
    search_fields = ('rut', 'nombre_completo')
    ordering = ('nombre_completo',)
    list_editable = ('estado_activo',) # Permite activar/desactivar operarios rápidamente

@admin.register(TurnoCatalogo)
class TurnoCatalogoAdmin(admin.ModelAdmin):
    list_display = ('codigo_turno', 'hora_inicio', 'hora_fin')
    search_fields = ('codigo_turno',)
    ordering = ('hora_inicio',)

@admin.register(AsignacionTurno)
class AsignacionTurnoAdmin(admin.ModelAdmin):
    list_display = ('empleado', 'turno', 'fecha_ejecucion', 'publicado')
    list_filter = ('fecha_ejecucion', 'publicado', 'empleado__sucursal')
    search_fields = ('empleado__nombre_completo', 'empleado__rut', 'turno__codigo_turno')
    date_hierarchy = 'fecha_ejecucion' # Agrega un navegador por fechas en la parte superior
    list_editable = ('publicado',)

@admin.register(SolicitudPermuta)
class SolicitudPermutaAdmin(admin.ModelAdmin):
    list_display = ('emisor', 'receptor', 'turno_original', 'estado')
    list_filter = ('estado',)
    search_fields = ('emisor__nombre_completo', 'receptor__nombre_completo', 'emisor__rut')

@admin.register(BitacoraAuditoria)
class BitacoraAuditoriaAdmin(admin.ModelAdmin):
    list_display = ('id_usuario', 'accion_realizada', 'marca_temporal_utc')
    list_filter = ('accion_realizada', 'marca_temporal_utc')
    search_fields = ('id_usuario', 'accion_realizada')
    
    # RNF-09: Asegurar la inmutabilidad de la bitácora desde el panel
    readonly_fields = ('id_usuario', 'marca_temporal_utc', 'accion_realizada', 'valor_anterior', 'valor_nuevo')

    def has_add_permission(self, request):
        return False # Nadie puede crear registros manuales
        
    def has_change_permission(self, request, obj=None):
        return False # Nadie puede editar
        
    def has_delete_permission(self, request, obj=None):
        return False # Nadie puede borrar el historial

    