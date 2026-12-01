"""Utilidades comunes para el manejo amigable de errores.

Este módulo no importa modelos ni vistas para poder usarse durante el
arranque de Django y desde el middleware. Las páginas de error se renderizan
sin ``RequestContext`` para que no ejecuten context processors ni consultas.
"""

import logging
import secrets
from urllib.parse import urlsplit

from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail
from django.http import HttpResponse, JsonResponse
from django.template import loader
from django.urls import reverse
from django.utils.http import urlencode

LOGGER = logging.getLogger('consultorio.errores')

CACHE_EMAIL_ERRORES = 'errores_email:{tipo}'
SEGUNDOS_ENTRE_EMAILS = 300


def es_ajax(request):
    """True si la petición espera una respuesta de datos, no una página."""
    if request.META.get('HTTP_X_REQUESTED_WITH') == 'XMLHttpRequest':
        return True
    return 'application/json' in request.META.get('HTTP_ACCEPT', '')


def es_respuesta_json(response):
    return response.get('Content-Type', '').split(';', 1)[0].strip() == (
        'application/json'
    )


def generar_codigo_error():
    """Código corto y no predecible para identificar un error 500."""
    return f'E-{secrets.token_hex(3).upper()}'


def id_usuario_sesion(request):
    """Id de usuario sin cargar el objeto User (evita consultas extra)."""
    if not request.COOKIES.get(settings.SESSION_COOKIE_NAME):
        return None
    try:
        return request.session.get('_auth_user_id')
    except Exception:
        return None


def es_ruta_interna(request):
    """No registra 404 de estáticos, media ni favicon."""
    path = request.path_info
    for prefijo in (
        getattr(settings, 'STATIC_URL', '') or '',
        getattr(settings, 'MEDIA_URL', '') or '',
    ):
        if prefijo and path.startswith(prefijo):
            return False
    return not path.startswith('/favicon.ico')


def registrar_error(request, exception=None, status=500, codigo=None):
    """Registra un error sin datos personales ni querystring."""
    tipo = exception.__class__.__name__ if exception is not None else '-'
    LOGGER.error(
        'codigo=%s metodo=%s ruta=%s usuario=%s status=%s tipo=%s',
        codigo or '-',
        request.method,
        request.path,
        id_usuario_sesion(request) or '-',
        status,
        tipo,
    )


def enviar_email_error(request, exception, codigo):
    """Aviso opcional por email, limitado a uno cada 5 minutos por tipo.

    Cualquier fallo de configuración o de envío se ignora: nunca debe
    cambiar la respuesta al usuario.
    """
    destino = getattr(settings, 'ERRORES_EMAIL_ADMIN', '').strip()
    if not destino:
        return

    if not (
        getattr(settings, 'EMAIL_HOST', '')
        and getattr(settings, 'EMAIL_HOST_USER', '')
        and getattr(settings, 'EMAIL_HOST_PASSWORD', '')
        and getattr(settings, 'DEFAULT_FROM_EMAIL', '')
    ):
        return

    tipo = exception.__class__.__name__
    clave = CACHE_EMAIL_ERRORES.format(tipo=tipo)
    try:
        if not cache.add(clave, True, SEGUNDOS_ENTRE_EMAILS):
            return
    except Exception:
        return

    asunto = f'[Centro Médico] Error {codigo} ({tipo})'
    cuerpo = '\n'.join(
        [
            f'Código: {codigo}',
            f'Tipo de excepción: {tipo}',
            f'Método: {request.method}',
            f'Ruta: {request.path}',
            f'Usuario: {id_usuario_sesion(request) or "sin sesión"}',
        ]
    )
    try:
        send_mail(
            asunto,
            cuerpo,
            getattr(settings, 'DEFAULT_FROM_EMAIL', ''),
            [destino],
            fail_silently=True,
        )
    except Exception:
        # Un fallo de correo nunca debe romper la respuesta de error.
        pass


def respuesta_json_error(mensaje, codigo, status, codigo_error=None):
    data = {'ok': False, 'error': mensaje, 'codigo': codigo}
    if codigo_error:
        data['codigo_error'] = codigo_error
    return JsonResponse(data, status=status)


def redirige_a_login(response):
    if response.status_code not in (301, 302, 303, 307, 308):
        return False
    location = response.get('Location', '')
    if not location:
        return False
    login_url = getattr(settings, 'LOGIN_URL', '/accounts/login/')
    return urlsplit(location).path.startswith(login_url)


def render_pagina_error(request, plantilla, contexto, status):
    """Renderiza una página de error sin context processors ni consultas.

    Se pasa un ``dict`` (no ``RequestContext``) a propósito. Las plantillas
    reciben solo los datos que arma la vista.
    """
    datos = {'nombre_centro': settings.NOMBRE_CENTRO}
    datos.update(contexto or {})
    html = loader.get_template(plantilla).render(datos)
    return HttpResponse(
        html,
        status=status,
        content_type='text/html; charset=utf-8',
    )


def url_buzon_error(asunto):
    """URL del formulario del buzón con categoría Problema y asunto."""
    asunto = ' '.join(str(asunto or '').split())[:120]
    return reverse('buzon:crear') + '?' + urlencode(
        {'categoria': 'problema', 'asunto': asunto}
    )


def referer_seguro(request, default_url):
    """Usa el Referer solo si pertenece al mismo host."""
    referer = request.META.get('HTTP_REFERER', '')
    if not referer:
        return default_url
    try:
        partes = urlsplit(referer)
        if (
            partes.scheme in ('http', 'https')
            and partes.netloc == request.get_host()
        ):
            return referer
    except Exception:
        pass
    return default_url
