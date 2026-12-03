import re
from datetime import date
from rest_framework import serializers

from .models import Paciente


def validar_y_normalizar_rut(rut_valor):
    """Valida formato y dígito verificador (Módulo 11) de un RUT chileno."""
    rut_limpio = rut_valor.strip().upper().replace('.', '').replace('-', '')

    if not re.match(r'^\d{7,8}[0-9K]$', rut_limpio):
        raise serializers.ValidationError(
            'El RUT debe tener 7 u 8 dígitos y un dígito verificador válido (Ej: 12345678-5).'
        )

    cuerpo = rut_limpio[:-1]
    dv_ingresado = rut_limpio[-1]

    suma = 0
    multiplicador = 2
    for digito in reversed(cuerpo):
        suma += int(digito) * multiplicador
        multiplicador = 2 if multiplicador == 7 else multiplicador + 1

    resto = 11 - (suma % 11)
    if resto == 11:
        dv_esperado = '0'
    elif resto == 10:
        dv_esperado = 'K'
    else:
        dv_esperado = str(resto)

    if dv_ingresado != dv_esperado:
        raise serializers.ValidationError('El dígito verificador del RUT no es válido.')

    return f'{cuerpo}-{dv_ingresado}'


class PacienteSerializer(serializers.ModelSerializer):
    rut = serializers.CharField(
        max_length=12,
        required=True,
        error_messages={'blank': 'El RUT es obligatorio.', 'required': 'El RUT es obligatorio.'}
    )
    nombre = serializers.CharField(
        max_length=100,
        required=True,
        error_messages={'blank': 'El nombre es obligatorio.', 'required': 'El nombre es obligatorio.'}
    )
    fecha_nacimiento = serializers.DateField(
        required=True,
        error_messages={
            'invalid': 'La fecha de nacimiento debe tener formato YYYY-MM-DD.',
            'required': 'La fecha de nacimiento es obligatoria.',
        }
    )
    direccion = serializers.CharField(
        max_length=200,
        required=True,
        error_messages={'blank': 'La dirección es obligatoria.', 'required': 'La dirección es obligatoria.'}
    )
    telefono = serializers.CharField(
        max_length=20,
        required=True,
        error_messages={'blank': 'El teléfono es obligatorio.', 'required': 'El teléfono es obligatorio.'}
    )
    prevision = serializers.CharField(
        max_length=30,
        required=True,
        error_messages={'blank': 'La previsión es obligatoria.', 'required': 'La previsión es obligatoria.'}
    )

    class Meta:
        model = Paciente
        fields = ['id', 'rut', 'nombre', 'fecha_nacimiento', 'direccion', 'telefono', 'prevision']
        read_only_fields = ['id']

    def validate_rut(self, value):
        rut_normalizado = validar_y_normalizar_rut(value)
        consulta = Paciente.objects.filter(rut=rut_normalizado)
        if self.instance:
            consulta = consulta.exclude(pk=self.instance.pk)
        if consulta.exists():
            raise serializers.ValidationError('El RUT ingresado ya está registrado en el sistema.')
        return rut_normalizado

    def validate_nombre(self, value):
        nombre = value.strip()
        if len(nombre) < 3:
            raise serializers.ValidationError('El nombre debe tener al menos 3 caracteres.')
        if nombre.isdigit():
            raise serializers.ValidationError('El nombre no puede contener solo números.')
        return nombre

    def validate_fecha_nacimiento(self, value):
        hoy = date.today()
        if value > hoy:
            raise serializers.ValidationError('La fecha de nacimiento no puede ser futura.')
        if (hoy.year - value.year) > 130:
            raise serializers.ValidationError('La fecha de nacimiento ingresada no es válida.')
        return value

    def validate_direccion(self, value):
        direccion = value.strip()
        if len(direccion) < 5:
            raise serializers.ValidationError('La dirección debe tener al menos 5 caracteres.')
        return direccion

    def validate_telefono(self, value):
        telefono = value.strip()
        if not re.match(r'^\+?[0-9\s\-]{8,20}$', telefono):
            raise serializers.ValidationError(
                'El teléfono debe tener entre 8 y 20 caracteres y contener solo números, espacios, + o -.'
            )
        return telefono

    def validate_prevision(self, value):
        prevision = value.strip().lower()
        opciones_validas = [clave for clave, _ in Paciente.PREVISION_CHOICES]
        if prevision not in opciones_validas:
            raise serializers.ValidationError(
                f"Previsión inválida. Opciones permitidas: {', '.join(opciones_validas)}."
            )
        return prevision


# --- Serializers para documentación Swagger y validación de Auth ---

class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(required=True)
    password = serializers.CharField(required=True, write_only=True)


class RefreshTokenSerializer(serializers.Serializer):
    refresh = serializers.CharField(
        required=False,
        allow_blank=True,
        help_text='Refresh Token JWT. Si se omite desde el navegador, se lee desde la cookie persistente.'
    )


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField(
        required=False,
        allow_blank=True,
        help_text='Refresh Token opcional para revocar la sesión desde Postman/Swagger.'
    )