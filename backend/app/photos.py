from io import BytesIO

from PIL import Image, ImageOps

from .limits import MAX_PHOTO

def prepare_photo(data: bytes) -> bytes:
    """Identify, bound and fully decode before forwarding only freshly encoded pixels."""
    try:
        with Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as image:
            if max(image.size) > 1600 or getattr(image, "is_animated", False):
                raise ValueError("invalid dimensions or animation")
            image.verify()
        with Image.open(BytesIO(data)) as image:
            pixels = ImageOps.exif_transpose(image).convert("RGB")
            pixels.info.clear()
            for quality in (85, 70, 55):
                output = BytesIO()
                pixels.save(output, "JPEG", quality=quality)
                if output.tell() <= MAX_PHOTO:
                    return output.getvalue()
            raise ValueError("normalized photo too large")
    except (Image.DecompressionBombError, SyntaxError, EOFError) as exc:
        raise ValueError("invalid image") from exc
