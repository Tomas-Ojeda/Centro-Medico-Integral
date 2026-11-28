"""Validación y normalización de capturas del buzón.

Las capturas se validan por contenido con Pillow (nunca por extensión), se
reducen a 1600 px del lado mayor y se vuelven a codificar para quitar EXIF.
Solo se aceptan JPEG, PNG y WebP.
"""

import io
import os
import uuid

from PIL import Image, ImageOps, UnidentifiedImageError
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile

MAX_CAPTURA_BYTES = 5 * 1024 * 1024
MAX_CAPTURA_LADO = 1600

FORMATOS = {
    'JPEG': ('image/jpeg', '.jpg'),
    'PNG': ('image/png', '.png'),
    'WEBP': ('image/webp', '.webp'),
}


def ruta_captura(instance, filename):
    """Genera una ruta aleatoria bajo ``buzon/`` con la extensión correcta."""
    extension = os.path.splitext(filename)[1].lower()
    if extension not in ('.jpg', '.jpeg', '.png', '.webp'):
        extension = '.jpg'
    return f'buzon/{uuid.uuid4().hex}{extension}'


def _abrir_imagen(archivo):
    archivo.seek(0)
    return Image.open(archivo)


def validar_captura(archivo):
    """Valida tamaño y contenido real de una captura.

    Rechaza SVG, archivos que no sean imágenes y formatos distintos de
    JPEG/PNG/WebP. No confía en la extensión ni en el Content-Type enviado.
    """
    if getattr(archivo, 'size', 0) > MAX_CAPTURA_BYTES:
        raise ValidationError(
            'La captura supera el límite de 5 MB.'
        )

    try:
        with _abrir_imagen(archivo) as imagen:
            formato = (imagen.format or '').upper()
            if formato not in FORMATOS:
                raise ValidationError(
                    'Solo se permiten capturas JPEG, PNG o WebP.'
                )
            imagen.verify()
    except ValidationError:
        raise
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        SyntaxError,
        Image.DecompressionBombError,
    ) as exc:
        raise ValidationError(
            'El archivo no es una imagen válida o está dañado. '
            'Solo se permiten capturas JPEG, PNG o WebP.'
        ) from exc
    finally:
        try:
            archivo.seek(0)
        except (AttributeError, OSError):
            pass


def procesar_captura(archivo):
    """Devuelve una copia normalizada de la captura.

    - Aplica la orientación EXIF antes de quitarla.
    - Reduce el lado mayor a 1600 px.
    - Vuelve a codificar en el mismo formato de origen.
    - Elimina metadatos EXIF/ICC/XMP.
    """
    validar_captura(archivo)

    try:
        with _abrir_imagen(archivo) as original:
            formato = (original.format or '').upper()
            _, extension = FORMATOS[formato]
            imagen = ImageOps.exif_transpose(original)
            imagen.thumbnail(
                (MAX_CAPTURA_LADO, MAX_CAPTURA_LADO),
                Image.Resampling.LANCZOS,
            )

            for clave in ('exif', 'icc_profile', 'xmp', 'XML:com.adobe.xmp'):
                imagen.info.pop(clave, None)

            salida = io.BytesIO()
            if formato == 'JPEG':
                if imagen.mode in ('RGBA', 'LA') or (
                    imagen.mode == 'P' and 'transparency' in imagen.info
                ):
                    imagen = imagen.convert('RGBA')
                    fondo = Image.new('RGB', imagen.size, (255, 255, 255))
                    fondo.paste(imagen, mask=imagen.getchannel('A'))
                    imagen = fondo
                elif imagen.mode != 'RGB':
                    imagen = imagen.convert('RGB')
                imagen.save(
                    salida,
                    format='JPEG',
                    quality=85,
                    optimize=True,
                )
            elif formato == 'PNG':
                if imagen.mode not in ('RGB', 'RGBA', 'L', 'LA'):
                    imagen = imagen.convert('RGBA')
                imagen.save(salida, format='PNG', optimize=True)
            else:
                if imagen.mode not in ('RGB', 'RGBA'):
                    if imagen.mode in ('LA', 'P') and (
                        'transparency' in imagen.info or imagen.mode == 'LA'
                    ):
                        imagen = imagen.convert('RGBA')
                    else:
                        imagen = imagen.convert('RGB')
                imagen.save(salida, format='WEBP', quality=85, method=6)

        salida.seek(0)
        return ContentFile(
            salida.read(),
            name=f'{uuid.uuid4().hex}{extension}',
        )
    except ValidationError:
        raise
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        SyntaxError,
        Image.DecompressionBombError,
    ) as exc:
        raise ValidationError(
            'No se pudo procesar la captura.'
        ) from exc
    finally:
        try:
            archivo.seek(0)
        except (AttributeError, OSError):
            pass


def content_type_captura(archivo):
    """Devuelve el Content-Type real de la captura, o None si no es válida."""
    try:
        with _abrir_imagen(archivo) as imagen:
            formato = (imagen.format or '').upper()
        return FORMATOS.get(formato, (None, None))[0]
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        SyntaxError,
        Image.DecompressionBombError,
    ):
        return None
    finally:
        try:
            archivo.seek(0)
        except (AttributeError, OSError):
            pass
