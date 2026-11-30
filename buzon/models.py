from django.conf import settings
from django.core.validators import MaxLengthValidator
from django.db import models
from django.utils import timezone

from consultorio_salto.permisos import GRUPO_PROFESIONAL, GRUPO_RECEPCION

from .imaging import procesar_captura, ruta_captura


class Categoria(models.TextChoices):
    SUGERENCIA = 'sugerencia', 'Sugerencia de mejora'
    PREGUNTA = 'pregunta', 'Pregunta'
    PROBLEMA = 'problema', 'Problema o error'
    OTRO = 'otro', 'Otro'


class Estado(models.TextChoices):
    NUEVA = 'nueva', 'Nueva'
    EN_REVISION = 'en_revision', 'En revisión'
    RESUELTA = 'resuelta', 'Resuelta'
    DESCARTADA = 'descartada', 'Descartada'


class Importancia(models.TextChoices):
    NORMAL = 'normal', 'Normal'
    IMPORTANTE = 'importante', 'Importante'


class Alcance(models.TextChoices):
    TODOS = 'todos', 'Todos (Recepción y Profesionales)'
    RECEPCION = 'recepcion', 'Solo Recepción'
    PROFESIONALES = 'profesionales', 'Solo Profesionales'
    USUARIOS = 'usuarios', 'Personas específicas'


class Aviso(models.Model):
    """Aviso interno enviado por Administración a un grupo de usuarios.

    El alcance es solo informativo: los destinatarios reales se fijan al
    enviar en :class:`DestinatarioAviso` y no se recalculan después.
    """

    titulo = models.CharField(max_length=120, verbose_name='Título')
    texto = models.TextField(
        max_length=4000,
        validators=[MaxLengthValidator(4000)],
        verbose_name='Texto',
    )
    importancia = models.CharField(
        max_length=20,
        choices=Importancia.choices,
        default=Importancia.NORMAL,
        verbose_name='Importancia',
    )
    permite_respuesta = models.BooleanField(
        default=True,
        verbose_name='Permite respuesta',
    )
    alcance = models.CharField(
        max_length=20,
        choices=Alcance.choices,
        default=Alcance.TODOS,
        verbose_name='Alcance',
    )
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='avisos_creados',
        verbose_name='Creado por',
    )
    creado = models.DateTimeField(auto_now_add=True, verbose_name='Creado')
    vence_el = models.DateField(
        null=True,
        blank=True,
        verbose_name='Vence el',
    )
    archivado = models.BooleanField(default=False, verbose_name='Archivado')

    class Meta:
        ordering = ['-creado']
        verbose_name = 'Aviso del buzón'
        verbose_name_plural = 'Avisos del buzón'
        indexes = [
            models.Index(
                fields=['archivado', 'creado'],
                name='buzon_aviso_arch_idx',
            ),
        ]

    def __str__(self):
        return self.titulo

    @property
    def esta_vencido(self):
        return bool(
            self.vence_el and self.vence_el < timezone.localdate()
        )

    @property
    def visible(self):
        return not self.archivado and not self.esta_vencido


class DestinatarioAviso(models.Model):
    """Relación entre un aviso y cada usuario que lo recibió."""

    aviso = models.ForeignKey(
        Aviso,
        on_delete=models.CASCADE,
        related_name='destinatarios',
        verbose_name='Aviso',
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='avisos_recibidos',
        verbose_name='Usuario',
    )
    leido_en = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name='Leído en',
    )

    class Meta:
        ordering = ['usuario__username']
        verbose_name = 'Destinatario de aviso'
        verbose_name_plural = 'Destinatarios de avisos'
        constraints = [
            models.UniqueConstraint(
                fields=['aviso', 'usuario'],
                name='buzon_aviso_usuario_uniq',
            ),
        ]
        indexes = [
            models.Index(
                fields=['usuario', 'leido_en'],
                name='buzon_aviso_user_leido_idx',
            ),
        ]

    def __str__(self):
        return f'{self.aviso} → {self.usuario}'

    @property
    def leido(self):
        return self.leido_en is not None


class Mensaje(models.Model):
    """Mensaje interno enviado por Recepción o un Profesional al Admin."""

    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='mensajes_buzon',
        verbose_name='Autor',
    )
    aviso_origen = models.ForeignKey(
        Aviso,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='respuestas_mensajes',
        verbose_name='Aviso de origen',
    )
    categoria = models.CharField(
        max_length=20,
        choices=Categoria.choices,
        default=Categoria.SUGERENCIA,
        verbose_name='Categoría',
    )
    asunto = models.CharField(max_length=120, verbose_name='Asunto')
    texto = models.TextField(
        max_length=4000,
        validators=[MaxLengthValidator(4000)],
        verbose_name='Mensaje',
    )
    captura = models.ImageField(
        upload_to=ruta_captura,
        blank=True,
        null=True,
        verbose_name='Captura',
    )
    estado = models.CharField(
        max_length=15,
        choices=Estado.choices,
        default=Estado.NUEVA,
        verbose_name='Estado',
    )
    creado = models.DateTimeField(auto_now_add=True, verbose_name='Creado')
    actualizado = models.DateTimeField(
        auto_now=True,
        verbose_name='Última actividad',
    )
    no_leido_admin = models.BooleanField(
        default=True,
        verbose_name='Sin leer (Admin)',
    )

    class Meta:
        ordering = ['-actualizado']
        verbose_name = 'Mensaje del buzón'
        verbose_name_plural = 'Mensajes del buzón'
        indexes = [
            models.Index(
                fields=['estado', 'actualizado'],
                name='buzon_estado_act_idx',
            ),
            models.Index(
                fields=['autor', 'actualizado'],
                name='buzon_autor_act_idx',
            ),
        ]

    def __str__(self):
        return f'{self.numero} — {self.asunto}'

    @property
    def numero(self):
        """Número visible del mensaje, por ejemplo ``#0012``."""
        return f'#{self.pk:04d}' if self.pk else '#—'

    @property
    def esta_descartado(self):
        return self.estado == Estado.DESCARTADA

    @property
    def rol_autor(self):
        """Rol del autor para mostrar en la bandeja.

        El llamador debe precargar ``autor__groups`` para evitar consultas
        adicionales por fila.
        """
        if not self.autor:
            return 'Usuario eliminado'
        if self.autor.is_superuser:
            return 'Administrador'
        nombres = {grupo.name for grupo in self.autor.groups.all()}
        if GRUPO_RECEPCION in nombres:
            return 'Recepción'
        if GRUPO_PROFESIONAL in nombres:
            return 'Profesional'
        return 'Sin rol'

    def save(self, *args, **kwargs):
        if self.captura and not getattr(self.captura, '_committed', True):
            self.captura = procesar_captura(self.captura)
        super().save(*args, **kwargs)


class Respuesta(models.Model):
    """Respuesta dentro del hilo de un mensaje del buzón."""

    mensaje = models.ForeignKey(
        Mensaje,
        on_delete=models.CASCADE,
        related_name='respuestas',
        verbose_name='Mensaje',
    )
    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='respuestas_buzon',
        verbose_name='Autor',
    )
    texto = models.TextField(
        max_length=4000,
        validators=[MaxLengthValidator(4000)],
        verbose_name='Respuesta',
    )
    creado = models.DateTimeField(auto_now_add=True, verbose_name='Creada')
    no_leida_autor = models.BooleanField(
        default=False,
        verbose_name='Sin leer (autor)',
    )

    class Meta:
        ordering = ['creado']
        verbose_name = 'Respuesta del buzón'
        verbose_name_plural = 'Respuestas del buzón'

    def __str__(self):
        return f'Respuesta a {self.mensaje.numero}'

    @property
    def rol_autor(self):
        if not self.autor:
            return 'Usuario eliminado'
        if self.autor.is_superuser:
            return 'Administrador'
        nombres = {grupo.name for grupo in self.autor.groups.all()}
        if GRUPO_RECEPCION in nombres:
            return 'Recepción'
        if GRUPO_PROFESIONAL in nombres:
            return 'Profesional'
        return 'Sin rol'
