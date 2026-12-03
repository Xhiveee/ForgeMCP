import io
import string
from pathlib import Path

from PIL import Image

MAX_REGION = 64
MAX_SVG_SIDE = 4096
SYMBOLS = string.ascii_uppercase + string.ascii_lowercase + string.digits


def _resolve(root, path, must_exist):
    target = (root / path).resolve()
    if root != target and root not in target.parents:
        raise ValueError(f"path escapes project_dir: {path}")
    if must_exist and not target.is_file():
        raise ValueError(f"file not found: {path}")
    return target


def _load(root, path):
    try:
        with Image.open(_resolve(root, path, True)) as image:
            return image.convert("RGBA")
    except OSError as exc:
        raise ValueError(f"cannot read image {path}: {exc}") from exc


def _hex(pixel):
    return "#%02X%02X%02X" % pixel[:3] if pixel[3] == 255 else "#%02X%02X%02X%02X" % pixel


def _is_power_of_two(value):
    return value > 0 and value & (value - 1) == 0


def _edge_diff(first, second):
    return sum(a != b for a, b in zip(first, second))


def image_info(root, path):
    image = _load(root, path)
    width, height = image.size
    pixels = list(image.getdata())
    opaque = [p for p in pixels if p[3] == 255]
    semi = sum(1 for p in pixels if 0 < p[3] < 255)
    colors = {}
    for pixel in pixels:
        if pixel[3]:
            colors[pixel] = colors.get(pixel, 0) + 1
    palette = [{"color": _hex(c), "count": n} for c, n in sorted(colors.items(), key=lambda i: -i[1])[:32]]
    rows = [pixels[y * width:(y + 1) * width] for y in range(height)]
    columns = [[rows[y][x] for y in range(height)] for x in range(width)]
    return {
        "ok": True,
        "path": path,
        "width": width,
        "height": height,
        "power_of_two": _is_power_of_two(width) and _is_power_of_two(height),
        "square": width == height,
        "opaque_pixels": len(opaque),
        "semi_transparent_pixels": semi,
        "transparent_pixels": len(pixels) - len(opaque) - semi,
        "bounding_box": image.getchannel("A").getbbox(),
        "unique_colors": len(colors),
        "palette": palette,
        "tile_edge_mismatch": {
            "left_right": _edge_diff(columns[0], columns[-1]),
            "top_bottom": _edge_diff(rows[0], rows[-1]),
        },
        "coordinates": "origin top-left, x grows right, y grows down; bounding_box is [left, top, right_exclusive, bottom_exclusive]",
    }


def image_pixels(root, path, x, y, width, height):
    image = _load(root, path)
    if width < 1 or height < 1 or width > MAX_REGION or height > MAX_REGION:
        raise ValueError(f"region must be 1..{MAX_REGION} pixels per side")
    if x < 0 or y < 0 or x + width > image.width or y + height > image.height:
        raise ValueError(f"region exceeds image size {image.width}x{image.height}")
    symbols = {}
    rows = []
    for row in range(y, y + height):
        line = []
        for col in range(x, x + width):
            pixel = image.getpixel((col, row))
            if pixel[3] == 0:
                line.append(".")
                continue
            if pixel not in symbols:
                if len(symbols) == len(SYMBOLS):
                    raise ValueError(f"more than {len(SYMBOLS)} colors in region, request a smaller region")
                symbols[pixel] = SYMBOLS[len(symbols)]
            line.append(symbols[pixel])
        rows.append("".join(line))
    ruler = "".join(str((x + i) % 10) for i in range(width))
    gutter = len(str(y + height - 1))
    grid = [" " * gutter + " " + ruler] + [f"{y + i:>{gutter}} {line}" for i, line in enumerate(rows)]
    return {
        "ok": True,
        "path": path,
        "image_size": [image.width, image.height],
        "region": {"x": x, "y": y, "width": width, "height": height},
        "grid": "\n".join(grid),
        "legend": {symbol: _hex(pixel) for pixel, symbol in symbols.items()} | {".": "transparent"},
        "note": "grid column header shows x modulo 10; row labels are absolute y",
    }


def svg_to_png(root, output_path, svg, svg_path, width, height, crisp):
    import resvg_py

    if bool(svg) == bool(svg_path):
        raise ValueError("provide exactly one of svg or svg_path")
    if not 1 <= width <= MAX_SVG_SIDE or not 1 <= height <= MAX_SVG_SIDE:
        raise ValueError(f"width and height must be 1..{MAX_SVG_SIDE}")
    if Path(output_path).suffix.lower() != ".png":
        raise ValueError("output_path must end with .png")
    target = _resolve(root, output_path, False)
    kwargs = {"svg_string": svg} if svg else {"svg_path": str(_resolve(root, svg_path, True))}
    if crisp:
        kwargs |= {"shape_rendering": "crisp_edges", "image_rendering": "optimize_speed"}
    try:
        data = bytes(resvg_py.svg_to_bytes(width=width, height=height, **kwargs))
        Image.open(io.BytesIO(data)).verify()
    except Exception as exc:
        raise ValueError(f"cannot render SVG: {exc}") from exc
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return image_info(root, output_path)
