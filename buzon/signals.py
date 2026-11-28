from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import Mensaje


@receiver(post_delete, sender=Mensaje)
def borrar_captura_de_mensaje(sender, instance, **kwargs):
    """Borra el archivo de la captura cuando se elimina el mensaje."""
    if instance.captura:
        instance.captura.delete(save=False)


def borrar_capturas_de_usuario(sender, instance, **kwargs):
    """Borra las capturas de los mensajes de un usuario que se elimina.

    Los mensajes se conservan con ``autor=None`` (SET_NULL); solo se elimina
    el archivo para no dejar huérfanos en el disco.
    """
    mensajes = Mensaje.objects.filter(autor=instance).exclude(captura='')
    for mensaje in mensajes:
        if mensaje.captura:
            mensaje.captura.delete(save=False)
            Mensaje.objects.filter(pk=mensaje.pk).update(captura='')
