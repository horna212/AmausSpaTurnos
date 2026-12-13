"""Enlaces absolutos para correos y mensajes que se abren en otros dispositivos."""
from django.conf import settings

LOCALES = ('localhost', '127.0.0.1', '[::1]')


def url_absoluta(request, ruta):
    """Usa URL_PUBLICA si está configurada; si no, la dirección con que se abrió la página.
    Así, un enlace enviado desde http://localhost:8000 no llega como «localhost» al teléfono del colaborador."""
    if settings.URL_PUBLICA:
        return settings.URL_PUBLICA + ruta
    return request.build_absolute_uri(ruta)


def es_local(request):
    return not settings.URL_PUBLICA and request.get_host().split(':')[0] in LOCALES
