"""Photos as the benchmark keeps them: upright JPEG, at most 2048 px on the long side, no metadata.

Stripping metadata matters because the repository is public: phone photos carry GPS position and
device data in EXIF."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

register_heif_opener()

MAX_SIDE = 2048
QUALITY = 88
SOURCE_SUFFIXES = (".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp")


def normalize(source: Path, target: Path) -> None:
    """Write source as a clean JPEG to target (which may be the same path)."""
    with Image.open(source) as image:
        upright = ImageOps.exif_transpose(image).convert("RGB")
    upright.thumbnail((MAX_SIDE, MAX_SIDE))
    # A fresh image carries no EXIF, XMP or ICC data from the original.
    clean = Image.new("RGB", upright.size)
    clean.paste(upright)
    clean.save(target, "JPEG", quality=QUALITY, optimize=True)


def has_metadata(path: Path) -> bool:
    with Image.open(path) as image:
        return bool(image.getexif()) or any(key in image.info for key in ("exif", "xmp", "XML:com.adobe.xmp"))


def normalize_folder(folder: Path) -> list[str]:
    """Turn every photo in a meal folder into photo-<n>.jpg; returns the names in order.

    Photos are ordered by file name, so name them in the order they should be shown."""
    sources = sorted(path for path in folder.iterdir() if path.suffix.lower() in SOURCE_SUFFIXES)
    already = [path for path in sources if path.name.startswith("photo-") and path.suffix == ".jpg"]
    if already and len(already) == len(sources) and not any(has_metadata(path) for path in already):
        return [path.name for path in already]
    names = []
    staged = []
    for index, source in enumerate(sources, start=1):
        temporary = folder / f".photo-{index}.tmp.jpg"
        normalize(source, temporary)
        staged.append((source, temporary, folder / f"photo-{index}.jpg"))
    for source, _, _ in staged:
        source.unlink()
    for _, temporary, target in staged:
        temporary.rename(target)
        names.append(target.name)
    return names
