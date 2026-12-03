import uuid
from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


class Persona(models.Model):
    rut = models.CharField(max_length=12, unique=True)
    nombre = models.CharField(max_length=100)
    fecha_nacimiento = models.DateField()
    direccion = models.CharField(max_length=200)
    telefono = models.CharField(max_length=20)

    class Meta:
        abstract = True


class Hospital(models.Model):
    nombre = models.CharField(max_length=100)

    def __str__(self):
        return self.nombre


class Empleado(Persona):
    hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE, related_name='empleados')
    id_empleado = models.CharField(max_length=20, unique=True)
    turno = models.CharField(max_length=50)
    salario = models.DecimalField(max_digits=10, decimal_places=2)

    def __str__(self):
        return f"{self.nombre} ({self.id_empleado})"


class Paciente(Persona):
    PREVISION_CHOICES = [
        ('fonasa a', 'Fonasa A'),
        ('fonasa b', 'Fonasa B'),
        ('fonasa c', 'Fonasa C'),
        ('fonasa d', 'Fonasa D'),
        ('isapre', 'Isapre'),
        ('ninguna', 'Ninguna'),
    ]
    prevision = models.CharField(max_length=30, choices=PREVISION_CHOICES, default='ninguna')

    def __str__(self):
        return f"{self.nombre} ({self.rut})"


class Medico(Persona):
    especialidad = models.CharField(max_length=100)
    numcolegiatura = models.CharField(max_length=50, unique=True)

    def __str__(self):
        return f"Dr. {self.nombre} - {self.especialidad}"


class Departamento(models.Model):
    hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE, related_name='departamentos')
    nombre_departamento = models.CharField(max_length=100)
    director_medico = models.OneToOneField(
        Medico,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='departamento_dirigido'
    )

    def __str__(self):
        return f"{self.nombre_departamento} ({self.hospital.nombre})"


class FichaMedica(models.Model):
    ESTADO_CHOICES = [
        ('AGENDADA', 'Agendada'),
        ('EN_CURSO', 'En curso'),
        ('FINALIZADA', 'Finalizada'),
        ('CANCELADA', 'Cancelada'),
    ]

    fecha_hora = models.DateTimeField()
    estado = models.CharField(max_length=20, choices=ESTADO_CHOICES, default='AGENDADA')
    medico = models.ForeignKey(Medico, on_delete=models.CASCADE, related_name='fichas_atendidas')
    paciente = models.ForeignKey(Paciente, on_delete=models.CASCADE, related_name='fichas_medicas')

    motivo_consulta = models.TextField()
    alergias_registradas = models.TextField(blank=True, null=True)
    diagnostico = models.TextField(blank=True, null=True)
    tratamiento = models.TextField(blank=True, null=True)
    medicamentos_recetados = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"Ficha {self.id} - {self.paciente.nombre} con Dr. {self.medico.nombre}"


class SesionUsuario(models.Model):
    session_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    usuario = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sesiones')
    access_jti = models.CharField(max_length=255, db_index=True)
    refresh_jti = models.CharField(max_length=255, unique=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_expiracion = models.DateTimeField()
    activa = models.BooleanField(default=True)
    revocada_en = models.DateTimeField(null=True, blank=True)

    def esta_vigente(self):
        return self.activa and self.fecha_expiracion > timezone.now()

    def revocar(self):
        self.activa = False
        self.revocada_en = timezone.now()
        self.save(update_fields=['activa', 'revocada_en'])

    def __str__(self):
        estado = 'Activa' if self.esta_vigente() else 'Inactiva'
        return f"{self.usuario.username} | {self.session_id} ({estado})"