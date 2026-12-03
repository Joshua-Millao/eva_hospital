import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import authenticate
from django.shortcuts import redirect, render
from django.utils import timezone
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from .authentication import JWTConSesionAuthentication
from .decorators import sesion_requerida
from .models import FichaMedica, Paciente, SesionUsuario
from .serializers import (
    LoginSerializer,
    LogoutSerializer,
    PacienteSerializer,
    RefreshTokenSerializer,
)


def obtener_primer_error(errores):
    """Extrae el primer mensaje legible desde serializer.errors para mostrarlo en alertas."""
    if isinstance(errores, dict):
        for campo, mensajes in errores.items():
            texto = obtener_primer_error(mensajes)
            if campo == 'non_field_errors':
                return texto
            return f"{campo}: {texto}"
    if isinstance(errores, list) and errores:
        return obtener_primer_error(errores[0])
    return str(errores)


# ==========================================
# 1. VISTAS WEB (HTML PROTEGIDAS POR SESIÓN)
# ==========================================

def login_pagina(request):
    session_id = request.COOKIES.get(settings.AUTH_SESSION_COOKIE_NAME)
    if session_id:
        try:
            sesion = SesionUsuario.objects.filter(session_id=session_id).first()
            if sesion and sesion.esta_vigente():
                return redirect('dashboard')
        except (ValueError, TypeError):
            pass
    return render(request, 'hospitalapp/login.html')


@sesion_requerida
def dashboard(request):
    total_pacientes = Paciente.objects.count()
    total_fichas = FichaMedica.objects.count()

    contexto = {
        'total_pacientes': total_pacientes,
        'total_fichas': total_fichas,
        'usuario': request.usuario_autenticado,
    }
    return render(request, 'hospitalapp/dashboard.html', contexto)


@sesion_requerida
def listar_paciente(request):
    return render(request, 'hospitalapp/listar_paciente.html')


@sesion_requerida
def detalle_paciente(request, id):
    return render(request, 'hospitalapp/detalle_paciente.html')


@sesion_requerida
def crear_paciente(request):
    return render(request, 'hospitalapp/crear_paciente.html')


@sesion_requerida
def editar_paciente(request, id):
    return render(request, 'hospitalapp/editar_paciente.html')


@sesion_requerida
def eliminar_paciente(request, id):
    return render(request, 'hospitalapp/eliminar_paciente.html')


# ==========================================
# 2. ENDPOINTS DE AUTENTICACIÓN JWT Y SESIÓN
# ==========================================

class LoginAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Autenticación'],
        summary='Iniciar sesión y obtener tokens JWT',
        description='Valida credenciales, genera Access Token y Refresh Token JWT, registra la sesión en MySQL y establece cookies persistentes.',
        request=LoginSerializer,
        responses={
            200: OpenApiResponse(description='Autenticación exitosa con tokens JWT.'),
            400: OpenApiResponse(description='Faltan credenciales obligatorias.'),
            401: OpenApiResponse(description='Usuario o contraseña incorrectos.'),
        },
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {
                    'error': 'Debe ingresar usuario y contraseña.',
                    'detalles': serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        username = serializer.validated_data['username']
        password = serializer.validated_data['password']

        usuario = authenticate(username=username, password=password)
        if usuario is None:
            return Response(
                {'error': 'Usuario o contraseña incorrectos.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        session_uuid = uuid.uuid4()
        refresh = RefreshToken.for_user(usuario)
        refresh['sid'] = str(session_uuid)

        access = refresh.access_token
        access['sid'] = str(session_uuid)

        expiracion = timezone.now() + timedelta(seconds=settings.AUTH_SESSION_MAX_AGE)

        SesionUsuario.objects.create(
            session_id=session_uuid,
            usuario=usuario,
            access_jti=str(access['jti']),
            refresh_jti=str(refresh['jti']),
            fecha_expiracion=expiracion,
            activa=True,
        )

        respuesta = Response(
            {
                'mensaje': 'Autenticación correcta.',
                'usuario': usuario.username,
                'session_id': str(session_uuid),
                'access': str(access),
                'refresh': str(refresh),
                'expira_en_segundos': settings.AUTH_SESSION_MAX_AGE,
            },
            status=status.HTTP_200_OK,
        )

        respuesta.set_cookie(
            key=settings.AUTH_SESSION_COOKIE_NAME,
            value=str(session_uuid),
            max_age=settings.AUTH_SESSION_MAX_AGE,
            httponly=True,
            samesite='Lax',
        )
        respuesta.set_cookie(
            key='hospital_refresh_token',
            value=str(refresh),
            max_age=settings.AUTH_SESSION_MAX_AGE,
            httponly=True,
            samesite='Lax',
        )

        return respuesta


class RefreshTokenAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Autenticación'],
        summary='Renovar Access Token mediante Refresh Token',
        description='Recibe el Refresh Token en el cuerpo JSON o desde la cookie persistente del navegador y emite un nuevo Access Token si la sesión sigue vigente en MySQL.',
        request=RefreshTokenSerializer,
        responses={
            200: OpenApiResponse(description='Access Token renovado correctamente.'),
            401: OpenApiResponse(description='Refresh Token ausente, inválido, vencido o sesión revocada.'),
        },
    )
    def post(self, request):
        raw_refresh = request.data.get('refresh') or request.COOKIES.get('hospital_refresh_token')

        if not raw_refresh:
            return Response(
                {'error': 'Refresh token ausente. Inicie sesión nuevamente.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        try:
            refresh_obj = RefreshToken(raw_refresh)
        except TokenError:
            return Response(
                {'error': 'Refresh token inválido o expirado.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        session_id = refresh_obj.get('sid')
        refresh_jti = refresh_obj.get('jti')

        sesion = None
        try:
            if session_id:
                sesion = SesionUsuario.objects.filter(session_id=session_id).first()
            elif refresh_jti:
                sesion = SesionUsuario.objects.filter(refresh_jti=refresh_jti).first()
        except (ValueError, TypeError):
            sesion = None

        if not sesion or not sesion.esta_vigente():
            if sesion and sesion.activa and sesion.fecha_expiracion <= timezone.now():
                sesion.revocar()
            return Response(
                {'error': 'La sesión asociada fue revocada o ha expirado.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        nuevo_access = refresh_obj.access_token
        nuevo_access['sid'] = str(sesion.session_id)

        sesion.access_jti = str(nuevo_access['jti'])
        sesion.save(update_fields=['access_jti'])

        return Response(
            {
                'mensaje': 'Access token renovado correctamente.',
                'access': str(nuevo_access),
                'usuario': sesion.usuario.username,
            },
            status=status.HTTP_200_OK,
        )


class LogoutAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Autenticación'],
        summary='Cerrar sesión y revocar tokens',
        description='Revoca la sesión en MySQL invalidando los tokens asociados y elimina las cookies persistentes.',
        request=LogoutSerializer,
        responses={
            200: OpenApiResponse(description='Sesión cerrada y revocada correctamente.'),
        },
    )
    def post(self, request):
        sesion = None

        session_id = request.COOKIES.get(settings.AUTH_SESSION_COOKIE_NAME)
        if session_id:
            try:
                sesion = SesionUsuario.objects.filter(session_id=session_id).first()
            except (ValueError, TypeError):
                sesion = None

        if not sesion:
            raw_refresh = request.data.get('refresh') or request.COOKIES.get('hospital_refresh_token')
            if raw_refresh:
                try:
                    refresh_obj = RefreshToken(raw_refresh)
                    sid = refresh_obj.get('sid')
                    if sid:
                        sesion = SesionUsuario.objects.filter(session_id=sid).first()
                except TokenError:
                    pass

        if not sesion:
            auth_header = request.headers.get('Authorization', '')
            if auth_header.startswith('Bearer '):
                raw_access = auth_header.split(' ', 1)[1].strip()
                try:
                    access_obj = AccessToken(raw_access)
                    sid = access_obj.get('sid')
                    if sid:
                        sesion = SesionUsuario.objects.filter(session_id=sid).first()
                except TokenError:
                    pass

        if sesion and sesion.activa:
            sesion.revocar()

        respuesta = Response(
            {'mensaje': 'Sesión cerrada y revocada correctamente.'},
            status=status.HTTP_200_OK,
        )
        respuesta.delete_cookie(settings.AUTH_SESSION_COOKIE_NAME)
        respuesta.delete_cookie('hospital_refresh_token')
        return respuesta


# ==========================================
# 3. API REST DE PACIENTES (JWT PROTEGIDA)
# ==========================================

class hospitalApiView(APIView):
    authentication_classes = [JWTConSesionAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=['Pacientes'],
        summary='Listar todos los pacientes',
        description='Retorna el listado completo de pacientes registrados en MySQL. Requiere Access Token JWT válido.',
        responses={
            200: PacienteSerializer(many=True),
            401: OpenApiResponse(description='Token ausente, inválido, expirado o sesión revocada.'),
        },
    )
    def get(self, request):
        pacientes = Paciente.objects.all().order_by('id')
        serializer = PacienteSerializer(pacientes, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=['Pacientes'],
        summary='Crear un nuevo paciente',
        description='Valida los datos clínicos y persiste un nuevo paciente en MySQL.',
        request=PacienteSerializer,
        responses={
            201: PacienteSerializer,
            400: OpenApiResponse(description='Error de validación en los datos enviados.'),
            401: OpenApiResponse(description='Token ausente, inválido, expirado o sesión revocada.'),
        },
    )
    def post(self, request):
        serializer = PacienteSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {
                    'error': obtener_primer_error(serializer.errors),
                    'detalles': serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        paciente = serializer.save()
        return Response(
            {
                'mensaje': 'Paciente creado correctamente.',
                'paciente': PacienteSerializer(paciente).data,
            },
            status=status.HTTP_201_CREATED,
        )


class hospitalDetalleApiView(APIView):
    authentication_classes = [JWTConSesionAuthentication]
    permission_classes = [IsAuthenticated]

    def obtener_paciente(self, id):
        return Paciente.objects.filter(id=id).first()

    @extend_schema(
        tags=['Pacientes'],
        summary='Consultar paciente por ID',
        responses={
            200: PacienteSerializer,
            401: OpenApiResponse(description='No autorizado.'),
            404: OpenApiResponse(description='Paciente no encontrado.'),
        },
    )
    def get(self, request, id):
        paciente = self.obtener_paciente(id)
        if not paciente:
            return Response(
                {'error': 'Paciente no encontrado.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(PacienteSerializer(paciente).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=['Pacientes'],
        summary='Actualizar paciente por ID',
        request=PacienteSerializer,
        responses={
            200: PacienteSerializer,
            400: OpenApiResponse(description='Datos inválidos.'),
            401: OpenApiResponse(description='No autorizado.'),
            404: OpenApiResponse(description='Paciente no encontrado.'),
        },
    )
    def put(self, request, id):
        paciente = self.obtener_paciente(id)
        if not paciente:
            return Response(
                {'error': 'Paciente no encontrado.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = PacienteSerializer(paciente, data=request.data)
        if not serializer.is_valid():
            return Response(
                {
                    'error': obtener_primer_error(serializer.errors),
                    'detalles': serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        paciente_actualizado = serializer.save()
        return Response(
            {
                'mensaje': 'Paciente actualizado correctamente.',
                'paciente': PacienteSerializer(paciente_actualizado).data,
            },
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        tags=['Pacientes'],
        summary='Eliminar paciente por ID',
        responses={
            204: OpenApiResponse(description='Paciente eliminado correctamente.'),
            401: OpenApiResponse(description='No autorizado.'),
            404: OpenApiResponse(description='Paciente no encontrado.'),
        },
    )
    def delete(self, request, id):
        paciente = self.obtener_paciente(id)
        if not paciente:
            return Response(
                {'error': 'Paciente no encontrado.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        paciente.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)