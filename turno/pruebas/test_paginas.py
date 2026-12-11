"""Prueba de humo: cada página responde sin errores para el rol que corresponde."""
import pytest
from turno import services as S

@pytest.mark.parametrize('url', ['/administrador/', '/administrador/?vista=catalogo', '/administrador/?vista=auditoria',
                                 '/administrador/?q=Colab', '/supervisor/', '/perfil/', '/perfil/clave/', '/notificaciones/'])
def test_paginas_admin(client, administrador, empleado, catalogo, url):
    S.notificar([administrador], 'Hola', 'x', '/perfil/')
    client.force_login(administrador)
    r = client.get(url)
    assert r.status_code == 200, url

@pytest.mark.parametrize('url', ['/portal/', '/portal/?tab=solicitudes', '/perfil/', '/notificaciones/'])
def test_paginas_operario(client, empleado, url):
    client.force_login(empleado.usuario)
    assert client.get(url).status_code == 200

def test_login_y_activar_invalido(client, db):
    assert client.get('/login/').status_code == 200
    assert client.get('/activar/xx/yy/').status_code == 400
