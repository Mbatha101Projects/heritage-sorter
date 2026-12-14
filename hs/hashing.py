"""Fingerprints for finding copies.
  sha256     - the exact same file
  pixel_hash - the same picture saved again (different name/metadata, same pixels)
  dhash      - a near-identical picture (resized, recompressed, re-scanned); compared by distance
No extra packages needed (Pillow only)."""
import hashlib

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".gif", ".webp", ".heic", ".heif"}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def image_hashes(path):
    """Return (pixel_hash, dhash_hex) or (None, None) if it isn't a readable image."""
    try:
        from PIL import Image, ImageOps
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im)
            rgb = im.convert("RGB")
            pixel = hashlib.sha256(rgb.tobytes() + str(rgb.size).encode()).hexdigest()
            small = rgb.convert("L").resize((9, 8))
            px = list(small.getdata())
            bits = 0
            for row in range(8):
                for col in range(8):
                    bits = (bits << 1) | (1 if px[row * 9 + col] > px[row * 9 + col + 1] else 0)
            return pixel, f"{bits:016x}"
    except Exception:
        return None, None


def distance(h1, h2):
    """Number of differing bits between two dhashes (0 = identical)."""
    return bin(int(h1, 16) ^ int(h2, 16)).count("1")
