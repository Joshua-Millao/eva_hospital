from django.utils import timezone
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import SesionUsuario


class JWTConSesionAuthentication(JWTAuthentication):
    """
    Valida el Access Token JWT y comprueba que la sesión registrada
    en MySQL siga activa y vigente (permite revocación real).
    """

    def authenticate(self, request):
        resultado = super().authenticate(request)
        if resultado is None:
            return None

        usuario, token_validado = resultado
        session_id = token_validado.get('sid')
        access_jti = token_validado.get('jti')

        sesion = None
        try:
            if session_id:
                sesion = SesionUsuario.objects.filter(
                    session_id=session_id,
                    usuario=usuario
                ).first()
            elif access_jti:
                sesion = SesionUsuario.objects.filter(
                    access_jti=access_jti,
                    usuario=usuario
                ).first()
        except (ValueError, TypeError):
            raise AuthenticationFailed('Identificador de sesión inválido en el token.')

        if not sesion:
            raise AuthenticationFailed('No existe una sesión registrada para este token.')

        if not sesion.activa:
            raise AuthenticationFailed('La sesión fue cerrada o revocada. Inicie sesión nuevamente.')

        if sesion.fecha_expiracion <= timezone.now():
            sesion.revocar()
            raise AuthenticationFailed('La sesión ha expirado. Inicie sesión nuevamente.')

        request.sesion_usuario = sesion
        return (usuario, token_validado)


class JWTConSesionScheme(OpenApiAuthenticationExtension):
    target_class = 'hospitalapp.authentication.JWTConSesionAuthentication'
    name = 'jwtAuth'

    def get_security_definition(self, auto_schema):
        return {
            'type': 'http',
            'scheme': 'bearer',
            'bearerFormat': 'JWT',
            'description': 'Ingrese el Access Token obtenido en /api/login/ (Swagger agrega "Bearer " automáticamente).',
        }