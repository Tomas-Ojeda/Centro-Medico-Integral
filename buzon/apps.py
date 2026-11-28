from django.apps import AppConfig


class BuzonConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'buzon'
    verbose_name = 'Buzón interno'

    def ready(self):
        # Conecta el borrado de capturas cuando se elimina un usuario.
        from django.contrib.auth import get_user_model
        from django.db.models.signals import pre_delete

        from .signals import borrar_capturas_de_usuario

        pre_delete.connect(
            borrar_capturas_de_usuario,
            sender=get_user_model(),
            dispatch_uid='buzon_borrar_capturas_de_usuario',
        )
