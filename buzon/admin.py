from django.contrib import admin

from .models import Mensaje, Respuesta


class RespuestaInline(admin.TabularInline):
    model = Respuesta
    extra = 0
    readonly_fields = ['creado']
    fields = ['autor', 'texto', 'no_leida_autor', 'creado']


@admin.register(Mensaje)
class MensajeAdmin(admin.ModelAdmin):
    list_display = [
        'numero_visible', 'asunto', 'categoria', 'autor', 'estado',
        'no_leido_admin', 'actualizado',
    ]
    list_filter = ['estado', 'categoria', 'no_leido_admin', 'creado']
    list_select_related = ['autor']
    search_fields = ['asunto', 'texto', 'autor__username']
    readonly_fields = ['creado', 'actualizado']
    date_hierarchy = 'creado'
    inlines = [RespuestaInline]

    @admin.display(description='Número')
    def numero_visible(self, obj):
        return obj.numero
