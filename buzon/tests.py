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

from .models import (
    Alcance,
    Aviso,
    DestinatarioAviso,
    Estado,
    Importancia,
    Mensaje,
    Respuesta,
)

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

    def datos_aviso(self, **kwargs):
        data = {
            'titulo': 'Aviso de prueba',
            'texto': 'Texto del aviso',
            'importancia': Importancia.NORMAL,
            'alcance': Alcance.TODOS,
            'permite_respuesta': 'on',
        }
        data.update(kwargs)
        return data

    def crear_aviso(self, destinatarios=None, **kwargs):
        data = {
            'titulo': 'Aviso de prueba',
            'texto': 'Texto del aviso',
            'importancia': Importancia.NORMAL,
            'alcance': Alcance.TODOS,
            'creado_por': self.admin,
        }
        data.update(kwargs)
        aviso = Aviso.objects.create(**data)
        for usuario in destinatarios or []:
            DestinatarioAviso.objects.create(
                aviso=aviso,
                usuario=usuario,
            )
        return aviso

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

    def test_texto_con_digitos_se_envia_normalmente(self):
        self.login(self.recepcion)
        response = self.client.post(
            reverse('buzon:crear'),
            self.datos_mensaje(
                texto='El paciente tiene DNI 12345678 y necesita un turno.'
            ),
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            Mensaje.objects.filter(
                texto='El paciente tiene DNI 12345678 y necesita un turno.'
            ).exists()
        )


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


class AvisosPermisosTests(BaseBuzonTests):
    def test_solo_admin_crea_aviso(self):
        for usuario in (self.recepcion, self.prof_user, self.sin_rol):
            with self.subTest(usuario=usuario.username):
                self.login(usuario)
                self.assertEqual(
                    self.client.get(reverse('buzon:aviso_crear')).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.post(
                        reverse('buzon:aviso_crear'),
                        self.datos_aviso(),
                    ).status_code,
                    403,
                )
        self.assertFalse(Aviso.objects.exists())

    def test_solo_admin_ve_listado_y_detalle(self):
        aviso = self.crear_aviso(destinatarios=[self.recepcion])

        for usuario in (self.recepcion, self.prof_user, self.sin_rol):
            with self.subTest(usuario=usuario.username):
                self.login(usuario)
                self.assertEqual(
                    self.client.get(
                        reverse('buzon:avisos_enviados')
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.get(
                        reverse(
                            'buzon:aviso_enviado_detalle',
                            args=[aviso.pk],
                        )
                    ).status_code,
                    403,
                )

        self.login(self.admin)
        self.assertEqual(
            self.client.get(reverse('buzon:avisos_enviados')).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                reverse('buzon:aviso_enviado_detalle', args=[aviso.pk])
            ).status_code,
            200,
        )

    def test_solo_admin_archiva_y_elimina(self):
        aviso = self.crear_aviso(destinatarios=[self.recepcion])

        self.login(self.recepcion)
        self.assertEqual(
            self.client.post(
                reverse('buzon:aviso_archivar', args=[aviso.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse('buzon:aviso_eliminar', args=[aviso.pk])
            ).status_code,
            403,
        )
        aviso.refresh_from_db()
        self.assertFalse(aviso.archivado)
        self.assertTrue(Aviso.objects.filter(pk=aviso.pk).exists())

        self.login(self.admin)
        self.assertEqual(
            self.client.post(
                reverse('buzon:aviso_archivar', args=[aviso.pk])
            ).status_code,
            302,
        )
        aviso.refresh_from_db()
        self.assertTrue(aviso.archivado)

        self.assertEqual(
            self.client.post(
                reverse('buzon:aviso_eliminar', args=[aviso.pk])
            ).status_code,
            302,
        )
        self.assertFalse(Aviso.objects.filter(pk=aviso.pk).exists())

    def test_formulario_incluye_boton_de_plantilla(self):
        self.login(self.admin)
        response = self.client.get(reverse('buzon:aviso_crear'))

        self.assertContains(
            response,
            'Usar plantilla de bienvenida del buzón',
        )

    def test_auditoria_de_envio_archivado_y_eliminacion_sin_texto(self):
        texto = 'TEXTO_SECRETO_DEL_AVISO_987'

        self.login(self.admin)
        self.client.post(
            reverse('buzon:aviso_crear'),
            self.datos_aviso(texto=texto),
        )
        aviso = Aviso.objects.get()

        envio = LogAcceso.objects.get(
            accion='crear',
            modelo='AvisoBuzon',
            objeto_id=aviso.pk,
        )
        self.assertIn('Alcance', envio.detalle)
        self.assertIn('Destinatarios: 3', envio.detalle)
        self.assertNotIn(texto, envio.detalle)

        self.client.post(
            reverse('buzon:aviso_archivar', args=[aviso.pk])
        )
        self.assertTrue(
            LogAcceso.objects.filter(
                accion='editar',
                modelo='AvisoBuzon',
                objeto_id=aviso.pk,
                detalle__contains='archivado',
            ).exists()
        )

        self.client.post(
            reverse('buzon:aviso_eliminar', args=[aviso.pk])
        )
        self.assertTrue(
            LogAcceso.objects.filter(
                accion='borrar',
                modelo='AvisoBuzon',
                objeto_id=aviso.pk,
            ).exists()
        )


class AvisosDestinatariosTests(BaseBuzonTests):
    def enviar(self, alcance, **extra):
        self.login(self.admin)
        response = self.client.post(
            reverse('buzon:aviso_crear'),
            self.datos_aviso(alcance=alcance, **extra),
        )
        self.assertEqual(response.status_code, 302)
        return Aviso.objects.latest('pk')

    def usuarios_de(self, aviso):
        return set(
            aviso.destinatarios.values_list(
                'usuario__username',
                flat=True,
            )
        )

    def test_alcance_todos_excluye_admin_inactivos_y_sin_rol(self):
        inactivo = User.objects.create_user(
            username='inactivo_recepcion',
            password=CLAVE,
            is_active=False,
        )
        inactivo.groups.add(self.grupo_recepcion)

        aviso = self.enviar(Alcance.TODOS)

        self.assertEqual(
            self.usuarios_de(aviso),
            {'recepcion_buzon', 'prof_buzon', 'prof_buzon_ajeno'},
        )
        self.assertNotIn('admin_buzon', self.usuarios_de(aviso))
        self.assertNotIn('sin_rol_buzon', self.usuarios_de(aviso))
        self.assertNotIn('inactivo_recepcion', self.usuarios_de(aviso))

    def test_alcance_recepcion(self):
        aviso = self.enviar(Alcance.RECEPCION)

        self.assertEqual(self.usuarios_de(aviso), {'recepcion_buzon'})

    def test_alcance_profesionales_excluye_quienes_son_recepcion(self):
        dual = User.objects.create_user(
            username='dual_buzon',
            password=CLAVE,
        )
        dual.groups.add(self.grupo_recepcion, self.grupo_profesional)

        aviso = self.enviar(Alcance.PROFESIONALES)

        self.assertEqual(
            self.usuarios_de(aviso),
            {'prof_buzon', 'prof_buzon_ajeno'},
        )

    def test_alcance_personas_especificas(self):
        aviso = self.enviar(
            Alcance.USUARIOS,
            personas=[self.prof_user.pk],
        )

        self.assertEqual(self.usuarios_de(aviso), {'prof_buzon'})

    def test_personas_especificas_requiere_al_menos_una(self):
        self.login(self.admin)
        response = self.client.post(
            reverse('buzon:aviso_crear'),
            self.datos_aviso(alcance=Alcance.USUARIOS),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn('personas', response.context['form'].errors)
        self.assertFalse(Aviso.objects.exists())

    def test_destinatarios_quedan_fijos_al_enviar(self):
        aviso = self.enviar(Alcance.RECEPCION)

        nuevo = User.objects.create_user(
            username='nueva_recepcion',
            password=CLAVE,
        )
        nuevo.groups.add(self.grupo_recepcion)

        self.assertEqual(aviso.destinatarios.count(), 1)
        self.assertFalse(
            aviso.destinatarios.filter(usuario=nuevo).exists()
        )


class AvisosVisibilidadTests(BaseBuzonTests):
    def test_usuario_ve_solo_sus_avisos(self):
        propio = self.crear_aviso(
            titulo='Aviso para recepción',
            destinatarios=[self.recepcion],
        )
        ajeno = self.crear_aviso(
            titulo='Aviso para profesional',
            destinatarios=[self.prof_user],
        )

        self.login(self.recepcion)
        response = self.client.get(reverse('buzon:avisos'))
        self.assertContains(response, propio.titulo)
        self.assertNotContains(response, ajeno.titulo)
        self.assertEqual(
            self.client.get(
                reverse('buzon:aviso_detalle', args=[propio.pk])
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                reverse('buzon:aviso_detalle', args=[ajeno.pk])
            ).status_code,
            404,
        )

    def test_aviso_archivado_o_vencido_da_404(self):
        archivado = self.crear_aviso(
            titulo='Aviso archivado',
            destinatarios=[self.recepcion],
            archivado=True,
        )
        vencido = self.crear_aviso(
            titulo='Aviso vencido',
            destinatarios=[self.recepcion],
            vence_el=timezone.localdate() - timedelta(days=1),
        )

        self.login(self.recepcion)
        for aviso in (archivado, vencido):
            with self.subTest(aviso=aviso.titulo):
                self.assertEqual(
                    self.client.get(
                        reverse('buzon:aviso_detalle', args=[aviso.pk])
                    ).status_code,
                    404,
                )

        response = self.client.get(reverse('buzon:avisos'))
        self.assertNotContains(response, archivado.titulo)
        self.assertNotContains(response, vencido.titulo)

    def test_usuario_sin_rol_recibe_403(self):
        self.login(self.sin_rol)

        self.assertEqual(
            self.client.get(reverse('buzon:avisos')).status_code,
            403,
        )

    def test_aviso_importante_sin_leer_aparece_primero(self):
        self.crear_aviso(
            titulo='Aviso normal',
            destinatarios=[self.recepcion],
        )
        self.crear_aviso(
            titulo='Aviso importante',
            importancia=Importancia.IMPORTANTE,
            destinatarios=[self.recepcion],
        )

        self.login(self.recepcion)
        contenido = self.client.get(reverse('buzon:avisos')).content.decode()
        self.assertLess(
            contenido.index('Aviso importante'),
            contenido.index('Aviso normal'),
        )


class AvisosLecturaTests(BaseBuzonTests):
    def test_abrir_aviso_marca_leido_y_baja_contador(self):
        aviso = self.crear_aviso(destinatarios=[self.recepcion])

        self.assertEqual(
            self.contar(self.recepcion)['buzon_avisos_no_leidos_count'],
            1,
        )
        self.assertEqual(
            self.contar(self.recepcion)[
                'buzon_respuestas_no_leidas_count'
            ],
            1,
        )

        self.login(self.recepcion)
        response = self.client.get(
            reverse('buzon:aviso_detalle', args=[aviso.pk])
        )
        self.assertEqual(response.status_code, 200)

        destinatario = DestinatarioAviso.objects.get(
            aviso=aviso,
            usuario=self.recepcion,
        )
        self.assertIsNotNone(destinatario.leido_en)
        self.assertEqual(
            self.contar(self.recepcion)['buzon_avisos_no_leidos_count'],
            0,
        )
        self.assertEqual(
            self.contar(self.recepcion)[
                'buzon_respuestas_no_leidas_count'
            ],
            0,
        )
        # La lectura no se audita.
        self.assertFalse(
            LogAcceso.objects.filter(
                modelo='AvisoBuzon',
                objeto_id=aviso.pk,
            ).exists()
        )

    def test_progreso_leido_por_x_de_y_y_filtro_sin_leer(self):
        aviso = self.crear_aviso(
            destinatarios=[
                self.recepcion,
                self.prof_user,
                self.otro_prof_user,
            ],
        )
        DestinatarioAviso.objects.filter(
            aviso=aviso,
            usuario=self.recepcion,
        ).update(leido_en=timezone.now())

        self.login(self.admin)
        response = self.client.get(
            reverse('buzon:aviso_enviado_detalle', args=[aviso.pk])
        )
        self.assertContains(response, 'Leído por 1 de 3')

        response = self.client.get(reverse('buzon:avisos_enviados'))
        self.assertContains(response, 'Leído por 1 de 3')

        response = self.client.get(
            reverse('buzon:aviso_enviado_detalle', args=[aviso.pk]),
            {'sin_leer': '1'},
        )
        self.assertNotContains(response, 'recepcion_buzon')
        self.assertContains(response, 'prof_buzon')


class AvisosRespuestaTests(BaseBuzonTests):
    def test_responder_crea_mensaje_vinculado_y_llega_a_la_bandeja(self):
        aviso = self.crear_aviso(
            titulo='Nuevo buzón',
            destinatarios=[self.recepcion],
        )

        self.login(self.recepcion)
        response = self.client.get(
            reverse('buzon:crear') + f'?aviso={aviso.pk}'
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Re: Nuevo buzón')

        response = self.client.post(
            reverse('buzon:crear'),
            self.datos_mensaje(
                asunto='Re: Nuevo buzón',
                texto='Mi respuesta al aviso',
                aviso_origen=aviso.pk,
            ),
        )
        self.assertEqual(response.status_code, 302)

        mensaje = Mensaje.objects.get()
        self.assertEqual(mensaje.aviso_origen, aviso)
        self.assertEqual(mensaje.categoria, 'pregunta')
        self.assertEqual(mensaje.autor, self.recepcion)

        self.login(self.admin)
        response = self.client.get(reverse('buzon:bandeja'))
        self.assertContains(response, 'En respuesta al aviso: Nuevo buzón')

    def test_sin_permite_respuesta_oculta_boton_y_bloquea_ruta(self):
        aviso = self.crear_aviso(
            destinatarios=[self.recepcion],
            permite_respuesta=False,
        )

        self.login(self.recepcion)
        response = self.client.get(
            reverse('buzon:aviso_detalle', args=[aviso.pk])
        )
        self.assertNotContains(response, 'Responder al administrador')
        self.assertContains(response, 'no admite respuestas')

        self.assertEqual(
            self.client.get(
                reverse('buzon:crear') + f'?aviso={aviso.pk}'
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse('buzon:crear'),
                self.datos_mensaje(aviso_origen=aviso.pk),
            ).status_code,
            403,
        )
        self.assertFalse(Mensaje.objects.exists())

    def test_usuario_ajeno_no_puede_responder(self):
        aviso = self.crear_aviso(destinatarios=[self.recepcion])

        self.login(self.prof_user)
        self.assertEqual(
            self.client.get(
                reverse('buzon:crear') + f'?aviso={aviso.pk}'
            ).status_code,
            404,
        )
        self.assertFalse(Mensaje.objects.exists())


class AvisosContadoresTests(BaseBuzonTests):
    def test_contador_suma_respuestas_y_avisos(self):
        mensaje = self.crear_mensaje(autor=self.recepcion)
        Respuesta.objects.create(
            mensaje=mensaje,
            autor=self.admin,
            texto='Respuesta del administrador.',
            no_leida_autor=True,
        )
        self.crear_aviso(destinatarios=[self.recepcion])

        ctx = self.contar(self.recepcion)
        self.assertEqual(ctx['buzon_avisos_no_leidos_count'], 1)
        self.assertEqual(ctx['buzon_respuestas_no_leidas_count'], 2)

        ctx_admin = self.contar(self.admin)
        self.assertEqual(ctx_admin['buzon_avisos_no_leidos_count'], 0)

    def test_consultas_del_contador_no_crecen_con_los_avisos(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.crear_aviso(destinatarios=[self.recepcion])
        request = RequestFactory().get('/')
        request.user = self.recepcion

        with CaptureQueriesContext(connection) as una:
            roles(request)

        for _ in range(5):
            self.crear_aviso(destinatarios=[self.recepcion])

        with CaptureQueriesContext(connection) as varias:
            roles(request)

        self.assertEqual(len(una), len(varias))


class AvisosEscapadoTests(BaseBuzonTests):
    def test_texto_del_aviso_se_escapa(self):
        aviso = self.crear_aviso(
            texto='<script>alert("xss")</script>',
            destinatarios=[self.recepcion],
        )

        self.login(self.recepcion)
        response = self.client.get(
            reverse('buzon:aviso_detalle', args=[aviso.pk])
        )

        self.assertNotContains(response, '<script>alert')
        self.assertContains(response, '&lt;script&gt;')


class AvisosDashboardTests(BaseBuzonTests):
    def test_dashboard_muestra_aviso_destacado(self):
        aviso = self.crear_aviso(
            titulo='Aviso importante del día',
            destinatarios=[self.recepcion],
        )

        self.login(self.recepcion)
        response = self.client.get(reverse('dashboard:index'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Tenés 1 aviso sin leer')
        self.assertContains(response, aviso.titulo)
        self.assertContains(
            response,
            reverse('buzon:aviso_detalle', args=[aviso.pk]),
        )

    def test_dashboard_no_muestra_aviso_al_admin(self):
        self.crear_aviso(destinatarios=[self.recepcion])

        self.login(self.admin)
        response = self.client.get(reverse('dashboard:index'))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Tenés')
