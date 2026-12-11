"""Diseños de marca: validación, contraste de colores, importación/exportación y aplicación.

Un diseño se guarda en la base de datos y se puede exportar o cargar como archivo JSON
(formato «amaus-diseno», versión 1). El logo viaja dentro del archivo como imagen PNG, JPEG o WebP."""
import base64
import json
import re

from django.db import transaction

from .models import Marca
from . import services as S

FORMATO, VERSION = 'amaus-diseno', 1
MAX_LOGO = 300 * 1024          # bytes de la imagen
MAX_ARCHIVO = 600 * 1024       # bytes del JSON (el logo en base64 ocupa un tercio más)
HEX = re.compile(r'^#[0-9a-fA-F]{6}$')
ORIGINAL = {'nombre_app': 'Amaus Turnos', 'empresa': 'Amaus SpA',
            'color_primario': '#1e40af', 'color_acento': '#2563eb', 'color_menu': '#111827', 'logo': ''}
FIRMAS = {b'\x89PNG\r\n\x1a\n': 'png', b'\xff\xd8\xff': 'jpeg'}


# ----------------------------------------------------------------------------- colores y contraste (WCAG 2.x)
def _rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def _hex(rgb):
    return '#' + ''.join(f'{max(0, min(255, round(c))):02x}' for c in rgb)


def luminancia(h):
    def canal(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (canal(c) for c in _rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contraste(a, b):
    la, lb = sorted((luminancia(a), luminancia(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def mezclar(a, b, t):
    """Mezcla el color a con b (t = proporción de b)."""
    return _hex(tuple(x + (y - x) * t for x, y in zip(_rgb(a), _rgb(b))))


def texto_para(fondo):
    """Blanco o casi negro, el que se lea mejor sobre el fondo."""
    return '#ffffff' if contraste(fondo, '#ffffff') >= contraste(fondo, '#111827') else '#111827'


def legible_sobre(fondo, *candidatos, minimo=4.5):
    """Primer color candidato que cumple el contraste mínimo sobre el fondo; si ninguno, se oscurece o aclara."""
    for c in candidatos:
        if contraste(c, fondo) >= minimo:
            return c
    base, destino = candidatos[0], ('#000000' if luminancia(fondo) > 0.4 else '#ffffff')
    for paso in range(1, 11):
        c = mezclar(base, destino, paso / 10)
        if contraste(c, fondo) >= minimo:
            return c
    return texto_para(fondo)


def variables(marca):
    """Variables CSS del diseño, con colores de texto calculados para que todo se lea (WCAG AA)."""
    p, a, m = marca.color_primario, marca.color_acento, marca.color_menu
    return {
        'primario': p, 'primario-texto': texto_para(p),
        'acento': a, 'acento-texto': texto_para(a), 'acento-hover': mezclar(a, '#000000', 0.12),
        'menu': m, 'menu-texto': texto_para(m), 'menu-activo': mezclar(m, texto_para(m), 0.14),
        'menu-titulo': legible_sobre(m, a, mezclar(a, '#ffffff', 0.4), minimo=3),
        'enlace': legible_sobre('#ffffff', a, p),                 # texto de color sobre fondo claro
        'enlace-oscuro': legible_sobre('#1e293b', a, mezclar(a, '#ffffff', 0.45), p),  # en modo oscuro
        'suave': mezclar(a, '#ffffff', 0.88), 'suave-oscuro': mezclar(a, '#0f172a', 0.78),
        # fondo de la página (no de las tarjetas): un tinte del color principal, claro u oscuro según el modo
        'fondo': mezclar(p, '#ffffff', 0.92), 'fondo-oscuro': fondo_oscuro(p, m),
    }


def fondo_oscuro(p, m):
    """Tinte oscuro del color principal para el fondo en modo oscuro: más claro que el menú lateral
    (para que el menú se distinga) y con el texto claro del sistema siempre legible."""
    for t in (0.80, 0.84, 0.88, 0.92, 1.0):
        fondo = mezclar(p, '#0f172a', t)
        if contraste(fondo, '#e2e8f0') >= 7:
            break
    for _ in range(8):  # el menú debe quedar más oscuro que el interior, si se puede sin perder legibilidad
        claro = mezclar(fondo, '#ffffff', 0.04)
        if luminancia(fondo) > luminancia(m) or contraste(claro, '#e2e8f0') < 7:
            break
        fondo = claro
    return fondo


# ----------------------------------------------------------------------------- validación
def validar_color(valor, campo):
    valor = (valor or '').strip()
    if not HEX.match(valor):
        raise S.ErrorNegocio(f'El color {campo} debe tener el formato #RRGGBB.', 'VALIDACION')
    return valor.lower()


def _tipo_imagen(datos):
    for firma, tipo in FIRMAS.items():
        if datos.startswith(firma):
            return tipo
    if datos[:4] == b'RIFF' and datos[8:12] == b'WEBP':
        return 'webp'
    return None


def logo_desde_bytes(datos):
    """Convierte la imagen en data URI. Solo PNG, JPEG o WebP (se revisa el contenido, no la extensión):
    no se aceptan SVG porque pueden contener código."""
    if len(datos) > MAX_LOGO:
        raise S.ErrorNegocio('El logo no puede pesar más de 300 KB.', 'VALIDACION')
    tipo = _tipo_imagen(datos)
    if not tipo:
        raise S.ErrorNegocio('El logo debe ser una imagen PNG, JPEG o WebP.', 'VALIDACION')
    return f'data:image/{tipo};base64,' + base64.b64encode(datos).decode()


def logo_desde_datauri(texto):
    m = re.match(r'^data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)$', texto or '')
    if not m:
        raise S.ErrorNegocio('El logo del archivo no es una imagen válida.', 'VALIDACION')
    try:
        datos = base64.b64decode(m.group(2), validate=True)
    except ValueError:
        raise S.ErrorNegocio('El logo del archivo no es una imagen válida.', 'VALIDACION')
    return logo_desde_bytes(datos)


def validar_modo(valor):
    valor = valor or 'libre'
    if valor not in dict(Marca.MODOS):
        raise S.ErrorNegocio('El modo de color debe ser «libre», «claro» u «oscuro».', 'VALIDACION')
    return valor


def _texto(valor, campo, maximo, obligatorio=True):
    valor = ' '.join((valor or '').split())
    if obligatorio and not valor:
        raise S.ErrorNegocio(f'El campo «{campo}» es obligatorio.', 'VALIDACION')
    if len(valor) > maximo:
        raise S.ErrorNegocio(f'El campo «{campo}» admite hasta {maximo} caracteres.', 'VALIDACION')
    return valor


def _limpiar(datos):
    return {
        'nombre': _texto(datos.get('nombre'), 'Nombre del diseño', 60),
        'nombre_app': _texto(datos.get('nombre_app'), 'Nombre de la aplicación', 40),
        'empresa': _texto(datos.get('empresa'), 'Empresa', 60, obligatorio=False),
        'color_primario': validar_color(datos.get('color_primario'), 'principal'),
        'color_acento': validar_color(datos.get('color_acento'), 'de acento'),
        'color_menu': validar_color(datos.get('color_menu'), 'del menú'),
        'modo': validar_modo(datos.get('modo')),
    }


def foto(m):
    return {'nombre': m.nombre, 'nombre_app': m.nombre_app, 'empresa': m.empresa, 'color_primario': m.color_primario,
            'color_acento': m.color_acento, 'color_menu': m.color_menu, 'modo': m.modo, 'logo': bool(m.logo)}


# ----------------------------------------------------------------------------- operaciones
def guardar(usuario, datos, logo=None, marca=None, quitar_logo=False):
    """Crea o edita un diseño. logo: bytes de la imagen subida (opcional)."""
    limpios = _limpiar(datos)
    if Marca.objects.filter(nombre__iexact=limpios['nombre']).exclude(pk=getattr(marca, 'pk', None)).exists():
        raise S.ErrorNegocio('Ya existe un diseño con ese nombre.', 'VALIDACION')
    anterior = foto(marca) if marca else None
    m = marca or Marca()
    for k, v in limpios.items():
        setattr(m, k, v)
    if logo:
        m.logo = logo_desde_bytes(logo)
    elif quitar_logo:
        m.logo = ''
    m.save()
    S.registrar(usuario, 'EDITAR_DISENO' if marca else 'CREAR_DISENO', anterior, foto(m))
    return m


def aplicar(usuario, marca=None):
    """Aplica un diseño a toda la plataforma; sin diseño, vuelve al original de Amaus."""
    with transaction.atomic():
        anterior = Marca.objects.filter(activa=True).first()
        Marca.objects.filter(activa=True).update(activa=False)
        if marca:
            marca.activa = True
            marca.save(update_fields=['activa'])
        S.registrar(usuario, 'APLICAR_DISENO' if marca else 'RESTAURAR_DISENO',
                    {'nombre': anterior.nombre if anterior else 'Original Amaus'},
                    {'nombre': marca.nombre if marca else 'Original Amaus'})


def eliminar(usuario, marca):
    if marca.activa:
        raise S.ErrorNegocio('No se puede eliminar el diseño aplicado; aplique otro o vuelva al original primero.', 'VALIDACION')
    S.registrar(usuario, 'ELIMINAR_DISENO', foto(marca), None)
    marca.delete()


def exportar(marca):
    return {'formato': FORMATO, 'version': VERSION, 'nombre': marca.nombre, 'nombre_app': marca.nombre_app,
            'empresa': marca.empresa, 'colores': {'primario': marca.color_primario, 'acento': marca.color_acento,
                                                  'menu': marca.color_menu},
            'modo': marca.modo, 'logo': marca.logo}


def importar(usuario, contenido, aplicar_ahora=False):
    """Carga un diseño desde un archivo JSON exportado por la plataforma (o escrito a mano con el mismo formato).
    Si ya existe un diseño con el mismo nombre, se actualiza."""
    if len(contenido) > MAX_ARCHIVO:
        raise S.ErrorNegocio('El archivo de diseño no puede pesar más de 600 KB.', 'VALIDACION')
    try:
        datos = json.loads(contenido.decode('utf-8-sig') if isinstance(contenido, bytes) else contenido)
    except (ValueError, UnicodeDecodeError):
        raise S.ErrorNegocio('El archivo no es un diseño válido (JSON con formato incorrecto).', 'VALIDACION')
    if not isinstance(datos, dict) or datos.get('formato') != FORMATO or datos.get('version') != VERSION:
        raise S.ErrorNegocio('El archivo no es un diseño de Amaus Turnos (formato «amaus-diseno», versión 1).', 'VALIDACION')
    colores = datos.get('colores') if isinstance(datos.get('colores'), dict) else {}
    plano = {'nombre': datos.get('nombre'), 'nombre_app': datos.get('nombre_app'), 'empresa': datos.get('empresa'),
             'color_primario': colores.get('primario'), 'color_acento': colores.get('acento'), 'color_menu': colores.get('menu'),
             'modo': datos.get('modo') or 'libre'}
    limpios = _limpiar({k: (v if isinstance(v, str) else '') for k, v in plano.items()})
    logo = logo_desde_datauri(datos['logo']) if datos.get('logo') else ''
    with transaction.atomic():
        m = Marca.objects.filter(nombre__iexact=limpios['nombre']).first() or Marca()
        anterior = foto(m) if m.pk else None
        for k, v in limpios.items():
            setattr(m, k, v)
        m.logo = logo
        m.save()
        S.registrar(usuario, 'IMPORTAR_DISENO', anterior, foto(m))
        if aplicar_ahora:
            aplicar(usuario, m)
    return m


def activa():
    return Marca.objects.filter(activa=True).first()
