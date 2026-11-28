import io
import os
import shutil
import tempfile
import zipfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from django.contrib.auth.models import Group, User
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from admin_tools.views import generar_zip_adjuntos
from auditoria.models import LogAcceso
from consultorio_salto.context_processors import roles
from consultorio_salto.permisos import GRUPO_PROFESIONAL, GRUPO_RECEPCION
from profesionales.models import Profesional

from .models import Estado, Mensaje, Respuesta

CLAVE = 'ClaveSegura2026!'


class BaseBuzonTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.grupo_recepcion, _ = Group.objects.get_or_create(
            name=GRUPO_RECEPCION
        )
        cls.grupo_profesional, _ = Group.objects.get_or_create(
            name=GRUPO_PROFESIONAL
        )

        cls.admin = User.objects.create_superuser(
            username='admin_buzon',
            email='admin_buzon@example.com',
            password=CLAVE,
        )
        cls.recepcion = User.objects.create_user(
            username='recepcion_buzon',
            password=CLAVE,
        )
        cls.recepcion.groups.add(cls.grupo_recepcion)

        cls.prof_user = User.objects.create_user(
            username='prof_buzon',
            password=CLAVE,
        )
        cls.prof_user.groups.add(cls.grupo_profesional)
        cls.profesional = Profesional.objects.create(
            nombre='Ana',
            apellido='Buzón',
            dni='39000001',
            fecha_ingreso=timezone.localdate(),
            usuario=cls.prof_user,
        )

        cls.otro_prof_user = User.objects.create_user(
            username='prof_buzon_ajeno',
            password=CLAVE,
        )
        cls.otro_prof_user.groups.add(cls.grupo_profesional)
        Profesional.objects.create(
            nombre='Beto',
            apellido='Buzón',
            dni='39000002',
            fecha_ingreso=timezone.localdate(),
            usuario=cls.otro_prof_user,
        )

        cls.sin_rol = User.objects.create_user(
            username='sin_rol_buzon',
            password=CLAVE,
        )

    def setUp(self):
        self.media_root = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media_root)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)
        mail.outbox.clear()

    def login(self, user):
        self.client.force_login(user)

    def datos_mensaje(self, **kwargs):
        data = {
            'categoria': 'pregunta',
            'asunto': 'Asunto de prueba',
            'texto': 'Texto de prueba',
        }
        data.update(kwargs)
        return data

    def crear_mensaje(self, autor=None, **kwargs):
        data = {
            'autor': autor or self.recepcion,
            'categoria': 'pregunta',
            'asunto': 'Asunto',
            'texto': 'Texto',
        }
        data.update(kwargs)
        return Mensaje.objects.create(**data)

    def imagen_bytes(
        self,
        formato='JPEG',
        size=(120, 80),
        color=(200, 30, 30),
        exif=None,
    ):
        buffer = io.BytesIO()
        imagen = Image.new('RGB', size, color)
        kwargs = {'format': formato}
        if exif is not None:
            kwargs['exif'] = exif
        imagen.save(buffer, **kwargs)
        return buffer.getvalue()

    def archivo_imagen(
        self,
        nombre='captura.jpg',
        contenido=None,
        content_type='image/jpeg',
    ):
        return SimpleUploadedFile(
            nombre,
            contenido if contenido is not None else self.imagen_bytes(),
            content_type=content_type,
        )

    def contar(self, user):
        request = RequestFactory().get('/')
        request.user = user
        return roles(request)


class CreacionYPermisosTests(BaseBuzonTests):
    def test_recepcion_crea_mensaje_y_audita(self):
        self.login(self.recepcion)
        response = self.client.post(
            reverse('buzon:crear'),
            self.datos_mensaje(asunto='Sugerencia de recepción'),
        )

        self.assertEqual(response.status_code, 302)
        mensaje = Mensaje.objects.get()
        self.assertEqual(mensaje.autor, self.recepcion)
        self.assertEqual(mensaje.estado, Estado.NUEVA)
        self.assertTrue(mensaje.no_leido_admin)
        self.assertTrue(
            LogAcceso.objects.filter(
                usuario=self.recepcion,
                accion='crear',
                modelo='MensajeBuzon',
                objeto_id=mensaje.pk,
            ).exists()
        )

    def test_profesional_crea_mensaje(self):
        self.login(self.prof_user)
        response = self.client.post(
            reverse('buzon:crear'),
            self.datos_mensaje(asunto='Consulta del profesional'),
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            Mensaje.objects.filter(
                autor=self.prof_user,
                asunto='Consulta del profesional',
            ).exists()
        )

    def test_admin_que_entra_al_buzon_va_a_la_bandeja(self):
        self.login(self.admin)
        response = self.client.get(reverse('buzon:lista'))

        self.assertRedirects(response, reverse('buzon:bandeja'))

    def test_autor_ve_solo_sus_mensajes(self):
        self.crear_mensaje(
            autor=self.recepcion,
            asunto='Mensaje propio de recepción',
        )
        self.crear_mensaje(
            autor=self.prof_user,
            asunto='Mensaje ajeno del profesional',
        )

        self.login(self.recepcion)
        response = self.client.get(reverse('buzon:lista'))

        self.assertContains(response, 'Mensaje propio de recepción')
        self.assertNotContains(response, 'Mensaje ajeno del profesional')

    def test_tercero_recibe_404_en_hilo_ajeno(self):
        mensaje = self.crear_mensaje(autor=self.recepcion)
        self.login(self.otro_prof_user)

        self.assertEqual(
            self.client.get(
                reverse('buzon:detalle', args=[mensaje.pk])
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                reverse('buzon:responder', args=[mensaje.pk]),
                {'texto': 'No debería poder responder.'},
            ).status_code,
            404,
        )
        self.assertFalse(Respuesta.objects.exists())

    def test_usuario_sin_rol_recibe_403(self):
        self.login(self.sin_rol)

        self.assertEqual(
            self.client.get(reverse('buzon:lista')).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse('buzon:crear')).status_code,
            403,
        )

    def test_anonimo_redirige_al_login(self):
        response = self.client.get(reverse('buzon:lista'))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response['Location'])

    def test_solo_admin_accede_a_la_bandeja(self):
        self.login(self.recepcion)
        self.assertEqual(
            self.client.get(reverse('buzon:bandeja')).status_code,
            403,
        )

        self.login(self.prof_user)
        self.assertEqual(
            self.client.get(reverse('buzon:bandeja')).status_code,
            403,
        )

        self.login(self.admin)
        self.assertEqual(
            self.client.get(reverse('buzon:bandeja')).status_code,
            200,
        )

    def test_admin_abre_detalle_y_marca_mensaje_leido(self):
        mensaje = self.crear_mensaje()
        self.assertTrue(mensaje.no_leido_admin)

        self.login(self.admin)
        response = self.client.get(
            reverse('buzon:bandeja_detalle', args=[mensaje.pk])
        )

        self.assertEqual(response.status_code, 200)
        mensaje.refresh_from_db()
        self.assertFalse(mensaje.no_leido_admin)

    def test_autor_abre_hilo_y_marca_respuestas_leidas(self):
        mensaje = self.crear_mensaje()
        respuesta = Respuesta.objects.create(
            mensaje=mensaje,
            autor=self.admin,
            texto='Respuesta del administrador.',
            no_leida_autor=True,
        )

        self.login(self.recepcion)
        response = self.client.get(
            reverse('buzon:detalle', args=[mensaje.pk])
        )

        self.assertEqual(response.status_code, 200)
        respuesta.refresh_from_db()
        self.assertFalse(respuesta.no_leida_autor)

    def test_admin_responde_y_marca_no_leida_para_el_autor(self):
        mensaje = self.crear_mensaje()
        self.login(self.admin)

        response = self.client.post(
            reverse('buzon:responder', args=[mensaje.pk]),
            {'texto': 'Respuesta del administrador.'},
        )

        self.assertEqual(response.status_code, 302)
        respuesta = Respuesta.objects.get()
        self.assertEqual(respuesta.autor, self.admin)
        self.assertEqual(respuesta.mensaje, mensaje)
        self.assertTrue(respuesta.no_leida_autor)
        self.assertTrue(
            LogAcceso.objects.filter(
                accion='crear',
                modelo='RespuestaBuzon',
                objeto_id=respuesta.pk,
            ).exists()
        )

    def test_autor_responde_y_marca_no_leido_para_admin(self):
        mensaje = self.crear_mensaje(no_leido_admin=False)
        self.login(self.recepcion)

        response = self.client.post(
            reverse('buzon:responder', args=[mensaje.pk]),
            {'texto': 'Respuesta del autor.'},
        )

        self.assertEqual(response.status_code, 302)
        respuesta = Respuesta.objects.get()
        self.assertFalse(respuesta.no_leida_autor)
        mensaje.refresh_from_db()
        self.assertTrue(mensaje.no_leido_admin)

    def test_mensaje_descartado_no_admite_respuestas(self):
        mensaje = self.crear_mensaje(estado=Estado.DESCARTADA)
        self.login(self.recepcion)

        response = self.client.post(
            reverse('buzon:responder', args=[mensaje.pk]),
            {'texto': 'No debería guardarse.'},
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Respuesta.objects.exists())

    def test_solo_admin_cambia_estado(self):
        mensaje = self.crear_mensaje()

        self.login(self.recepcion)
        response = self.client.post(
            reverse('buzon:estado', args=[mensaje.pk]),
            {'estado': Estado.RESUELTA},
        )
        self.assertEqual(response.status_code, 403)
        mensaje.refresh_from_db()
        self.assertEqual(mensaje.estado, Estado.NUEVA)

        self.login(self.admin)
        response = self.client.post(
            reverse('buzon:estado', args=[mensaje.pk]),
            {'estado': Estado.RESUELTA},
        )
        self.assertEqual(response.status_code, 302)
        mensaje.refresh_from_db()
        self.assertEqual(mensaje.estado, Estado.RESUELTA)
        self.assertTrue(
            LogAcceso.objects.filter(
                accion='editar',
                modelo='MensajeBuzon',
                objeto_id=mensaje.pk,
                detalle__contains='Resuelta',
            ).exists()
        )

    def test_solo_admin_elimina_mensaje(self):
        mensaje = self.crear_mensaje()

        self.login(self.recepcion)
        response = self.client.post(
            reverse('buzon:eliminar', args=[mensaje.pk])
        )
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Mensaje.objects.filter(pk=mensaje.pk).exists())

        self.login(self.admin)
        response = self.client.post(
            reverse('buzon:eliminar', args=[mensaje.pk])
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Mensaje.objects.filter(pk=mensaje.pk).exists())
        self.assertTrue(
            LogAcceso.objects.filter(
                accion='borrar',
                modelo='MensajeBuzon',
                objeto_id=mensaje.pk,
            ).exists()
        )

    def test_solo_admin_elimina_captura(self):
        mensaje = self.crear_mensaje(captura=self.archivo_imagen())
        ruta = mensaje.captura.path
        self.assertTrue(os.path.exists(ruta))

        self.login(self.recepcion)
        response = self.client.post(
            reverse('buzon:eliminar_captura', args=[mensaje.pk])
        )
        self.assertEqual(response.status_code, 403)
        self.assertTrue(os.path.exists(ruta))

        self.login(self.admin)
        response = self.client.post(
            reverse('buzon:eliminar_captura', args=[mensaje.pk])
        )
        self.assertEqual(response.status_code, 302)
        mensaje.refresh_from_db()
        self.assertFalse(mensaje.captura)
        self.assertFalse(os.path.exists(ruta))


class BandejaFiltrosTests(BaseBuzonTests):
    def test_filtros_por_estado_categoria_rol_y_busqueda(self):
        recepcion_msg = self.crear_mensaje(
            autor=self.recepcion,
            asunto='Necesito una planilla nueva',
            texto='Texto de recepción',
            categoria='sugerencia',
            estado=Estado.NUEVA,
        )
        profesional_msg = self.crear_mensaje(
            autor=self.prof_user,
            asunto='Error al guardar la consulta',
            texto='Texto del profesional',
            categoria='problema',
            estado=Estado.RESUELTA,
        )
        sin_rol_msg = self.crear_mensaje(
            autor=self.sin_rol,
            asunto='Mensaje de un usuario sin rol',
            texto='Texto sin rol',
            categoria='otro',
        )

        self.login(self.admin)
        url = reverse('buzon:bandeja')

        response = self.client.get(url)
        self.assertContains(response, recepcion_msg.asunto)
        self.assertContains(response, profesional_msg.asunto)
        self.assertContains(response, sin_rol_msg.asunto)

        response = self.client.get(url, {'estado': Estado.RESUELTA})
        self.assertContains(response, profesional_msg.asunto)
        self.assertNotContains(response, recepcion_msg.asunto)

        response = self.client.get(url, {'categoria': 'problema'})
        self.assertContains(response, profesional_msg.asunto)
        self.assertNotContains(response, recepcion_msg.asunto)

        response = self.client.get(url, {'rol': 'recepcion'})
        self.assertContains(response, recepcion_msg.asunto)
        self.assertNotContains(response, profesional_msg.asunto)

        response = self.client.get(url, {'rol': 'profesional'})
        self.assertContains(response, profesional_msg.asunto)
        self.assertNotContains(response, recepcion_msg.asunto)

        response = self.client.get(url, {'rol': 'sin_rol'})
        self.assertContains(response, sin_rol_msg.asunto)
        self.assertNotContains(response, recepcion_msg.asunto)

        response = self.client.get(url, {'q': 'planilla nueva'})
        self.assertContains(response, recepcion_msg.asunto)
        self.assertNotContains(response, profesional_msg.asunto)

        response = self.client.get(url, {'q': 'Texto del profesional'})
        self.assertContains(response, profesional_msg.asunto)
        self.assertNotContains(response, recepcion_msg.asunto)


class ContadoresTests(BaseBuzonTests):
    def test_contadores_correctos_y_se_reinician_al_leer(self):
        mensaje = self.crear_mensaje(autor=self.recepcion)

        ctx_admin = self.contar(self.admin)
        ctx_recepcion = self.contar(self.recepcion)
        ctx_ajeno = self.contar(self.otro_prof_user)

        self.assertEqual(ctx_admin['buzon_no_leidos_count'], 1)
        self.assertEqual(ctx_admin['buzon_respuestas_no_leidas_count'], 0)
        self.assertEqual(ctx_recepcion['buzon_no_leidos_count'], 0)
        self.assertEqual(ctx_recepcion['buzon_respuestas_no_leidas_count'], 0)
        self.assertEqual(ctx_ajeno['buzon_respuestas_no_leidas_count'], 0)

        respuesta = Respuesta.objects.create(
            mensaje=mensaje,
            autor=self.admin,
            texto='Respuesta del administrador.',
            no_leida_autor=True,
        )
        self.assertEqual(
            self.contar(self.recepcion)['buzon_respuestas_no_leidas_count'],
            1,
        )
        self.assertEqual(
            self.contar(self.otro_prof_user)[
                'buzon_respuestas_no_leidas_count'
            ],
            0,
        )

        self.login(self.admin)
        self.client.get(
            reverse('buzon:bandeja_detalle', args=[mensaje.pk])
        )
        self.assertEqual(
            self.contar(self.admin)['buzon_no_leidos_count'],
            0,
        )

        self.login(self.recepcion)
        self.client.get(reverse('buzon:detalle', args=[mensaje.pk]))
        self.assertEqual(
            self.contar(self.recepcion)['buzon_respuestas_no_leidas_count'],
            0,
        )
        respuesta.refresh_from_db()
        self.assertFalse(respuesta.no_leida_autor)


class LimiteMensajesTests(BaseBuzonTests):
    def test_maximo_diez_mensajes_por_hora(self):
        for indice in range(10):
            self.crear_mensaje(
                autor=self.recepcion,
                asunto=f'Mensaje {indice}',
            )

        self.login(self.recepcion)
        response = self.client.post(
            reverse('buzon:crear'),
            self.datos_mensaje(asunto='Mensaje once'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'límite de 10')
        self.assertEqual(
            Mensaje.objects.filter(autor=self.recepcion).count(),
            10,
        )

    def test_limite_no_cuenta_mensajes_viejos(self):
        for indice in range(10):
            self.crear_mensaje(
                autor=self.recepcion,
                asunto=f'Mensaje viejo {indice}',
            )
        Mensaje.objects.filter(autor=self.recepcion).update(
            creado=timezone.now() - timedelta(hours=2)
        )

        self.login(self.recepcion)
        response = self.client.post(
            reverse('buzon:crear'),
            self.datos_mensaje(asunto='Mensaje nuevo'),
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            Mensaje.objects.filter(asunto='Mensaje nuevo').exists()
        )


class CapturaTests(BaseBuzonTests):
    def test_captura_valida_se_reduce_y_queda_sin_exif(self):
        exif = Image.Exif()
        exif[0x0112] = 6
        archivo = self.archivo_imagen(
            contenido=self.imagen_bytes(size=(2000, 100), exif=exif)
        )

        self.login(self.recepcion)
        response = self.client.post(
            reverse('buzon:crear'),
            self.datos_mensaje(captura=archivo),
        )

        self.assertEqual(response.status_code, 302)
        mensaje = Mensaje.objects.get()
        self.assertTrue(mensaje.captura)
        with Image.open(mensaje.captura.path) as imagen:
            self.assertLessEqual(max(imagen.size), 1600)
            self.assertEqual(len(imagen.getexif()), 0)

    def test_capturas_png_y_webp_validas(self):
        self.login(self.recepcion)
        casos = [
            ('PNG', 'captura.png', 'image/png'),
            ('WEBP', 'captura.webp', 'image/webp'),
        ]
        for formato, nombre, content_type in casos:
            with self.subTest(formato=formato):
                response = self.client.post(
                    reverse('buzon:crear'),
                    self.datos_mensaje(
                        asunto=f'Captura {formato}',
                        captura=SimpleUploadedFile(
                            nombre,
                            self.imagen_bytes(formato=formato),
                            content_type=content_type,
                        ),
                    ),
                )
                self.assertEqual(response.status_code, 302)
                self.assertTrue(
                    Mensaje.objects.filter(
                        asunto=f'Captura {formato}'
                    ).exists()
                )

    def test_captura_gif_rechazada(self):
        self.login(self.recepcion)
        response = self.client.post(
            reverse('buzon:crear'),
            self.datos_mensaje(
                captura=SimpleUploadedFile(
                    'captura.gif',
                    self.imagen_bytes(formato='GIF'),
                    content_type='image/gif',
                )
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn('captura', response.context['form'].errors)
        self.assertFalse(Mensaje.objects.exists())

    def test_captura_svg_rechazada(self):
        self.login(self.recepcion)
        response = self.client.post(
            reverse('buzon:crear'),
            self.datos_mensaje(
                captura=SimpleUploadedFile(
                    'captura.svg',
                    b'<svg xmlns="http://www.w3.org/2000/svg"></svg>',
                    content_type='image/svg+xml',
                )
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn('captura', response.context['form'].errors)
        self.assertFalse(Mensaje.objects.exists())

    def test_captura_imagen_falsa_rechazada(self):
        self.login(self.recepcion)
        response = self.client.post(
            reverse('buzon:crear'),
            self.datos_mensaje(
                captura=SimpleUploadedFile(
                    'captura.jpg',
                    b'esto no es una imagen',
                    content_type='image/jpeg',
                )
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn('captura', response.context['form'].errors)
        self.assertFalse(Mensaje.objects.exists())

    def test_captura_mayor_a_cinco_mb_rechazada(self):
        contenido = self.imagen_bytes() + b'0' * (5 * 1024 * 1024)
        self.login(self.recepcion)
        response = self.client.post(
            reverse('buzon:crear'),
            self.datos_mensaje(
                captura=SimpleUploadedFile(
                    'captura.jpg',
                    contenido,
                    content_type='image/jpeg',
                )
            ),
        )

        self.assertEqual(response.status_code, 200)
        errores = str(response.context['form'].errors['captura'])
        self.assertIn('5 MB', errores)
        self.assertFalse(Mensaje.objects.exists())

    def test_captura_solo_la_ven_autor_y_admin(self):
        mensaje = self.crear_mensaje(
            autor=self.recepcion,
            captura=self.archivo_imagen(),
        )
        url = reverse('buzon:captura', args=[mensaje.pk])

        self.login(self.recepcion)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/jpeg')
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        response.close()

        self.login(self.otro_prof_user)
        self.assertEqual(self.client.get(url).status_code, 404)

        self.login(self.admin)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        response.close()

        self.client.logout()
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response['Location'])

    def test_eliminar_mensaje_borra_archivo_de_captura(self):
        mensaje = self.crear_mensaje(captura=self.archivo_imagen())
        ruta = mensaje.captura.path
        self.assertTrue(os.path.exists(ruta))

        self.login(self.admin)
        self.client.post(reverse('buzon:eliminar', args=[mensaje.pk]))

        self.assertFalse(Mensaje.objects.filter(pk=mensaje.pk).exists())
        self.assertFalse(os.path.exists(ruta))

    def test_eliminar_usuario_borra_archivo_de_captura(self):
        mensaje = self.crear_mensaje(
            autor=self.prof_user,
            captura=self.archivo_imagen(),
        )
        ruta = mensaje.captura.path
        self.assertTrue(os.path.exists(ruta))

        self.prof_user.delete()

        self.assertFalse(os.path.exists(ruta))
        mensaje.refresh_from_db()
        self.assertIsNone(mensaje.autor)
        self.assertFalse(mensaje.captura)


class PrivacidadTests(BaseBuzonTests):
    def test_aviso_de_privacidad_visible(self):
        self.login(self.recepcion)
        response = self.client.get(reverse('buzon:crear'))

        self.assertContains(
            response,
            'No escribas datos de pacientes (nombres, DNI, historias '
            'clínicas) ni subas capturas que los muestren.',
        )

    def test_posible_dni_sin_confirmacion_no_envia(self):
        self.login(self.recepcion)
        response = self.client.post(
            reverse('buzon:crear'),
            self.datos_mensaje(
                texto='El paciente tiene DNI 12345678 y necesita un turno.'
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'confirmo_sin_datos_pacientes',
            response.context['form'].errors,
        )
        self.assertFalse(Mensaje.objects.exists())

    def test_posible_dni_con_confirmacion_envia(self):
        self.login(self.recepcion)
        response = self.client.post(
            reverse('buzon:crear'),
            self.datos_mensaje(
                texto='El paciente tiene DNI 12345678 y necesita un turno.',
                confirmo_sin_datos_pacientes='on',
            ),
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(Mensaje.objects.exists())

    def test_texto_sin_dni_no_requiere_confirmacion(self):
        self.login(self.recepcion)
        response = self.client.post(
            reverse('buzon:crear'),
            self.datos_mensaje(texto='Tengo 123456 de saldo en la planilla.'),
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(Mensaje.objects.exists())

    def test_posible_dni_en_asunto_tambien_pide_confirmacion(self):
        self.login(self.recepcion)
        response = self.client.post(
            reverse('buzon:crear'),
            self.datos_mensaje(asunto='Consulta 87654321'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'confirmo_sin_datos_pacientes',
            response.context['form'].errors,
        )
        self.assertFalse(Mensaje.objects.exists())


@override_settings(
    BUZON_EMAIL_AVISO='admin@example.com',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    EMAIL_HOST='smtp.example.com',
    EMAIL_HOST_USER='usuario',
    EMAIL_HOST_PASSWORD='clave',
    EMAIL_PORT=587,
    EMAIL_USE_TLS=True,
    DEFAULT_FROM_EMAIL='noreply@example.com',
)
class EmailTests(BaseBuzonTests):
    def test_email_no_se_envia_sin_configuracion(self):
        with override_settings(BUZON_EMAIL_AVISO=''):
            self.login(self.recepcion)
            response = self.client.post(
                reverse('buzon:crear'),
                self.datos_mensaje(asunto='Sin aviso por email'),
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 0)

    def test_email_se_envia_con_configuracion(self):
        self.login(self.recepcion)
        response = self.client.post(
            reverse('buzon:crear'),
            self.datos_mensaje(
                asunto='Aviso de prueba',
                texto='TEXTO_COMPLETO_QUE_NO_DEBE_IR_EN_EL_CORREO',
            ),
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]
        self.assertIn('Aviso de prueba', correo.subject)
        self.assertIn('Pregunta', correo.body)
        self.assertIn('/buzon/bandeja/', correo.body)
        self.assertNotIn(
            'TEXTO_COMPLETO_QUE_NO_DEBE_IR_EN_EL_CORREO',
            correo.body,
        )

    def test_fallo_de_email_no_rompe_la_vista(self):
        self.login(self.recepcion)
        with patch(
            'buzon.notifications.send_mail',
            side_effect=Exception('falla simulada'),
        ):
            with self.assertLogs('buzon', level='ERROR'):
                response = self.client.post(
                    reverse('buzon:crear'),
                    self.datos_mensaje(asunto='Mensaje con fallo de email'),
                )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            Mensaje.objects.filter(
                asunto='Mensaje con fallo de email'
            ).exists()
        )


class AuditoriaTests(BaseBuzonTests):
    def test_auditoria_no_guarda_el_texto_del_mensaje_ni_la_respuesta(self):
        texto_mensaje = 'TEXTO_SECRETO_DEL_MENSAJE_123'
        texto_respuesta = 'RESPUESTA_SECRETA_456'

        self.login(self.recepcion)
        self.client.post(
            reverse('buzon:crear'),
            self.datos_mensaje(texto=texto_mensaje),
        )
        mensaje = Mensaje.objects.get()

        self.login(self.admin)
        self.client.post(
            reverse('buzon:responder', args=[mensaje.pk]),
            {'texto': texto_respuesta},
        )
        self.client.post(
            reverse('buzon:estado', args=[mensaje.pk]),
            {'estado': Estado.EN_REVISION},
        )
        self.client.post(reverse('buzon:eliminar', args=[mensaje.pk]))

        logs = LogAcceso.objects.filter(
            modelo__in=['MensajeBuzon', 'RespuestaBuzon']
        )
        self.assertGreaterEqual(logs.count(), 4)
        for log in logs:
            self.assertNotIn(texto_mensaje, log.detalle)
            self.assertNotIn(texto_respuesta, log.detalle)


class RespaldoTests(BaseBuzonTests):
    def test_zip_de_respaldo_incluye_la_carpeta_buzon(self):
        carpeta = Path(self.media_root) / 'buzon'
        carpeta.mkdir(parents=True)
        (carpeta / 'captura.png').write_bytes(b'contenido de captura')

        archivo, cantidad, _ = generar_zip_adjuntos(self.media_root)
        try:
            with zipfile.ZipFile(archivo) as contenido:
                nombres = set(contenido.namelist())
        finally:
            archivo.close()

        self.assertEqual(cantidad, 1)
        self.assertIn('buzon/captura.png', nombres)


class ModeloTests(BaseBuzonTests):
    def test_numero_visible_con_cuatro_digitos(self):
        self.assertEqual(Mensaje(pk=12).numero, '#0012')
        self.assertEqual(Mensaje(pk=12345).numero, '#12345')
        self.assertEqual(Mensaje(pk=None).numero, '#—')
