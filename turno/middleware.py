"""Obliga a cambiar la contraseña temporal antes de usar la plataforma (RF-01, OWASP A07)."""
from django.shortcuts import redirect

PERMITIDAS = ('/perfil/clave/', '/logout/', '/static/', '/sw.js', '/activar/')


class ForzarCambioDeClave:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated and not request.path.startswith(PERMITIDAS):
            perfil = getattr(user, 'perfil', None)
            if perfil is not None and perfil.debe_cambiar_clave:
                return redirect('cambiar-clave')
        return self.get_response(request)
