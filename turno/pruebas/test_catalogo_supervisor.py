"""El supervisor administra el catálogo de turnos (crear, editar, desactivar) y ve las reglas normativas sin
poder modificarlas ni eliminar turnos; el permiso se verifica en el servidor."""
from turno import services as S
from turno.models import BitacoraAuditoria, Notificacion, ReglaNormativa, TurnoCatalogo

URL = '/supervisor/turnos-y-reglas/'


def test_supervisor_ve_turnos_y_reglas_sin_botones_de_admin(cliente_supervisor, catalogo):
    r = cliente_supervisor.get(URL)
    html = r.content.decode()
    assert r.status_code == 200
    assert 'APERTURA' in html and 'Reglas normativas' in html
    assert 'abrirRegla' not in html and 'modalRegla' not in html      # reglas solo de lectura
    assert 'value="eliminar"' not in html                            # sin botón de eliminar


def test_supervisor_crea_edita_y_desactiva_turnos(cliente_supervisor, supervisor):
    cliente_supervisor.post('/administrador/turnos/', {'action': 'crear', 'codigo_turno': 'cierre',
                                                       'hora_inicio': '15:00', 'hora_fin': '23:00'})
    t = TurnoCatalogo.objects.get(codigo_turno='CIERRE')
    cliente_supervisor.post('/administrador/turnos/', {'action': 'editar', 'id_turno': t.pk, 'codigo_turno': 'CIERRE',
                                                       'hora_inicio': '14:00', 'hora_fin': '22:00'})
    r = cliente_supervisor.post('/administrador/turnos/', {'action': 'desactivar', 'id_turno': t.pk})
    t.refresh_from_db()
    assert str(t.hora_inicio) == '14:00:00' and not t.activo
    assert r.url == URL
    assert BitacoraAuditoria.objects.filter(id_usuario=supervisor.username,
                                            accion_realizada='DESACTIVAR_TURNO_CATALOGO').exists()


def test_supervisor_no_puede_eliminar_turnos(cliente_supervisor, catalogo):
    r = cliente_supervisor.post('/administrador/turnos/', {'action': 'eliminar', 'id_turno': catalogo.pk})
    assert r.status_code == 403
    assert TurnoCatalogo.objects.filter(pk=catalogo.pk).exists()


def test_supervisor_no_puede_editar_reglas(cliente_supervisor):
    regla = ReglaNormativa.objects.get(codigo='TOPE_SEMANAL_LEGAL')
    antes = regla.valor
    r = cliente_supervisor.post(f'/administrador/reglas/{regla.pk}/', {'valor': '30'})
    regla.refresh_from_db()
    assert r.status_code == 403 and regla.valor == antes


def test_operario_no_entra_a_turnos_y_reglas(client, empleado):
    client.force_login(empleado.usuario)
    assert client.get(URL).status_code == 403
    assert client.post('/administrador/turnos/', {'action': 'crear', 'codigo_turno': 'X',
                                                  'hora_inicio': '08:00', 'hora_fin': '12:00'}).status_code == 403


def test_administrador_es_redirigido_a_su_panel(client, administrador):
    client.force_login(administrador)
    assert client.get(URL).url == '/administrador/?vista=catalogo'


def test_cambio_de_regla_avisa_a_los_supervisores(administrador, supervisor):
    regla = ReglaNormativa.objects.get(codigo='TOPE_SEMANAL_LEGAL')
    S.actualizar_regla(administrador, regla, '40')
    aviso = Notificacion.objects.get(usuario=supervisor)
    assert 'de 42 a 40' in aviso.mensaje and aviso.enlace.endswith('#reglas')
    S.actualizar_regla(administrador, regla, '40')                   # mismo valor: no repite el aviso
    assert Notificacion.objects.filter(usuario=supervisor).count() == 1
