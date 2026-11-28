import os
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import DetailView, ListView

from auditoria.mixins import AuditoriaMixin
from consultorio_salto.permisos import (
    GRUPO_PROFESIONAL,
    GRUPO_RECEPCION,
    RecepcionOProfesionalMixin,
    es_admin,
)

from .forms import AVISO_PRIVACIDAD, MensajeForm, RespuestaForm
from .imaging import content_type_captura
from .models import Categoria, Estado, Mensaje, Respuesta
from .notifications import notificar_nuevo_mensaje

LIMITE_MENSAJES_POR_HORA = 10


class SoloAdminBuzonMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Permite el acceso solo al superusuario (Administrador)."""

    def test_func(self):
        return self.request.user.is_authenticated and es_admin(self.request.user)

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            raise PermissionDenied(
                'Esta sección es solo para administradores.'
            )
        return super().handle_no_permission()


class BuzonListView(RecepcionOProfesionalMixin, LoginRequiredMixin, ListView):
    """Lista de mensajes propios para Recepción y Profesionales."""

    model = Mensaje
    template_name = 'buzon/lista.html'
    context_object_name = 'mensajes'

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and es_admin(request.user):
            return redirect('buzon:bandeja')
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return (
            Mensaje.objects.filter(autor=self.request.user)
            .annotate(
                respuestas_nuevas=Count(
                    'respuestas',
                    filter=Q(respuestas__no_leida_autor=True),
                )
            )
            .order_by('-actualizado')
        )


class MensajeCreateView(
    RecepcionOProfesionalMixin,
    LoginRequiredMixin,
    AuditoriaMixin,
    View,
):
    """Crea un mensaje nuevo. Recepción y Profesionales pueden usarlo."""

    template_name = 'buzon/formulario.html'
    accion = 'crear'
    modelo = 'MensajeBuzon'

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and es_admin(request.user):
            return redirect('buzon:bandeja')
        return super().dispatch(request, *args, **kwargs)

    def _contexto(self, form):
        return {
            'form': form,
            'aviso_privacidad': AVISO_PRIVACIDAD,
            'limite_mensajes': LIMITE_MENSAJES_POR_HORA,
        }

    def _limite_alcanzado(self, request):
        desde = timezone.now() - timedelta(hours=1)
        return Mensaje.objects.filter(
            autor=request.user,
            creado__gte=desde,
        ).count() >= LIMITE_MENSAJES_POR_HORA

    def get(self, request):
        return render(
            request,
            self.template_name,
            self._contexto(MensajeForm()),
        )

    def post(self, request):
        form = MensajeForm(request.POST, request.FILES)

        if self._limite_alcanzado(request):
            form.add_error(
                None,
                f'Alcanzaste el límite de {LIMITE_MENSAJES_POR_HORA} '
                'mensajes por hora. Esperá un rato antes de enviar otro.',
            )
            return render(
                request,
                self.template_name,
                self._contexto(form),
            )

        if not form.is_valid():
            return render(
                request,
                self.template_name,
                self._contexto(form),
            )

        with transaction.atomic():
            mensaje = form.save(commit=False)
            mensaje.autor = request.user
            mensaje.estado = Estado.NUEVA
            mensaje.no_leido_admin = True
            mensaje.save()
            self.registrar_acceso(
                request,
                mensaje,
                accion='crear',
                detalle=f'Mensaje {mensaje.numero} creado.',
            )

        url_detalle = request.build_absolute_uri(
            reverse('buzon:bandeja_detalle', args=[mensaje.pk])
        )
        notificar_nuevo_mensaje(mensaje, url_detalle)

        messages.success(
            request,
            'Mensaje enviado. Administración lo va a revisar.',
        )
        return redirect('buzon:detalle', pk=mensaje.pk)


class MensajeDetailView(
    RecepcionOProfesionalMixin,
    LoginRequiredMixin,
    AuditoriaMixin,
    DetailView,
):
    """Hilo de un mensaje. Solo el autor o el Admin pueden abrirlo."""

    model = Mensaje
    template_name = 'buzon/detalle.html'
    context_object_name = 'mensaje'
    accion = 'ver'
    modelo = 'MensajeBuzon'

    def get_queryset(self):
        qs = Mensaje.objects.select_related('autor').prefetch_related(
            'autor__groups',
            'respuestas__autor',
            'respuestas__autor__groups',
        )
        if not es_admin(self.request.user):
            qs = qs.filter(autor=self.request.user)
        return qs

    def _marcar_leido(self, request):
        if es_admin(request.user):
            if self.object.no_leido_admin:
                Mensaje.objects.filter(
                    pk=self.object.pk,
                    no_leido_admin=True,
                ).update(no_leido_admin=False)
                self.object.no_leido_admin = False
        else:
            Respuesta.objects.filter(
                mensaje=self.object,
                no_leida_autor=True,
            ).update(no_leida_autor=False)

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        self._marcar_leido(request)
        self.registrar_acceso(
            request,
            self.object,
            accion='ver',
            detalle=f'Consulta del mensaje {self.object.numero}.',
        )
        context = self.get_context_data(object=self.object)
        return self.render_to_response(context)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['respuesta_form'] = RespuestaForm()
        ctx['estados'] = Estado.choices
        ctx['puede_responder'] = self.object.estado != Estado.DESCARTADA
        ctx['es_bandeja'] = es_admin(self.request.user)
        return ctx


class BandejaDetailView(SoloAdminBuzonMixin, MensajeDetailView):
    """Detalle del mensaje desde la bandeja del Administrador."""

    template_name = 'buzon/bandeja_detalle.html'


class RespuestaCreateView(
    RecepcionOProfesionalMixin,
    LoginRequiredMixin,
    AuditoriaMixin,
    View,
):
    """Agrega una respuesta al hilo. Autor y Admin pueden responder."""

    accion = 'crear'
    modelo = 'RespuestaBuzon'

    def _get_mensaje(self, request):
        qs = Mensaje.objects.select_related('autor')
        if not es_admin(request.user):
            qs = qs.filter(autor=request.user)
        return get_object_or_404(qs, pk=self.kwargs['pk'])

    def _url_detalle(self, request, mensaje):
        if es_admin(request.user):
            return reverse('buzon:bandeja_detalle', args=[mensaje.pk])
        return reverse('buzon:detalle', args=[mensaje.pk])

    def post(self, request, pk):
        mensaje = self._get_mensaje(request)

        if mensaje.estado == Estado.DESCARTADA:
            messages.error(
                request,
                'El mensaje está descartado y no admite respuestas.',
            )
            return redirect(self._url_detalle(request, mensaje))

        form = RespuestaForm(request.POST)
        if not form.is_valid():
            errores = form.errors.get('texto') or ['La respuesta no es válida.']
            messages.error(request, ' '.join(errores))
            return redirect(self._url_detalle(request, mensaje))

        es_admin_actual = es_admin(request.user)
        with transaction.atomic():
            respuesta = form.save(commit=False)
            respuesta.mensaje = mensaje
            respuesta.autor = request.user
            respuesta.no_leida_autor = (
                es_admin_actual and mensaje.autor_id != request.user.pk
            )
            respuesta.save()

            mensaje.actualizado = timezone.now()
            campos = ['actualizado']
            if not es_admin_actual:
                mensaje.no_leido_admin = True
                campos.append('no_leido_admin')
            mensaje.save(update_fields=campos)

            self.registrar_acceso(
                request,
                respuesta,
                accion='crear',
                detalle=f'Respuesta al mensaje {mensaje.numero}.',
            )

        messages.success(request, 'Respuesta enviada.')
        return redirect(self._url_detalle(request, mensaje))


class BandejaListView(SoloAdminBuzonMixin, ListView):
    """Bandeja de entrada con todos los mensajes. Solo Administrador."""

    model = Mensaje
    template_name = 'buzon/bandeja.html'
    context_object_name = 'mensajes'

    def get_queryset(self):
        qs = (
            Mensaje.objects.select_related('autor')
            .prefetch_related('autor__groups')
            .annotate(total_respuestas=Count('respuestas', distinct=True))
            .order_by('-actualizado')
        )

        estado = self.request.GET.get('estado', '')
        if estado in Estado.values:
            qs = qs.filter(estado=estado)

        categoria = self.request.GET.get('categoria', '')
        if categoria in Categoria.values:
            qs = qs.filter(categoria=categoria)

        rol = self.request.GET.get('rol', '')
        if rol == 'recepcion':
            qs = qs.filter(
                autor__is_superuser=False,
                autor__groups__name=GRUPO_RECEPCION,
            )
        elif rol == 'profesional':
            qs = (
                qs.filter(
                    autor__is_superuser=False,
                    autor__groups__name=GRUPO_PROFESIONAL,
                )
                .exclude(autor__groups__name=GRUPO_RECEPCION)
            )
        elif rol == 'admin':
            qs = qs.filter(autor__is_superuser=True)
        elif rol == 'sin_rol':
            qs = (
                qs.filter(autor__is_superuser=False)
                .exclude(
                    autor__groups__name__in=[
                        GRUPO_RECEPCION,
                        GRUPO_PROFESIONAL,
                    ]
                )
            )

        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(asunto__icontains=q) | Q(texto__icontains=q)
            )

        return qs.distinct()

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['estados'] = Estado.choices
        ctx['categorias'] = Categoria.choices
        ctx['roles_filtro'] = [
            ('', 'Todos los roles'),
            ('recepcion', 'Recepción'),
            ('profesional', 'Profesional'),
            ('admin', 'Administrador'),
            ('sin_rol', 'Sin rol'),
        ]
        ctx['estado_filtro'] = self.request.GET.get('estado', '')
        ctx['categoria_filtro'] = self.request.GET.get('categoria', '')
        ctx['rol_filtro'] = self.request.GET.get('rol', '')
        ctx['q'] = self.request.GET.get('q', '').strip()
        ctx['total_mensajes'] = len(self.object_list)
        return ctx


class EstadoUpdateView(SoloAdminBuzonMixin, AuditoriaMixin, View):
    """Cambia el estado de un mensaje. Solo Administrador."""

    accion = 'editar'
    modelo = 'MensajeBuzon'

    def post(self, request, pk):
        mensaje = get_object_or_404(Mensaje, pk=pk)
        nuevo_estado = request.POST.get('estado', '')

        if nuevo_estado not in Estado.values:
            messages.error(request, 'El estado seleccionado no es válido.')
            return redirect('buzon:bandeja_detalle', pk=mensaje.pk)

        anterior = mensaje.get_estado_display()
        if mensaje.estado != nuevo_estado:
            with transaction.atomic():
                mensaje.estado = nuevo_estado
                mensaje.save(update_fields=['estado', 'actualizado'])
                self.registrar_acceso(
                    request,
                    mensaje,
                    accion='editar',
                    detalle=(
                        f'Estado del mensaje {mensaje.numero}: '
                        f'{anterior} → {mensaje.get_estado_display()}.'
                    ),
                )
            messages.success(request, 'Estado actualizado.')
        else:
            messages.info(request, 'El mensaje ya tenía ese estado.')

        return redirect('buzon:bandeja_detalle', pk=mensaje.pk)


class MensajeDeleteView(SoloAdminBuzonMixin, AuditoriaMixin, View):
    """Elimina un mensaje y su captura. Solo Administrador."""

    accion = 'borrar'
    modelo = 'MensajeBuzon'

    def post(self, request, pk):
        mensaje = get_object_or_404(Mensaje, pk=pk)
        numero = mensaje.numero

        with transaction.atomic():
            self.registrar_acceso(
                request,
                mensaje,
                accion='borrar',
                detalle=f'Mensaje {numero} eliminado.',
            )
            mensaje.delete()

        messages.success(request, 'Mensaje eliminado.')
        return redirect('buzon:bandeja')


class CapturaDeleteView(SoloAdminBuzonMixin, AuditoriaMixin, View):
    """Elimina la captura de un mensaje y su archivo. Solo Administrador."""

    accion = 'borrar'
    modelo = 'MensajeBuzon'

    def post(self, request, pk):
        mensaje = get_object_or_404(Mensaje, pk=pk)

        if not mensaje.captura:
            messages.warning(request, 'El mensaje no tiene captura.')
            return redirect('buzon:bandeja_detalle', pk=mensaje.pk)

        with transaction.atomic():
            self.registrar_acceso(
                request,
                mensaje,
                accion='borrar',
                detalle=f'Captura del mensaje {mensaje.numero} eliminada.',
            )
            mensaje.captura.delete(save=False)
            mensaje.captura = ''
            mensaje.save(update_fields=['captura'])

        messages.success(request, 'Captura eliminada.')
        return redirect('buzon:bandeja_detalle', pk=mensaje.pk)


class CapturaView(
    RecepcionOProfesionalMixin,
    LoginRequiredMixin,
    AuditoriaMixin,
    View,
):
    """Sirve una captura solo al autor del mensaje o al Administrador."""

    accion = 'ver'
    modelo = 'MensajeBuzon'

    def get(self, request, pk):
        qs = Mensaje.objects.select_related('autor')
        if not es_admin(request.user):
            qs = qs.filter(autor=request.user)
        mensaje = get_object_or_404(qs, pk=pk)

        if not mensaje.captura:
            raise Http404('El mensaje no tiene captura.')

        try:
            archivo = mensaje.captura.open('rb')
        except (FileNotFoundError, OSError):
            raise Http404('La captura no existe en el servidor.')

        content_type = content_type_captura(archivo)
        if content_type is None:
            archivo.close()
            raise Http404('La captura no es una imagen válida.')

        self.registrar_acceso(
            request,
            mensaje,
            accion='ver',
            detalle=f'Captura del mensaje {mensaje.numero} consultada.',
        )

        response = FileResponse(
            archivo,
            content_type=content_type,
            as_attachment=False,
            filename=os.path.basename(mensaje.captura.name),
        )
        response['X-Content-Type-Options'] = 'nosniff'
        response['Cache-Control'] = 'private, no-store'
        return response
