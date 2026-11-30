from django import forms
from django.contrib.auth import get_user_model

from .avisos import rol_mostrado
from .imaging import validar_captura
from .models import Alcance, Aviso, Mensaje, Respuesta

AVISO_PRIVACIDAD = (
    'No escribas datos de pacientes (nombres, DNI, historias clínicas) '
    'ni subas capturas que los muestren.'
)


class PersonaMultipleChoiceField(forms.ModelMultipleChoiceField):
    """Selector de personas con usuario, rol y profesional vinculado."""

    def label_from_instance(self, obj):
        nombre = obj.get_full_name().strip() or obj.username
        partes = [f'{nombre} ({obj.username})', rol_mostrado(obj)]
        profesional = getattr(obj, 'profesional', None)
        if profesional:
            partes.append(profesional.nombre_completo)
        return ' — '.join(partes)


class MensajeForm(forms.ModelForm):
    """Formulario para crear un mensaje del buzón."""

    class Meta:
        model = Mensaje
        fields = ['categoria', 'asunto', 'texto', 'captura']
        widgets = {
            'asunto': forms.TextInput(
                attrs={
                    'maxlength': 120,
                    'placeholder': 'Resumí el tema en una línea',
                }
            ),
            'texto': forms.Textarea(
                attrs={
                    'rows': 7,
                    'maxlength': 4000,
                    'placeholder': (
                        'Contá tu sugerencia, pregunta o problema. '
                        'No incluyas datos de pacientes.'
                    ),
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['captura'].validators.append(validar_captura)
        self.fields['captura'].help_text = (
            'Opcional. JPEG, PNG o WebP, hasta 5 MB. '
            'Se reduce a 1600 px y se eliminan los metadatos.'
        )
        self.fields['texto'].help_text = 'Máximo 4000 caracteres.'


class AvisoForm(forms.ModelForm):
    """Formulario de Administración para enviar un aviso."""

    personas = PersonaMultipleChoiceField(
        queryset=get_user_model().objects.none(),
        required=False,
        label='Personas específicas',
        widget=forms.CheckboxSelectMultiple,
    )
    field_order = [
        'titulo',
        'texto',
        'importancia',
        'permite_respuesta',
        'vence_el',
        'alcance',
        'personas',
    ]

    class Meta:
        model = Aviso
        fields = [
            'titulo',
            'texto',
            'importancia',
            'permite_respuesta',
            'vence_el',
            'alcance',
        ]
        widgets = {
            'titulo': forms.TextInput(
                attrs={
                    'maxlength': 120,
                    'placeholder': 'Ej.: Nuevo: Buzón de sugerencias',
                }
            ),
            'texto': forms.Textarea(
                attrs={
                    'rows': 10,
                    'maxlength': 4000,
                    'placeholder': (
                        'Escribí el aviso. Podés usar saltos de línea.'
                    ),
                }
            ),
            'vence_el': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, usuarios=None, **kwargs):
        super().__init__(*args, **kwargs)
        if usuarios is not None:
            self.fields['personas'].queryset = usuarios
        self.fields['texto'].help_text = 'Máximo 4000 caracteres.'
        self.fields['vence_el'].help_text = (
            'Opcional. Después de esa fecha el aviso deja de mostrarse.'
        )
        self.fields['alcance'].help_text = (
            'El alcance es informativo; los destinatarios se fijan al enviar.'
        )

    def clean(self):
        data = super().clean()
        if (
            data.get('alcance') == Alcance.USUARIOS
            and not data.get('personas')
        ):
            self.add_error(
                'personas',
                'Elegí al menos una persona para enviar el aviso.',
            )
        return data


class RespuestaForm(forms.ModelForm):
    class Meta:
        model = Respuesta
        fields = ['texto']
        widgets = {
            'texto': forms.Textarea(
                attrs={
                    'rows': 4,
                    'maxlength': 4000,
                    'placeholder': 'Escribí tu respuesta...',
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['texto'].help_text = 'Máximo 4000 caracteres.'
