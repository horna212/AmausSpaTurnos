"""Presentación legible del historial de auditoría (RNF-09): cada registro se traduce a una frase,
una lista de cambios «antes → después» y un color fijo por usuario."""
import zlib
from datetime import datetime

from django.contrib.auth.models import User
from django.utils import timezone

from .models import Empleado

# código de acción -> (texto, ícono, categoría)
ACCIONES = {
    'ASIGNAR_TURNO': ('Asignó un turno', '➕', 'planificacion'),
    'EDITAR_TURNO': ('Modificó un turno', '✏️', 'planificacion'),
    'EDITAR_TURNO_PUBLICADO': ('Modificó un turno ya publicado', '⚠️', 'planificacion'),
    'ELIMINAR_TURNO': ('Eliminó un turno', '🗑️', 'planificacion'),
    'PUBLICAR_MALLA': ('Publicó la malla', '📢', 'planificacion'),
    'EXPORTAR_REPORTE': ('Exportó un reporte', '📄', 'planificacion'),
    'SOLICITAR_PERMUTA': ('Solicitó una permuta', '🔄', 'permutas'),
    'RESPONDER_PERMUTA': ('Respondió una permuta', '💬', 'permutas'),
    'RESOLVER_PERMUTA': ('Resolvió una permuta', '✅', 'permutas'),
    'CREAR_COLABORADOR': ('Registró un colaborador', '👤', 'personas'),
    'IMPORTAR_COLABORADORES': ('Importó colaboradores desde una planilla', '📥', 'personas'),
    'EDITAR_COLABORADOR': ('Editó un colaborador', '✏️', 'personas'),
    'CREAR_CUENTA': ('Creó una cuenta de acceso', '🔑', 'seguridad'),
    'RESTABLECER_ACCESO': ('Restableció un acceso', '🔑', 'seguridad'),
    'ACTIVAR_CUENTA': ('Activó su cuenta', '🔓', 'seguridad'),
    'CAMBIAR_CLAVE': ('Cambió su contraseña', '🔑', 'seguridad'),
    'BLOQUEO_CUENTA': ('Cuenta bloqueada por intentos fallidos', '⛔', 'seguridad'),
    'BLOQUEO_DOBLE_FACTOR': ('Cuenta bloqueada por códigos de verificación incorrectos', '⛔', 'seguridad'),
    'ACTIVAR_DOBLE_FACTOR': ('Activó la verificación en dos pasos', '🛡️', 'seguridad'),
    'DESACTIVAR_DOBLE_FACTOR': ('Desactivó la verificación en dos pasos', '🛡️', 'seguridad'),
    'REINICIAR_DOBLE_FACTOR': ('Reinició la verificación en dos pasos de una cuenta', '🛡️', 'seguridad'),
    'REGENERAR_CODIGOS_RESPALDO': ('Generó códigos de respaldo nuevos', '🛡️', 'seguridad'),
    'USAR_CODIGO_RESPALDO': ('Ingresó con un código de respaldo', '🛡️', 'seguridad'),
    'SOLICITAR_RECUPERACION': ('Pidió recuperar su contraseña', '✉️', 'seguridad'),
    'RECUPERAR_CLAVE': ('Restableció su contraseña con el enlace del correo', '🔑', 'seguridad'),
    'CREAR_TURNO_CATALOGO': ('Creó un turno del catálogo', '🕒', 'configuracion'),
    'EDITAR_TURNO_CATALOGO': ('Editó un turno del catálogo', '🕒', 'configuracion'),
    'ACTIVAR_TURNO_CATALOGO': ('Activó un turno del catálogo', '🕒', 'configuracion'),
    'DESACTIVAR_TURNO_CATALOGO': ('Desactivó un turno del catálogo', '🕒', 'configuracion'),
    'ELIMINAR_TURNO_CATALOGO': ('Eliminó un turno del catálogo', '🕒', 'configuracion'),
    'EDITAR_REGLA': ('Cambió una regla normativa', '⚖️', 'configuracion'),
    'ENVIAR_COMUNICADO': ('Envió un comunicado', '📣', 'personas'),
    'CONFIRMAR_COMUNICADO': ('Confirmó la lectura de un comunicado', '✅', 'personas'),
    'CREAR_DISENO': ('Creó un diseño de marca', '🎨', 'configuracion'),
    'EDITAR_DISENO': ('Editó un diseño de marca', '🎨', 'configuracion'),
    'IMPORTAR_DISENO': ('Cargó un diseño de marca', '🎨', 'configuracion'),
    'APLICAR_DISENO': ('Aplicó un diseño de marca', '🎨', 'configuracion'),
    'RESTAURAR_DISENO': ('Volvió al diseño original', '🎨', 'configuracion'),
    'ELIMINAR_DISENO': ('Eliminó un diseño de marca', '🎨', 'configuracion'),
}
CATEGORIAS = {
    'planificacion': ('Planificación', 'bg-blue-100 text-blue-800'),
    'permutas': ('Permutas', 'bg-violet-100 text-violet-800'),
    'personas': ('Colaboradores', 'bg-emerald-100 text-emerald-800'),
    'seguridad': ('Seguridad', 'bg-amber-100 text-amber-800'),
    'configuracion': ('Configuración', 'bg-slate-200 text-slate-800'),
    'otros': ('Otros', 'bg-gray-100 text-gray-700'),
}
# color fijo por usuario: (fondo del avatar, chip)
PALETA = [('bg-sky-600', 'bg-sky-100 text-sky-800 border-sky-300'), ('bg-emerald-600', 'bg-emerald-100 text-emerald-800 border-emerald-300'),
          ('bg-violet-600', 'bg-violet-100 text-violet-800 border-violet-300'), ('bg-amber-600', 'bg-amber-100 text-amber-800 border-amber-300'),
          ('bg-rose-600', 'bg-rose-100 text-rose-800 border-rose-300'), ('bg-teal-600', 'bg-teal-100 text-teal-800 border-teal-300'),
          ('bg-indigo-600', 'bg-indigo-100 text-indigo-800 border-indigo-300'), ('bg-orange-600', 'bg-orange-100 text-orange-800 border-orange-300'),
          ('bg-fuchsia-600', 'bg-fuchsia-100 text-fuchsia-800 border-fuchsia-300'), ('bg-lime-700', 'bg-lime-100 text-lime-800 border-lime-300')]
SISTEMA = ('bg-gray-500', 'bg-gray-100 text-gray-700 border-gray-300')

CAMPOS = {'empleado': 'Colaborador', 'colaborador': 'Colaborador', 'turno': 'Turno', 'inicio': 'Inicio', 'fin': 'Término',
          'publicado': 'Publicado', 'rut': 'RUT', 'nombre_completo': 'Nombre', 'sucursal': 'Sucursal',
          'cargo_operativo': 'Cargo', 'tipo_jornada': 'Jornada', 'estado_activo': 'Estado', 'email': 'Correo',
          'titulo': 'Título', 'destino': 'Destino', 'destinatarios': 'Destinatarios', 'archivo': 'Archivo', 'creados': 'Creados', 'con_error': 'Filas con error', 'origen': 'Origen', 'codigo': 'Código', 'horario': 'Horario', 'valor': 'Valor', 'fuente': 'Fuente', 'activo': 'Activo', 'metodo': 'Método',
          'rol': 'Rol', 'desde': 'Desde', 'hasta': 'Hasta', 'turnos': 'Turnos', 'receptor': 'Compañero',
          'estado': 'Estado', 'motivo': 'Motivo', 'minutos': 'Minutos de bloqueo', 'cuenta': 'Cuenta',
          'nombre': 'Nombre', 'nombre_app': 'Nombre de la app', 'empresa': 'Empresa', 'color_primario': 'Color principal',
          'color_acento': 'Color de acento', 'color_menu': 'Color del menú', 'modo': 'Modo de color', 'logo': 'Logo'}
OCULTOS = {'id', 'solicitud'}
ORDEN = ['empleado', 'colaborador', 'rut', 'nombre_completo', 'receptor', 'turno', 'horario', 'codigo', 'valor', 'fuente',
         'sucursal', 'cargo_operativo', 'tipo_jornada', 'email', 'estado_activo', 'estado', 'motivo', 'desde', 'hasta',
         'turnos', 'publicado', 'activo', 'metodo', 'rol']
VALORES = {'metodo': {'temporal': 'Contraseña temporal', 'invitacion': 'Invitación por correo'},
           'tipo_jornada': {'FT': 'Full-Time', 'PT30': 'Part-Time 30 h', 'PT20': 'Part-Time 20 h'},
           'estado': {'PENDIENTE_PAR': 'Pendiente del compañero', 'PENDIENTE_JEFATURA': 'Pendiente de jefatura',
                      'APROBADA': 'Aprobada', 'RECHAZADA': 'Rechazada', 'CANCELADA': 'Cancelada'}}


def color_usuario(nombre, es_persona=True):
    if not es_persona:
        return SISTEMA
    return PALETA[zlib.crc32((nombre or '').encode()) % len(PALETA)]


def _fecha_hora(texto):
    try:
        dt = datetime.fromisoformat(texto)
    except (TypeError, ValueError):
        return texto
    if timezone.is_aware(dt):
        dt = timezone.localtime(dt)
    return dt.strftime('%d/%m/%Y %H:%M')


class Formateador:
    """Traduce los valores guardados en la bitácora a texto legible, con caché de nombres por RUT."""

    def __init__(self, registros):
        ruts = set()
        for b in registros:
            for datos in (b.valor_anterior, b.valor_nuevo):
                if isinstance(datos, dict):
                    for k in ('empleado', 'colaborador', 'receptor', 'rut'):
                        if datos.get(k):
                            ruts.add(str(datos[k]).lower())
        self.nombres = {e.rut.lower(): e.nombre_completo for e in Empleado.objects.filter(rut__in=ruts | {r.upper() for r in ruts})}

    def valor(self, campo, v):
        if v is None or v == '':
            return '—'
        if isinstance(v, bool):
            return 'Sí' if v else 'No'
        if campo == 'estado_activo':
            return 'Activo' if v in (True, 'True') else 'Inactivo'
        if campo in ('empleado', 'colaborador', 'receptor', 'rut'):
            nombre = self.nombres.get(str(v).lower())
            return f'{nombre} ({v})' if nombre else str(v)
        if campo == 'horario':
            return v
        if campo in ('inicio', 'fin'):
            return _fecha_hora(v)
        if campo in ('desde', 'hasta'):
            try:
                return datetime.fromisoformat(v).strftime('%d/%m/%Y')
            except (TypeError, ValueError):
                return v
        return VALORES.get(campo, {}).get(v, str(v))

    def _horario(self, datos):
        """Une inicio y término en un solo dato: «30/11/2026 08:00 – 16:00»."""
        if not datos or 'inicio' not in datos or 'fin' not in datos:
            return datos
        datos = dict(datos)
        ini, fin = self.valor('inicio', datos.pop('inicio')), self.valor('fin', datos.pop('fin'))
        if ini[:10] == fin[:10]:
            fin = fin[11:]
        datos['horario'] = f'{ini} – {fin}'
        return datos

    def _ordenar(self, claves):
        return sorted(claves, key=lambda k: ORDEN.index(k) if k in ORDEN else len(ORDEN))

    def describir(self, b):
        texto, icono, categoria = ACCIONES.get(b.accion_realizada, (b.accion_realizada.replace('_', ' ').capitalize(), '•', 'otros'))
        antes = self._horario(b.valor_anterior if isinstance(b.valor_anterior, dict) else {})
        despues = self._horario(b.valor_nuevo if isinstance(b.valor_nuevo, dict) else {})
        cambios, datos = [], []
        if antes and despues:  # edición: solo lo que cambió
            for k in self._ordenar(set(despues) | set(antes)):
                if k in OCULTOS or antes.get(k) == despues.get(k):
                    continue
                cambios.append((CAMPOS.get(k, k), self.valor(k, antes.get(k)), self.valor(k, despues.get(k))))
        else:
            fuente = despues or antes
            for k in self._ordenar(fuente):
                v = fuente[k]
                if k not in OCULTOS and v not in (None, ''):
                    datos.append((CAMPOS.get(k, k), self.valor(k, v)))
        etiqueta, clases = CATEGORIAS[categoria]
        return {'texto': texto, 'icono': icono, 'categoria': etiqueta, 'clases_categoria': clases,
                'cambios': cambios, 'datos': datos}


def preparar(registros):
    """Devuelve los registros con su descripción, el usuario legible y su color."""
    registros = list(registros)
    fmt = Formateador(registros)
    usuarios = {u.username: u for u in User.objects.filter(username__in={b.id_usuario for b in registros})}
    nombres_rut = {e.rut.lower(): e.nombre_completo for e in Empleado.objects.filter(rut__in=set(usuarios) | {u.upper() for u in usuarios})}
    filas = []
    for b in registros:
        u = usuarios.get(b.id_usuario)
        es_persona = u is not None
        nombre = (nombres_rut.get(b.id_usuario.lower()) or (u.get_full_name() if u else '') or b.id_usuario) if es_persona else \
            {'cargar_demo': 'Carga de demostración', 'sistema': 'Sistema'}.get(b.id_usuario, b.id_usuario)
        avatar, chip = color_usuario(b.id_usuario, es_persona)
        filas.append({'b': b, 'd': fmt.describir(b), 'usuario': b.id_usuario, 'nombre': nombre,
                      'iniciales': ''.join(p[0] for p in nombre.split()[:2]).upper() or '?',
                      'avatar': avatar, 'chip': chip, 'fecha': timezone.localtime(b.marca_temporal_utc)})
    return filas
