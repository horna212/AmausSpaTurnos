from django.contrib.auth import views as auth_views
from django.urls import path

from . import api, views, views_comunicados, views_cuenta, views_seguridad

urlpatterns = [
    path('login/', views.LoginConBloqueo.as_view(), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('login/verificar/', views_seguridad.verificar_2fa, name='verificar-2fa'),
    path('recuperar/', views_seguridad.recuperar_clave, name='recuperar-clave'),
    path('recuperar/<uidb64>/<token>/', views_seguridad.restablecer_clave, name='restablecer-clave'),
    path('', views.inicio, name='inicio'),
    path('sw.js', views.service_worker, name='service-worker'),
    path('portal/', views.portal_movil, name='portal-movil'),
    path('permutas/solicitar/', views.solicitar_permuta, name='solicitar-permuta'),
    path('permutas/<uuid:pk>/responder/', views.responder_permuta, name='responder-permuta'),
    path('permutas/<uuid:pk>/resolver/', views.resolver_permuta, name='resolver-permuta'),
    path('supervisor/', views.panel_supervisor, name='panel-supervisor'),
    path('supervisor/inicio/', views.inicio_supervisor, name='inicio-supervisor'),
    path('supervisor/turnos-y-reglas/', views.catalogo_supervisor, name='catalogo-supervisor'),
    path('reportes/turnos.csv', views.exportar_csv, name='exportar-csv'),
    path('administrador/', views.panel_administrador, name='panel-administrador'),
    path('administrador/turnos/', views.catalogo_turnos, name='catalogo-turnos'),
    path('administrador/reglas/<int:pk>/', views.editar_regla, name='editar-regla'),
    path('administrador/colaboradores/importar/', views.importar_colaboradores, name='importar-colaboradores'),
    path('administrador/colaboradores/plantilla.xlsx', views.plantilla_importacion, name='plantilla-importacion'),
    path('administrador/disenos/', views.disenos_marca, name='disenos-marca'),
    path('administrador/disenos/<int:pk>/exportar/', views.exportar_diseno, name='exportar-diseno'),
    path('comunicados/', views_comunicados.comunicados, name='comunicados'),
    path('comunicados/<int:pk>/', views_comunicados.comunicado, name='comunicado'),
    path('comunicados/<int:pk>/confirmar/', views_comunicados.confirmar_comunicado, name='confirmar-comunicado'),
    # cuenta del usuario
    path('perfil/', views_cuenta.perfil, name='perfil'),
    path('perfil/clave/', views_cuenta.cambiar_clave, name='cambiar-clave'),
    path('perfil/doble-factor/', views_seguridad.doble_factor, name='doble-factor'),
    path('activar/<uidb64>/<token>/', views_cuenta.activar_cuenta, name='activar-cuenta'),
    path('notificaciones/', views_cuenta.notificaciones, name='notificaciones'),
    path('notificaciones/<int:pk>/', views_cuenta.abrir_notificacion, name='abrir-notificacion'),
    path('notificaciones/leer-todas/', views_cuenta.leer_todas, name='leer-notificaciones'),
    # API REST
    path('api/turnos/', api.TurnosAPIView.as_view(), name='api-turnos'),
    path('api/turnos/<uuid:pk>/', api.TurnoDetalleAPIView.as_view(), name='api-turno-detalle'),
    path('api/publicar/', api.PublicarAPIView.as_view(), name='api-publicar'),
    path('api/cobertura/', api.CoberturaAPIView.as_view(), name='api-cobertura'),
    path('api/asignar-turno/', api.AsignarTurnoAPIView.as_view(), name='api-asignar-turno'),
]
