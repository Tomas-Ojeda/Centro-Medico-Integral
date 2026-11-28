import re

from django import forms

from .imaging import validar_captura
from .models import Mensaje, Respuesta

# Secuencia de 7 u 8 dígitos que podría ser un DNI.
POSIBLE_DNI_RE = re.compile(r'(?<!\d)\d{7,8}(?!\d)')

AVISO_PRIVACIDAD = (
    'No escribas datos de pacientes (nombres, DNI, historias clínicas) '
    'ni subas capturas que los muestren.'
)


class MensajeForm(forms.ModelForm):
    """Formulario para crear un mensaje del buzón."""

    confirmo_sin_datos_pacientes = forms.BooleanField(
        required=False,
        label='Confirmo que no incluye datos de pacientes',
        widget=forms.CheckboxInput(),
    )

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

    def clean(self):
        data = super().clean()
        asunto = data.get('asunto') or ''
        texto = data.get('texto') or ''
        if (
            POSIBLE_DNI_RE.search(f'{asunto}\n{texto}')
            and not data.get('confirmo_sin_datos_pacientes')
        ):
            self.add_error(
                'confirmo_sin_datos_pacientes',
                'El texto parece incluir un DNI. Marcá la confirmación para '
                'continuar, o quitá los datos de pacientes.',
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
