import json
import re
from urllib.parse import quote, urlencode

from django.contrib.auth.models import Group, User
from django.core.exceptions import SuspiciousOperation
from django.test import Client, TestCase, override_settings
from django.urls import path, reverse

from consultorio_salto.permisos import GRUPO_PROFESIONAL, GRUPO_RECEPCION
from consultorio_salto.urls import urlpatterns as urls_proyecto

CLAVE = 'ClaveSegura2026!'


def _vista_error(request):
    raise ValueError('detalle sensible que no debe mostrarse')


def _vista_400(request):
    raise SuspiciousOperation('detalle técnico que no debe mostrarse')


urlpatterns = [
    path('__error_prueba__/', _vista_error),
    path('__error_400__/', _vista_400),
] + urls_proyecto

handler400 = 'consultorio_salto.views.error_400'
handler403 = 'consultorio_salto.views.error_403'
handler404 = 'consultorio_salto.views.error_404'
handler500 = 'consultorio_salto.views.error_500'


@override_settings(
    DEBUG=False,
    ALLOWED_HOSTS=['testserver', 'localhost'],
    ROOT_URLCONF=__name__,
)
class ErroresTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.grupo_recepcion, _ = Group.objects.get_or_create(
            name=GRUPO_RECEPCION
        )
        cls.grupo_profesional, _ = Group.objects.get_or_create(
            name=GRUPO_PROFESIONAL
        )
        cls.recepcion = User.objects.create_user(
            username='recepcion_errores',
            password=CLAVE,
        )
        cls.recepcion.groups.add(cls.grupo_recepcion)

        cls.profesional = User.objects.create_user(
            username='profesional_errores',
            password=CLAVE,
        )
        cls.profesional.groups.add(cls.grupo_profesional)

        cls.sin_rol = User.objects.create_user(
            username='sin_rol_errores',
            password=CLAVE,
        )

    def setUp(self):
        self.client = Client(raise_request_exception=False)

    def test_404_con_sesion_muestra_accesos_utiles(self):
        self.client.force_login(self.recepcion)
        response = self.client.get('/ruta-que-no-existe/')

        self.assertEqual(response.status_code, 404)
        contenido = response.content.decode()
        self.assertIn('No encontramos esa página', contenido)
        self.assertIn('Dashboard', contenido)
        self.assertIn('Pacientes', contenido)
        self.assertIn('Agenda', contenido)
        self.assertIn('Avisar al administrador', contenido)
        self.assertIn('/buzon/nuevo/', contenido)

    def test_404_sin_sesion_ofrece_login(self):
        response = self.client.get('/ruta-que-no-existe/')

        self.assertEqual(response.status_code, 404)
        contenido = response.content.decode()
        self.assertIn('No encontramos esa página', contenido)
        self.assertIn('Ir al inicio de sesión', contenido)
        self.assertNotIn('Avisar al administrador', contenido)

    def test_403_muestra_mensaje_propio_y_buzon_para_rol(self):
        self.client.force_login(self.profesional)
        response = self.client.get(reverse('turnos:buscar_pacientes'))

        self.assertEqual(response.status_code, 403)
        contenido = response.content.decode()
        self.assertIn(
            'Esta sección es solo para recepción o administración.',
            contenido,
        )
        self.assertIn('Pedir acceso al administrador', contenido)
        self.assertIn('/buzon/nuevo/', contenido)
        self.assertIn('categoria=problema', contenido)

    def test_403_sin_rol_no_muestra_boton_del_buzon(self):
        self.client.force_login(self.sin_rol)
        response = self.client.get(reverse('dashboard:index'))

        self.assertEqual(response.status_code, 403)
        contenido = response.content.decode()
        self.assertIn('No tenés acceso a esta sección', contenido)
        self.assertIn('no tiene un rol asignado', contenido)
        self.assertNotIn('/buzon/nuevo/', contenido)

    def test_csrf_failure_muestra_pagina_propia(self):
        client = Client(
            enforce_csrf_checks=True,
            raise_request_exception=False,
        )
        response = client.post(
            reverse('login'),
            {'username': 'alguien', 'password': 'loquesea'},
        )

        self.assertEqual(response.status_code, 403)
        contenido = response.content.decode()
        self.assertIn(
            'La página estuvo abierta demasiado tiempo o cambió tu sesión',
            contenido,
        )
        self.assertIn('Volver a la página anterior y recargarla', contenido)
        self.assertIn('Iniciar sesión', contenido)
        self.assertNotIn('CSRF verification failed', contenido)

    def test_ajax_csrf_failure_devuelve_403_json(self):
        client = Client(
            enforce_csrf_checks=True,
            raise_request_exception=False,
        )
        response = client.post(
            reverse('login'),
            {'username': 'alguien', 'password': 'loquesea'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 403)
        data = json.loads(response.content)
        self.assertFalse(data['ok'])
        self.assertEqual(data['codigo'], 'permiso')
        self.assertTrue(data['error'])

    def test_400_muestra_pagina_sin_detalles(self):
        response = self.client.get('/__error_400__/')

        self.assertEqual(response.status_code, 400)
        contenido = response.content.decode()
        self.assertIn('No pudimos procesar la solicitud', contenido)
        self.assertIn('Ir al inicio', contenido)
        self.assertNotIn('detalle técnico', contenido)
        self.assertNotIn('SuspiciousOperation', contenido)

    def test_405_en_get_a_logout_muestra_pagina(self):
        response = self.client.get(reverse('logout'))

        self.assertEqual(response.status_code, 405)
        contenido = response.content.decode()
        self.assertIn('Esa acción no está disponible desde acá', contenido)
        self.assertIn('Volver a la página anterior', contenido)

    def test_500_muestra_codigo_sin_detalles_y_sin_consultas(self):
        with self.assertLogs('consultorio.errores', level='ERROR') as logs:
            with self.assertNumQueries(0):
                response = self.client.get('/__error_prueba__/')

        self.assertEqual(response.status_code, 500)
        contenido = response.content.decode()
        self.assertIn('Algo salió mal de nuestro lado', contenido)
        self.assertIn('Tu información no se perdió', contenido)
        self.assertNotIn('Traceback', contenido)
        self.assertNotIn('ValueError', contenido)
        self.assertNotIn('detalle sensible', contenido)
        self.assertNotIn('.py', contenido)

        codigo = re.search(r'E-[0-9A-F]{6}', contenido)
        self.assertIsNotNone(codigo)
        log = '\n'.join(logs.output)
        self.assertIn(codigo.group(0), log)
        self.assertIn('/__error_prueba__/', log)
        self.assertIn('status=500', log)
        self.assertNotIn('detalle sensible', log)

    def test_ajax_sesion_vencida_devuelve_401_json(self):
        response = self.client.get(
            reverse('turnos:sala_espera'),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 401)
        data = json.loads(response.content)
        self.assertFalse(data['ok'])
        self.assertEqual(data['codigo'], 'sesion')
        self.assertTrue(data['error'])

    def test_ajax_sin_permiso_devuelve_403_json(self):
        self.client.force_login(self.sin_rol)
        response = self.client.get(
            reverse('dashboard:index'),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 403)
        data = json.loads(response.content)
        self.assertFalse(data['ok'])
        self.assertEqual(data['codigo'], 'permiso')
        self.assertTrue(data['error'])

    def test_ajax_error_500_devuelve_codigo_json(self):
        response = self.client.get(
            '/__error_prueba__/',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 500)
        data = json.loads(response.content)
        self.assertFalse(data['ok'])
        self.assertEqual(data['codigo'], 'servidor')
        self.assertRegex(data['codigo_error'], r'^E-[0-9A-F]{6}$')

    def test_buzon_lee_get_sanitizado(self):
        self.client.force_login(self.recepcion)
        asunto = 'Error E-ABC123 en /agenda/\n<script>alert(1)</script>'
        url = reverse('buzon:crear') + '?' + urlencode({
            'categoria': 'problema',
            'asunto': asunto,
        })
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        form = response.context['form']
        self.assertEqual(form.initial['categoria'], 'problema')
        self.assertNotIn('\n', form.initial['asunto'])
        self.assertLessEqual(len(form.initial['asunto']), 120)
        self.assertIn('Error E-ABC123', form.initial['asunto'])

    def test_buzon_ignora_categoria_invalida_y_acota_asunto(self):
        self.client.force_login(self.recepcion)
        url = reverse('buzon:crear') + '?' + urlencode({
            'categoria': 'no-existe',
            'asunto': quote('x' * 200),
        })
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        form = response.context['form']
        self.assertIsNone(form.initial.get('categoria'))
        self.assertEqual(len(form.initial['asunto']), 120)
