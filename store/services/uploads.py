import io
import uuid
import warnings

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError


MAX_IMAGE_BYTES = 8 * 1024 * 1024


def to_webp(upload):
    if not upload:
        return upload
    if upload.size > MAX_IMAGE_BYTES:
        raise ValidationError('Image files must be 8 MB or smaller.')
    extension = upload.name.rsplit('.', 1)[-1].lower() if '.' in upload.name else ''
    allowed_extensions = {'jpg': 'JPEG', 'jpeg': 'JPEG', 'png': 'PNG', 'webp': 'WEBP'}
    if extension not in allowed_extensions:
        raise ValidationError('Upload a JPEG, PNG, or WebP image with a matching file extension.')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            upload.seek(0)
            source = Image.open(upload)
            if source.format not in {'JPEG', 'PNG', 'WEBP'}:
                raise ValidationError('Upload a JPEG, PNG, or WebP image.')
            if source.format != allowed_extensions[extension]:
                raise ValidationError('The file extension does not match the image content.')
            source.verify()
            upload.seek(0)
            source = ImageOps.exif_transpose(Image.open(upload))
            source.thumbnail((2400, 2400))
            output = io.BytesIO()
            if source.mode not in ('RGB', 'RGBA'):
                source = source.convert('RGB')
            source.save(output, format='WEBP', quality=84, method=6)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValidationError('The uploaded file is not a valid image.') from exc
    return ContentFile(output.getvalue(), name=f'{uuid.uuid4().hex}.webp')
