from django.contrib.auth import views as auth_views
from django.urls import path

from . import api, views

urlpatterns = [
    path('login/', views.LoginConBloqueo.as_view(), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('', views.inicio, name='inicio'),
    path('sw.js', views.service_worker, name='service-worker'),
    path('portal/', views.portal_movil, name='portal-movil'),
    path('permutas/solicitar/', views.solicitar_permuta, name='solicitar-permuta'),
    path('permutas/<uuid:pk>/responder/', views.responder_permuta, name='responder-permuta'),
    path('permutas/<uuid:pk>/resolver/', views.resolver_permuta, name='resolver-permuta'),
    path('supervisor/', views.panel_supervisor, name='panel-supervisor'),
    path('supervisor/inicio/', views.inicio_supervisor, name='inicio-supervisor'),
    path('reportes/turnos.csv', views.exportar_csv, name='exportar-csv'),
    path('administrador/', views.panel_administrador, name='panel-administrador'),
    # API REST
    path('api/turnos/', api.TurnosAPIView.as_view(), name='api-turnos'),
    path('api/turnos/<uuid:pk>/', api.TurnoDetalleAPIView.as_view(), name='api-turno-detalle'),
    path('api/publicar/', api.PublicarAPIView.as_view(), name='api-publicar'),
    path('api/cobertura/', api.CoberturaAPIView.as_view(), name='api-cobertura'),
    path('api/asignar-turno/', api.AsignarTurnoAPIView.as_view(), name='api-asignar-turno'),
]
