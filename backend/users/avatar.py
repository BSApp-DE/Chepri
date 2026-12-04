"""Hardened avatar processing: content-sniffed, size/pixel-limited, re-encoded, metadata-free."""
import io
import uuid

from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_AVATAR_BYTES = 2 * 1024 * 1024
MAX_DIMENSION = 4096
AVATAR_SIZE = 256
ALLOWED_FORMATS = {'JPEG', 'PNG', 'WEBP'}  # no SVG, no GIF

# Decompression-bomb guard: Pillow warns/errors above this pixel count
Image.MAX_IMAGE_PIXELS = MAX_DIMENSION * MAX_DIMENSION


class AvatarError(ValueError):
    pass


def process_avatar(upload) -> ContentFile:
    """Validate an uploaded file and return a re-encoded 256x256 WebP with a random name."""
    return process_image(upload, max_bytes=MAX_AVATAR_BYTES, size=AVATAR_SIZE, crop=True)


def process_image(upload, *, max_bytes: int, size: int, crop: bool) -> ContentFile:
    """Shared secure image pipeline (avatars, app logos): sniffed, limited, re-encoded WebP.

    ``crop=True`` center-crops to ``size``x``size``; otherwise the image is scaled down to fit.
    """
    too_large = f'Image too large (max {max_bytes // (1024 * 1024)} MB)'
    if upload.size is not None and upload.size > max_bytes:
        raise AvatarError(too_large)
    # Read at most limit+1 bytes: never trust the declared size alone
    data = upload.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise AvatarError(too_large)

    try:
        with Image.open(io.BytesIO(data)) as probe:
            fmt = probe.format
            width, height = probe.size
            if fmt not in ALLOWED_FORMATS:
                raise AvatarError('Unsupported image type (JPEG, PNG or WebP only)')
            if width > MAX_DIMENSION or height > MAX_DIMENSION:
                raise AvatarError('Image dimensions too large (max 4096x4096)')
            probe.verify()
        # verify() invalidates the image: reopen to actually decode
        with Image.open(io.BytesIO(data)) as img:
            if getattr(img, 'is_animated', False):
                raise AvatarError('Animated images are not supported')
            img = ImageOps.exif_transpose(img)
            img = img.convert('RGBA')
            if crop:
                img = ImageOps.fit(img, (size, size), Image.LANCZOS)
            else:
                img.thumbnail((size, size), Image.LANCZOS)
    except AvatarError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError):
        raise AvatarError('Invalid image file')

    out = io.BytesIO()
    # Fresh image, saved without exif/icc/xmp → no metadata survives
    img.save(out, format='WEBP', quality=85, method=6, exif=b'', icc_profile=None)
    return ContentFile(out.getvalue(), name=f'{uuid.uuid4().hex}.webp')
