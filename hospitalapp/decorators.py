from functools import wraps
from django.conf import settings
from django.shortcuts import redirect
from django.utils import timezone

from .models import SesionUsuario


def sesion_requerida(vista_func):
    """
    Decorador personalizado (wrapper) para proteger vistas HTML.
    Verifica la cookie persistente contra la tabla SesionUsuario en MySQL.
    Si la sesión no existe, expiró o fue revocada, bloquea el acceso y redirige al login.
    """
    @wraps(vista_func)
    def wrapper(request, *args, **kwargs):
        session_id = request.COOKIES.get(settings.AUTH_SESSION_COOKIE_NAME)

        if not session_id:
            return redirect('login_pagina')

        try:
            sesion = SesionUsuario.objects.select_related('usuario').filter(
                session_id=session_id
            ).first()
        except (ValueError, TypeError):
            sesion = None

        if not sesion or not sesion.esta_vigente():
            if sesion and sesion.activa and sesion.fecha_expiracion <= timezone.now():
                sesion.revocar()

            respuesta = redirect('login_pagina')
            respuesta.delete_cookie(settings.AUTH_SESSION_COOKIE_NAME)
            respuesta.delete_cookie('hospital_refresh_token')
            return respuesta

        request.sesion_usuario = sesion
        request.usuario_autenticado = sesion.usuario
        return vista_func(request, *args, **kwargs)

    return wrapper