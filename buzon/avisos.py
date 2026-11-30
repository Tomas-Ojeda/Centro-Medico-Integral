"""Utilidades para los avisos del Administrador."""

from django.contrib.auth import get_user_model
from django.utils import timezone

from consultorio_salto.permisos import GRUPO_PROFESIONAL, GRUPO_RECEPCION

from .models import Alcance, DestinatarioAviso

PLANTILLA_BIENVENIDA_TITULO = 'Nuevo: Buzón de sugerencias y consultas'


def rol_mostrado(usuario):
    """Rol visible usando los grupos ya precargados cuando sea posible."""
    if usuario.is_superuser:
        return 'Administrador'
    nombres = {grupo.name for grupo in usuario.groups.all()}
    if GRUPO_RECEPCION in nombres:
        return 'Recepción'
    if GRUPO_PROFESIONAL in nombres:
        return 'Profesional'
    return 'Sin rol'


PLANTILLA_BIENVENIDA_TEXTO = """Ya está disponible el Buzón dentro de la página (en el menú lateral, ícono de bandeja). Sirve para:
- Contar una sugerencia para mejorar el sistema.
- Hacer una pregunta cuando algo no se entienda.
- Avisar si algo no funciona (podés adjuntar una captura).

Cómo usarlo:
1) Entrá a Buzón y tocá "Nuevo mensaje".
2) Elegí la categoría, escribí un asunto corto y contá lo que necesitás.
3) Te respondo ahí mismo; vas a ver un número en el menú cuando haya respuestas nuevas.

Cualquier idea sirve: lo que más se repita lo vamos sumando al sistema. ¡Gracias!"""


def usuarios_elegibles():
    """Usuarios activos con rol que pueden recibir avisos.

    Se excluyen superusuarios (Administración) y usuarios sin rol.
    """
    return (
        get_user_model().objects.filter(
            is_active=True,
            is_superuser=False,
            groups__name__in=[GRUPO_RECEPCION, GRUPO_PROFESIONAL],
        )
        .select_related('profesional')
        .prefetch_related('groups')
        .distinct()
        .order_by('username')
    )


def destinatarios_para_alcance(alcance, personas=None, excluir=None):
    """Calcula los usuarios que recibirán un aviso según el alcance.

    ``personas`` se usa solo cuando ``alcance`` es ``usuarios``. Los
    destinatarios se fijan al enviar y no se recalculan después.
    """
    qs = usuarios_elegibles()
    if excluir is not None:
        qs = qs.exclude(pk=excluir.pk)

    if alcance == Alcance.RECEPCION:
        qs = qs.filter(groups__name=GRUPO_RECEPCION)
    elif alcance == Alcance.PROFESIONALES:
        qs = (
            qs.filter(groups__name=GRUPO_PROFESIONAL)
            .exclude(groups__name=GRUPO_RECEPCION)
        )
    elif alcance == Alcance.USUARIOS:
        ids = [persona.pk for persona in (personas or [])]
        qs = qs.filter(pk__in=ids)

    return list(qs.distinct())


def avisos_visibles_para(usuario):
    """Avisos recibidos por ``usuario`` que todavía puede ver."""
    return (
        DestinatarioAviso.objects.filter(
            usuario=usuario,
            aviso__archivado=False,
        )
        .exclude(aviso__vence_el__lt=timezone.localdate())
        .select_related('aviso')
    )
