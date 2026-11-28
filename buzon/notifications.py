"""Aviso opcional por email al Administrador cuando llega un mensaje nuevo."""

import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail

logger = logging.getLogger(__name__)

VALORES_VERDADEROS = {'1', 'true', 'si', 'sí', 'yes', 'on'}
VALORES_FALSOS = {'', '0', 'false', 'no', 'off'}


def _valor_aviso():
    return str(getattr(settings, 'BUZON_EMAIL_AVISO', '') or '').strip()


def _configuracion_completa():
    if _valor_aviso().lower() in VALORES_FALSOS:
        return False
    return all([
        getattr(settings, 'EMAIL_HOST', ''),
        getattr(settings, 'EMAIL_HOST_USER', ''),
        getattr(settings, 'EMAIL_HOST_PASSWORD', ''),
        getattr(settings, 'EMAIL_PORT', None),
        getattr(settings, 'DEFAULT_FROM_EMAIL', ''),
        getattr(settings, 'EMAIL_USE_TLS', None) is not None,
    ])


def _destinatarios():
    valor = _valor_aviso()
    if valor.lower() in VALORES_FALSOS:
        return []
    if valor.lower() in VALORES_VERDADEROS:
        return list(
            get_user_model().objects.filter(is_superuser=True)
            .exclude(email='')
            .values_list('email', flat=True)
        )
    return [valor]


def notificar_nuevo_mensaje(mensaje, url_detalle):
    """Envía el aviso si está configurado. Nunca propaga errores.

    No incluye el texto completo del mensaje, solo categoría, asunto,
    autor y el enlace a la bandeja.
    """
    if not _configuracion_completa():
        return False

    destinatarios = _destinatarios()
    if not destinatarios:
        return False

    asunto = f'[Buzón] Nuevo mensaje {mensaje.numero}: {mensaje.asunto}'
    autor = mensaje.autor.username if mensaje.autor else 'Usuario eliminado'
    cuerpo = (
        'Llegó un nuevo mensaje al buzón interno.\n\n'
        f'Número: {mensaje.numero}\n'
        f'Categoría: {mensaje.get_categoria_display()}\n'
        f'Asunto: {mensaje.asunto}\n'
        f'Autor: {autor}\n\n'
        f'Ver en la bandeja: {url_detalle}\n'
    )

    try:
        send_mail(
            asunto,
            cuerpo,
            settings.DEFAULT_FROM_EMAIL,
            destinatarios,
            fail_silently=False,
        )
    except Exception:
        logger.exception(
            'No se pudo enviar el aviso por email del mensaje %s',
            mensaje.pk,
        )
        return False
    return True
