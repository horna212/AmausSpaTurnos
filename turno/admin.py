from django.contrib import admin

from .models import (AsignacionTurno, BitacoraAuditoria, Empleado, IntentoAcceso, ReglaNormativa,
                     SolicitudPermuta, TurnoCatalogo)

admin.site.site_header = "Administración Amaus Turnos"
admin.site.site_title = "Portal Admin Amaus"
admin.site.index_title = "Gestión de Personal y Operaciones"


@admin.register(Empleado)
class EmpleadoAdmin(admin.ModelAdmin):
    list_display = ('rut', 'nombre_completo', 'sucursal', 'cargo_operativo', 'tipo_jornada', 'usuario', 'estado_activo')
    list_filter = ('sucursal', 'tipo_jornada', 'estado_activo', 'cargo_operativo')
    search_fields = ('rut', 'nombre_completo')


@admin.register(TurnoCatalogo)
class TurnoCatalogoAdmin(admin.ModelAdmin):
    list_display = ('codigo_turno', 'hora_inicio', 'hora_fin')


@admin.register(ReglaNormativa)
class ReglaNormativaAdmin(admin.ModelAdmin):
    """RNF-10: los topes se actualizan aquí cuando cambia la ley, sin tocar el código."""
    list_display = ('codigo', 'valor', 'descripcion', 'fuente')
    list_editable = ('valor',)


@admin.register(AsignacionTurno)
class AsignacionTurnoAdmin(admin.ModelAdmin):
    list_display = ('empleado', 'turno', 'fecha_ejecucion', 'publicado')
    list_filter = ('fecha_ejecucion', 'publicado', 'empleado__sucursal')
    search_fields = ('empleado__nombre_completo', 'empleado__rut')
    date_hierarchy = 'fecha_ejecucion'

    def has_change_permission(self, request, obj=None):
        return False  # los cambios pasan por la grilla, que aplica el motor de reglas y la auditoría

    def has_add_permission(self, request):
        return False


@admin.register(SolicitudPermuta)
class SolicitudPermutaAdmin(admin.ModelAdmin):
    list_display = ('emisor', 'receptor', 'turno_original', 'estado', 'fecha_creacion')
    list_filter = ('estado',)
    readonly_fields = [f.name for f in SolicitudPermuta._meta.fields]


@admin.register(IntentoAcceso)
class IntentoAccesoAdmin(admin.ModelAdmin):
    list_display = ('usuario', 'intentos_fallidos', 'bloqueado_hasta')


@admin.register(BitacoraAuditoria)
class BitacoraAuditoriaAdmin(admin.ModelAdmin):
    list_display = ('id_usuario', 'accion_realizada', 'marca_temporal_utc')
    list_filter = ('accion_realizada',)
    search_fields = ('id_usuario', 'accion_realizada')
    readonly_fields = ('id_usuario', 'marca_temporal_utc', 'accion_realizada', 'valor_anterior', 'valor_nuevo')

    # RNF-09: bitácora inmutable
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
