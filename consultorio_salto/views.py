from django.conf import settings
from django.urls import reverse

from .errores import (
    es_ajax,
    es_ruta_interna,
    generar_codigo_error,
    referer_seguro,
    registrar_error,
    render_pagina_error,
    respuesta_json_error,
    url_buzon_error,
)
from .permisos import es_admin, es_profesional, es_recepcion

MENSAJE_403_PREDETERMINADO = (
    'Tu usuario no tiene permiso para acceder a esta sección.'
)


def _mensaje_403(exception):
    mensaje = str(exception).strip() if exception else ''
    if not mensaje or mensaje.lower() == 'permission denied':
        return MENSAJE_403_PREDETERMINADO
    return mensaje


def _contexto_error(request, asunto):
    user = getattr(request, 'user', None)
    autenticado = bool(user and user.is_authenticated)
    admin = bool(autenticado and es_admin(user))
    recepcion = bool(autenticado and es_recepcion(user))
    profesional = bool(autenticado and es_profesional(user))
    mostrar_buzon = bool(
        autenticado and not admin and (recepcion or profesional)
    )
    return {
        'es_autenticado': autenticado,
        'es_admin': admin,
        'es_recepcion': recepcion,
        'es_profesional': profesional,
        'mostrar_buzon': mostrar_buzon,
        'buzon_url': url_buzon_error(asunto) if mostrar_buzon else '',
        'volver_url': referer_seguro(request, reverse('home')),
        'inicio_url': reverse('home'),
        'login_url': reverse('login'),
    }


def error_400(request, exception=None):
    contexto = _contexto_error(request, f'Error 400 en {request.path}')
    return render_pagina_error(
        request,
        'errores/400.html',
        contexto,
        400,
    )


def error_403(request, exception=None):
    contexto = _contexto_error(
        request,
        f'Solicitud de acceso a {request.path}',
    )
    contexto['mensaje'] = _mensaje_403(exception)
    return render_pagina_error(
        request,
        'errores/403.html',
        contexto,
        403,
    )


def error_404(request, exception=None):
    contexto = _contexto_error(request, f'Error 404 en {request.path}')
    return render_pagina_error(
        request,
        'errores/404.html',
        contexto,
        404,
    )


def error_405(request):
    contexto = _contexto_error(request, f'Error 405 en {request.path}')
    return render_pagina_error(
        request,
        'errores/405.html',
        contexto,
        405,
    )


def error_500(request):
    codigo = getattr(request, '_error_codigo', None)
    if not codigo:
        codigo = generar_codigo_error()
        if es_ruta_interna(request):
            registrar_error(request, None, 500, codigo)

    # No se consulta la base: el botón del buzón se muestra si la sesión
    # recuerda que el usuario tiene un rol habilitado. El permiso real se
    # vuelve a validar en la vista del buzón.
    mostrar_buzon = False
    if request.COOKIES.get(settings.SESSION_COOKIE_NAME):
        try:
            mostrar_buzon = bool(request.session.get('puede_buzon'))
        except Exception:
            mostrar_buzon = False

    contexto = {
        'codigo': codigo,
        'mostrar_buzon': mostrar_buzon,
        'buzon_url': (
            url_buzon_error(f'Error {codigo} en {request.path}')
            if mostrar_buzon
            else ''
        ),
        'recargar_url': request.path,
        'inicio_url': reverse('home'),
    }
    return render_pagina_error(
        request,
        'errores/500.html',
        contexto,
        500,
    )


def fallo_csrf(request, reason=''):
    """Respuesta propia para los rechazos de CSRF, sin el motivo técnico."""
    if es_ajax(request):
        return respuesta_json_error(
            'La página estuvo abierta demasiado tiempo o cambió tu sesión. '
            'Recargala y probá de nuevo.',
            'permiso',
            403,
        )

    contexto = _contexto_error(request, f'Error CSRF en {request.path}')
    contexto['volver_url'] = referer_seguro(request, reverse('home'))
    return render_pagina_error(
        request,
        'errores/csrf.html',
        contexto,
        403,
    )
