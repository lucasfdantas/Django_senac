from io import BytesIO
from pathlib import Path
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageOps


FORMATOS = {'jpg': 'JPEG', 'jpeg': 'JPEG', 'png': 'PNG', 'webp': 'WEBP'}
LIMITE_BYTES = 4 * 1024 * 1024
LIMITE_PIXELS = 8_000_000


def caminho_imagem(instance, filename):
    return f'produtos/{uuid4().hex}{Path(filename).suffix.lower()}'


def preparar_imagem(arquivo):
    extensao = Path(arquivo.name).suffix.lower().lstrip('.')
    formato = FORMATOS.get(extensao)
    if not formato or arquivo.size > LIMITE_BYTES:
        raise ValidationError('Envie uma imagem JPEG, PNG ou WebP de até 4 MiB.')
    try:
        with Image.open(arquivo, formats=[formato]) as origem:
            if origem.width * origem.height > LIMITE_PIXELS or getattr(origem, 'is_animated', False):
                raise ValidationError('Use uma imagem estática de até 8 milhões de pixels.')
            # Decodifica os pixels e descarta EXIF, comentários e conteúdo anexado ao arquivo.
            imagem = ImageOps.exif_transpose(origem).convert('RGB' if formato == 'JPEG' else 'RGBA')
            imagem.info.clear()
            destino = BytesIO()
            imagem.save(destino, format=formato)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ValidationError('Imagem inválida ou incompatível com a extensão.') from None
    if destino.tell() > LIMITE_BYTES:
        raise ValidationError('A imagem processada ultrapassa o limite de 4 MiB.')
    return SimpleUploadedFile(f'imagem.{extensao}', destino.getvalue(), content_type=Image.MIME[formato])
