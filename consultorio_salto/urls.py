from django.contrib import admin
from django.urls import path, include
from django.shortcuts import redirect

handler400 = 'consultorio_salto.views.error_400'
handler403 = 'consultorio_salto.views.error_403'
handler404 = 'consultorio_salto.views.error_404'
handler500 = 'consultorio_salto.views.error_500'

urlpatterns = [
    path('', lambda req: redirect('dashboard:index'), name='home'),
    path('admin/', admin.site.urls),
    path('accounts/', include('django.contrib.auth.urls')),
    path('dashboard/', include('dashboard.urls', namespace='dashboard')),
    path('pacientes/', include('pacientes.urls', namespace='pacientes')),
    path('profesionales/', include('profesionales.urls', namespace='profesionales')),
    path('turnos/', include('turnos.urls', namespace='turnos')),
    path('derivaciones/', include('derivaciones.urls', namespace='derivaciones')),
    path('historias/', include('historias.urls', namespace='historias')),
    path('auditoria/', include('auditoria.urls', namespace='auditoria')),
    path('preferencias/', include('preferencias.urls', namespace='preferencias')),
    path('admin-tools/', include('admin_tools.urls', namespace='admin_tools')),
    path('buzon/', include('buzon.urls', namespace='buzon')),
]
