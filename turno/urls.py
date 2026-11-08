from django.urls import path
from .views import *


urlpatterns = [
    path('', portal_movil, name='portal-movil'),
    path('supervisor/', panel_supervisor, name='panel-supervisor'),
    path('api/asignar-turno/', AsignarTurnoAPIView.as_view(), name='api-asignar-turno'),



]