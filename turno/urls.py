from django.urls import path
from .views import *
from django.contrib.auth import views as auth_views

urlpatterns = [
    
    path('login/', auth_views.LoginView.as_view(template_name='turno/login.html'), name='login'),
    path('', portal_movil, name='portal-movil'),
    path('administrador/', panel_administrador, name='panel-administrador'),
    
    path('supervisor/', panel_supervisor, name='panel-supervisor'),
    path('api/asignar-turno/', AsignarTurnoAPIView.as_view(), name='api-asignar-turno'),



]