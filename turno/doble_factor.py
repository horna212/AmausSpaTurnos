"""Verificación en dos pasos con una app autenticadora (TOTP, RFC 6238) y códigos de respaldo.

Se implementa con la biblioteca estándar (hmac, hashlib, secrets) para no agregar dependencias a la imagen.
Compatible con Google Authenticator, Microsoft Authenticator y similares: SHA-1, 6 dígitos, 30 segundos."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from django.conf import settings
from django.db import transaction
from django.utils import timezone

PERIODO = 30
DIGITOS = 6
VENTANA = 1  # acepta el código anterior y el siguiente por diferencias de reloj
CANTIDAD_RESPALDO = 10
EMISOR = 'Amaus Turnos'


def nuevo_secreto():
    return base64.b32encode(secrets.token_bytes(20)).decode()


def paso_actual(t=None):
    return int((time.time() if t is None else t) // PERIODO)


def codigo_totp(secreto, paso):
    clave = base64.b32decode(secreto)
    h = hmac.new(clave, struct.pack('>Q', paso), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    n = (struct.unpack('>I', h[o:o + 4])[0] & 0x7FFFFFFF) % 10 ** DIGITOS
    return f'{n:0{DIGITOS}d}'


def _limpiar(codigo):
    return (codigo or '').strip().replace(' ', '').replace('-', '').lower()


def paso_valido(secreto, codigo, despues_de=0, t=None):
    """Devuelve el paso del código si es válido y posterior al último aceptado; si no, None."""
    codigo = _limpiar(codigo)
    if len(codigo) != DIGITOS or not codigo.isdigit():
        return None
    actual = paso_actual(t)
    for d in range(-VENTANA, VENTANA + 1):
        paso = actual + d
        if paso > despues_de and hmac.compare_digest(codigo_totp(secreto, paso), codigo):
            return paso
    return None


def uri(usuario, secreto):
    etiqueta = quote(f'{EMISOR}:{usuario.username}')
    return f'otpauth://totp/{etiqueta}?secret={secreto}&issuer={quote(EMISOR)}&digits={DIGITOS}&period={PERIODO}'


def _hash(codigo):
    return hashlib.sha256(_limpiar(codigo).encode()).hexdigest()


def nuevos_codigos_respaldo():
    """Devuelve (códigos para mostrar una sola vez, hashes para guardar)."""
    codigos = [f'{secrets.token_hex(2)}-{secrets.token_hex(2)}' for _ in range(CANTIDAD_RESPALDO)]
    return codigos, [_hash(c) for c in codigos]


def requiere(user):
    from .permisos import tiene_rol
    return tiene_rol(user, 'Administrador', 'Supervisor')


def obligatorio_pendiente(user):
    """El rol exige verificación en dos pasos y la cuenta aún no la configura."""
    return settings.DOBLE_FACTOR_OBLIGATORIO and requiere(user) and not activo(user)


def activo(user):
    from .models import DobleFactor
    return DobleFactor.objects.filter(usuario=user, activo=True).first()


def verificar(user, codigo):
    """Valida un código de la app o un código de respaldo (que se consume). Devuelve 'app', 'respaldo' o None."""
    from .models import DobleFactor
    from . import services as S
    with transaction.atomic():
        df = DobleFactor.objects.select_for_update().filter(usuario=user, activo=True).first()
        if df is None:
            return None
        paso = paso_valido(df.secreto, codigo, df.ultimo_paso)
        if paso is not None:
            df.ultimo_paso = paso
            df.save(update_fields=['ultimo_paso'])
            return 'app'
        h = _hash(codigo)
        if _limpiar(codigo) and h in df.codigos_respaldo:
            df.codigos_respaldo = [c for c in df.codigos_respaldo if c != h]
            df.save(update_fields=['codigos_respaldo'])
            S.registrar(user, 'USAR_CODIGO_RESPALDO', None, {'quedan': len(df.codigos_respaldo)})
            return 'respaldo'
    return None


def activar(user, secreto, codigo):
    """Confirma la configuración con un código de la app. Devuelve los códigos de respaldo o None si el código falla."""
    from .models import DobleFactor
    from . import services as S
    paso = paso_valido(secreto, codigo)
    if paso is None:
        return None
    codigos, hashes = nuevos_codigos_respaldo()
    DobleFactor.objects.update_or_create(usuario=user, defaults={
        'secreto': secreto, 'activo': True, 'ultimo_paso': paso, 'codigos_respaldo': hashes, 'activado': timezone.now()})
    S.registrar(user, 'ACTIVAR_DOBLE_FACTOR')
    return codigos


def regenerar_codigos(user):
    from . import services as S
    df = activo(user)
    codigos, hashes = nuevos_codigos_respaldo()
    df.codigos_respaldo = hashes
    df.save(update_fields=['codigos_respaldo'])
    S.registrar(user, 'REGENERAR_CODIGOS_RESPALDO')
    return codigos


def reiniciar(user, autor):
    """Quita la verificación en dos pasos (procedimiento de emergencia); al ingresar deberá configurarla de nuevo."""
    from .models import DobleFactor
    from . import services as S
    borrados, _ = DobleFactor.objects.filter(usuario=user).delete()
    S.registrar(autor, 'REINICIAR_DOBLE_FACTOR', None, {'usuario': user.username})
    return bool(borrados)
