"""Gestor de diseños de marca: validación, contraste, carga/exportación de archivos y aplicación."""
import base64
import json

import pytest

from turno import marcas as MK
from turno import services as S
from turno.models import BitacoraAuditoria, Marca

pytestmark = pytest.mark.django_db
PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 64
DATOS = {'nombre': 'Local de prueba', 'nombre_app': 'Turnos Prueba', 'empresa': 'Empresa ficticia',
         'color_primario': '#c62828', 'color_acento': '#fbc02d', 'color_menu': '#5d1010'}


def test_contraste_elige_texto_legible():
    assert MK.texto_para('#fbc02d') == '#111827'   # amarillo: texto oscuro
    assert MK.texto_para('#1e40af') == '#ffffff'   # azul oscuro: texto blanco
    v = MK.variables(Marca(**DATOS))
    assert MK.contraste(v['enlace'], '#ffffff') >= 4.5  # el amarillo no se usa como texto sobre blanco
    assert MK.contraste(v['primario-texto'], DATOS['color_primario']) >= 4.5


@pytest.mark.parametrize('campo,valor', [('color_primario', 'rojo'), ('color_acento', '#12345'), ('nombre', '  '),
                                         ('nombre_app', 'x' * 41)])
def test_guardar_valida_campos(administrador, campo, valor):
    with pytest.raises(S.ErrorNegocio):
        MK.guardar(administrador, {**DATOS, campo: valor})


def test_logo_solo_imagenes_seguras(administrador):
    m = MK.guardar(administrador, DATOS, logo=PNG)
    assert m.logo.startswith('data:image/png;base64,')
    with pytest.raises(S.ErrorNegocio):  # un SVG puede contener código
        MK.guardar(administrador, {**DATOS, 'nombre': 'Otro'}, logo=b'<svg onload="alert(1)"></svg>')
    with pytest.raises(S.ErrorNegocio):
        MK.guardar(administrador, {**DATOS, 'nombre': 'Grande'}, logo=PNG + b'\x00' * MK.MAX_LOGO)


def test_aplicar_y_volver_al_original(client, administrador):
    a = MK.guardar(administrador, DATOS)
    b = MK.guardar(administrador, {**DATOS, 'nombre': 'Segundo'})
    MK.aplicar(administrador, a)
    MK.aplicar(administrador, b)
    assert list(Marca.objects.filter(activa=True)) == [b]   # solo un diseño aplicado
    client.force_login(administrador)
    html = client.get('/perfil/').content.decode()
    assert 'Turnos Prueba' in html and '--m-primario: #c62828' in html
    MK.aplicar(administrador, None)
    assert not Marca.objects.filter(activa=True).exists()
    assert 'data-marca' not in client.get('/perfil/').content.decode().split('</head>')[0].split('tema.css')[1]
    assert BitacoraAuditoria.objects.filter(accion_realizada='RESTAURAR_DISENO').exists()


def test_exportar_e_importar_conserva_el_diseno(client, administrador):
    m = MK.guardar(administrador, DATOS, logo=PNG)
    client.force_login(administrador)
    r = client.get(f'/administrador/disenos/{m.pk}/exportar/')
    assert r['Content-Disposition'].startswith('attachment; filename="diseno-local-de-prueba')
    contenido = r.content
    m.delete()
    nuevo = MK.importar(administrador, contenido, aplicar_ahora=True)
    assert (nuevo.nombre_app, nuevo.color_acento, nuevo.logo, nuevo.activa) == ('Turnos Prueba', '#fbc02d', m.logo, True)


@pytest.mark.parametrize('contenido', [b'no es json', json.dumps({'formato': 'otro'}).encode(),
                                       json.dumps({'formato': 'amaus-diseno', 'version': 1, 'nombre': 'X', 'nombre_app': 'X',
                                                   'colores': {'primario': '#000000', 'acento': '#ffffff', 'menu': '#000000'},
                                                   'logo': 'data:image/svg+xml;base64,' + base64.b64encode(b'<svg/>').decode()}).encode()])
def test_importar_rechaza_archivos_invalidos(administrador, contenido):
    with pytest.raises(S.ErrorNegocio):
        MK.importar(administrador, contenido)
    assert not Marca.objects.exists()


def test_cargar_diseno_desde_el_panel_y_ejemplos(client, administrador):
    from django.core.files.uploadedfile import SimpleUploadedFile
    client.force_login(administrador)
    archivo = SimpleUploadedFile('d.json', json.dumps({'formato': 'amaus-diseno', 'version': 1, 'nombre': 'Cargado',
                                 'nombre_app': 'App Cargada', 'colores': {'primario': '#123456', 'acento': '#abcdef',
                                                                          'menu': '#000000'}}).encode())
    client.post('/administrador/disenos/', {'action': 'importar', 'archivo': archivo, 'aplicar': '1'})
    assert Marca.objects.get(activa=True).nombre_app == 'App Cargada'
    client.post('/administrador/disenos/', {'action': 'ejemplos'})
    ejemplos = Marca.objects.filter(nombre__endswith='(ejemplo)')
    assert ejemplos.count() == 7
    assert sum(m.logo.startswith('data:image/png') for m in ejemplos) == 5  # los otros dos esperan el logo del usuario
    assert ejemplos.get(nombre__startswith='Comida rápida nocturna').modo == 'oscuro'
    assert client.get('/administrador/?vista=apariencia').status_code == 200


def test_no_se_elimina_el_diseno_aplicado(administrador):
    m = MK.guardar(administrador, DATOS)
    MK.aplicar(administrador, m)
    with pytest.raises(S.ErrorNegocio):
        MK.eliminar(administrador, m)


@pytest.mark.parametrize('rol', ['supervisor', 'empleado'])
def test_solo_el_administrador_gestiona_disenos(client, request, rol):
    u = request.getfixturevalue(rol)
    client.force_login(getattr(u, 'usuario', u))
    assert client.post('/administrador/disenos/', {'action': 'original'}).status_code == 403


def test_el_diseno_puede_imponer_el_modo_oscuro(client, administrador):
    from turno.models import PerfilUsuario
    PerfilUsuario.objects.update_or_create(usuario=administrador, defaults={'tema': 'claro'})
    m = MK.guardar(administrador, {**DATOS, 'modo': 'oscuro'})
    MK.aplicar(administrador, m)
    client.force_login(administrador)
    html = client.get('/perfil/').content.decode()
    assert "forzado = 'oscuro'" in html and 'usa siempre el modo oscuro' in html
    administrador.perfil.refresh_from_db()
    assert administrador.perfil.tema == 'claro'  # la preferencia del usuario se conserva para otros diseños
    assert MK.exportar(m)['modo'] == 'oscuro'
    with pytest.raises(S.ErrorNegocio):
        MK.guardar(administrador, {**DATOS, 'nombre': 'Otro', 'modo': 'neon'})


@pytest.mark.parametrize('primario,menu', [('#ad1457', '#4a0d2b'), ('#da291c', '#0b0b0b'), ('#ffc72c', '#111111'), ('#1e40af', '#111827')])
def test_fondo_de_pagina_teñido_y_legible(primario, menu):
    v = MK.variables(Marca(**{**DATOS, 'color_primario': primario, 'color_menu': menu}))
    assert MK.contraste(v['fondo'], '#1f2937') >= 7            # texto normal en modo claro
    assert MK.contraste(v['fondo-oscuro'], '#e2e8f0') >= 7     # texto normal en modo oscuro
    assert MK.luminancia(v['fondo-oscuro']) > MK.luminancia(menu)  # el menú se distingue del interior
