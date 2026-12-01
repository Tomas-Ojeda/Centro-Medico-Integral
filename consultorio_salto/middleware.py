"""Control de acceso global por rol.

Deniega por defecto a cualquier usuario autenticado que no sea
Administrador, Recepción o Profesional. El login, el logout, los archivos
estáticos y el admin (solo superusuarios) quedan fuera del bloqueo.
"""

from django.conf import settings
from django.core.exceptions import (
    PermissionDenied,
    SuspiciousOperation,
)
from django.http import Http404
from django.urls import reverse

from .errores import (
    enviar_email_error,
    es_ajax,
    es_respuesta_json,
    es_ruta_interna,
    generar_codigo_error,
    redirige_a_login,
    registrar_error,
    respuesta_json_error,
)
from .permisos import (
    MENSAJE_SIN_ROL,
    es_admin,
    es_profesional,
    es_recepcion,
)


class RolRequeridoMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user

        if not user.is_authenticated:
            return self.get_response(request)

        path = request.path_info

        # El admin de Django queda reservado a superusuarios.
        admin_path = reverse('admin:index')
        if path.startswith(admin_path):
            if es_admin(user):
                return self.get_response(request)
            return _respuesta_403(
                request,
                'El panel de administración es solo para administradores.',
            )

        # Login/logout deben seguir accesibles para poder entrar o salir.
        if (
            path.startswith(reverse('login'))
            or path.startswith(reverse('logout'))
        ):
            return self.get_response(request)

        # Archivos estáticos del admin/login.
        static_url = getattr(settings, 'STATIC_URL', None)
        if static_url and path.startswith(static_url):
            return self.get_response(request)

        if es_admin(user) or es_recepcion(user) or es_profesional(user):
            _recordar_buzon(request, user)
            return self.get_response(request)

        return _respuesta_403(request, MENSAJE_SIN_ROL)


def _respuesta_403(request, mensaje):
    """Devuelve la página de error propia en lugar del 403 genérico de Django.

    ``django.views.defaults.permission_denied`` carga ``403.html`` por su
    cuenta y no usa ``handler403``; por eso se llama directamente a la vista.
    """
    from .views import error_403

    return error_403(request, PermissionDenied(mensaje))


def _recordar_buzon(request, user):
    """Guarda en sesión si el usuario puede usar el buzón.

    Permite que la página 500 ofrezca el botón de aviso sin consultar la base
    durante el renderizado del error.
    """
    try:
        if 'puede_buzon' not in request.session:
            request.session['puede_buzon'] = bool(
                not es_admin(user)
                and (es_recepcion(user) or es_profesional(user))
            )
    except Exception:
        pass


class ErroresMiddleware:
    """Traduce excepciones y respuestas de error a páginas o JSON.

    - Asigna un código ``E-XXXXXX`` y registra los 500.
    - Devuelve JSON para peticiones AJAX (sesión vencida, permiso o error).
    - Reemplaza los 405 vacíos por una página explicativa.
    - Registra 403 y 404 de rutas internas sin datos personales.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        if es_ajax(request):
            if redirige_a_login(response):
                return respuesta_json_error(
                    'Tu sesión venció. Iniciá sesión de nuevo.',
                    'sesion',
                    401,
                )
            if (
                response.status_code == 403
                and not es_respuesta_json(response)
            ):
                response = respuesta_json_error(
                    'No tenés permiso para esta acción.',
                    'permiso',
                    403,
                )

        if (
            response.status_code == 405
            and not es_ajax(request)
            and not response.content
        ):
            from .views import error_405

            pagina = error_405(request)
            allow = response.get('Allow')
            if allow:
                pagina['Allow'] = allow
            response = pagina

        if (
            response.status_code in (403, 404)
            and es_ruta_interna(request)
        ):
            registrar_error(request, None, response.status_code)

        return response

    def process_exception(self, request, exception):
        if isinstance(exception, Http404):
            return None

        if isinstance(exception, PermissionDenied):
            if es_ajax(request):
                return respuesta_json_error(
                    'No tenés permiso para esta acción.',
                    'permiso',
                    403,
                )
            return None

        if isinstance(exception, SuspiciousOperation):
            # Django lo convierte en 400 (handler400).
            return None

        codigo = generar_codigo_error()
        request._error_codigo = codigo
        registrar_error(request, exception, 500, codigo)
        enviar_email_error(request, exception, codigo)

        if es_ajax(request):
            return respuesta_json_error(
                'Algo salió mal de nuestro lado.',
                'servidor',
                500,
                codigo,
            )
        return None
