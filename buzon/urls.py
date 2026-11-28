from django.urls import path

from . import views

app_name = 'buzon'

urlpatterns = [
    path('', views.BuzonListView.as_view(), name='lista'),
    path('nuevo/', views.MensajeCreateView.as_view(), name='crear'),
    path('bandeja/', views.BandejaListView.as_view(), name='bandeja'),
    path(
        'bandeja/<int:pk>/',
        views.BandejaDetailView.as_view(),
        name='bandeja_detalle',
    ),
    path(
        'bandeja/<int:pk>/estado/',
        views.EstadoUpdateView.as_view(),
        name='estado',
    ),
    path(
        'bandeja/<int:pk>/eliminar/',
        views.MensajeDeleteView.as_view(),
        name='eliminar',
    ),
    path(
        'bandeja/<int:pk>/captura/eliminar/',
        views.CapturaDeleteView.as_view(),
        name='eliminar_captura',
    ),
    path('<int:pk>/', views.MensajeDetailView.as_view(), name='detalle'),
    path(
        '<int:pk>/responder/',
        views.RespuestaCreateView.as_view(),
        name='responder',
    ),
    path('<int:pk>/captura/', views.CapturaView.as_view(), name='captura'),
]
