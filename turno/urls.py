from django.urls import path
from .views import AsignarTurnoAPIView

urlpatterns = [
    path('api/asignar-turno/', AsignarTurnoAPIView.as_view(), name='api-asignar-turno'),
    
]