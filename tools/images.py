import io
import json
import os
import re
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
        rendered = Image.open(io.BytesIO(data)).size
    except Exception as exc:
        raise ValueError(f"cannot render SVG: {exc}") from exc
    if rendered != (width, height):
        raise ValueError(f"SVG rendered {rendered[0]}x{rendered[1]} instead of {width}x{height}; make the viewBox aspect ratio match width:height")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return image_info(root, output_path)


MAX_SVG_PIXELS = 128
NAME_RE = re.compile(r"[a-z0-9_.\-/]+")
FACE_UV = {
    "down": lambda f, t: [f[0], 16 - t[2], t[0], 16 - f[2]],
    "up": lambda f, t: [f[0], f[2], t[0], t[2]],
    "north": lambda f, t: [16 - t[0], 16 - t[1], 16 - f[0], 16 - f[1]],
    "south": lambda f, t: [f[0], 16 - t[1], t[0], 16 - f[1]],
    "west": lambda f, t: [f[2], 16 - t[1], t[2], 16 - f[1]],
    "east": lambda f, t: [16 - t[2], 16 - t[1], 16 - f[2], 16 - f[1]],
}


def image_preview(root, path, scale, tiled):
    image = _load(root, path)
    if tiled:
        sheet = Image.new("RGBA", (image.width * 2, image.height * 2))
        for ox in (0, image.width):
            for oy in (0, image.height):
                sheet.paste(image, (ox, oy))
        image = sheet
    if not 1 <= scale <= 64 or max(image.size) * scale > 2048:
        raise ValueError("scale must be 1..64 and the result at most 2048 pixels per side")
    buffer = io.BytesIO()
    image.resize((image.width * scale, image.height * scale), Image.NEAREST).save(buffer, "PNG")
    return buffer.getvalue()


def png_resize(root, path, output_path, width, height, smooth):
    image = _load(root, path)
    if not 1 <= width <= MAX_SVG_SIDE or not 1 <= height <= MAX_SVG_SIDE:
        raise ValueError(f"width and height must be 1..{MAX_SVG_SIDE}")
    if Path(output_path).suffix.lower() != ".png":
        raise ValueError("output_path must end with .png")
    target = _resolve(root, output_path, False)
    target.parent.mkdir(parents=True, exist_ok=True)
    image.resize((width, height), Image.LANCZOS if smooth else Image.NEAREST).save(target, "PNG")
    return image_info(root, output_path)


def png_to_svg(root, path, output_path):
    image = _load(root, path)
    if max(image.size) > MAX_SVG_PIXELS:
        raise ValueError(f"image larger than {MAX_SVG_PIXELS}px per side")
    if Path(output_path).suffix.lower() != ".svg":
        raise ValueError("output_path must end with .svg")
    rects = []
    for y in range(image.height):
        x = 0
        while x < image.width:
            pixel = image.getpixel((x, y))
            run = 1
            while x + run < image.width and image.getpixel((x + run, y)) == pixel:
                run += 1
            if pixel[3]:
                opacity = "" if pixel[3] == 255 else f' fill-opacity="{pixel[3] / 255:.3f}"'
                rects.append(f'<rect x="{x}" y="{y}" width="{run}" height="1" fill="#{pixel[0]:02X}{pixel[1]:02X}{pixel[2]:02X}"{opacity}/>')
            x += run
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {image.width} {image.height}" shape-rendering="crispEdges">' + "".join(rects) + "</svg>"
    target = _resolve(root, output_path, False)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(svg, encoding="utf-8")
    return {"ok": True, "output_path": output_path, "rects": len(rects), "size": [image.width, image.height]}


def _read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except (OSError, ValueError) as exc:
        return None, f"invalid JSON: {exc}"


def _exact_exists(base, relative):
    current = base
    for part in Path(relative).parts:
        if not current.is_dir() or part not in os.listdir(current):
            return False
        current = current / part
    return current.is_file()


def _split_id(value, default):
    namespace, _, name = value.rpartition(":")
    return namespace or default, name


def validate_assets(root):
    assets = root / "src" / "main" / "resources" / "assets"
    if not assets.is_dir():
        raise ValueError("src/main/resources/assets not found")
    issues = []

    def issue(kind, file, message):
        issues.append({"severity": kind, "file": file.relative_to(root).as_posix(), "message": message})

    def check_ref(file, reference, folder, extension, label):
        namespace, name = _split_id(reference, "minecraft")
        if namespace == "minecraft":
            return
        if not NAME_RE.fullmatch(name) or not NAME_RE.fullmatch(namespace):
            issue("error", file, f"{label} '{reference}' must be lowercase [a-z0-9_.-/]")
        if not (assets / namespace).is_dir():
            issue("warning", file, f"{label} '{reference}' uses namespace not present in this project")
        elif not _exact_exists(assets / namespace, f"{folder}/{name}{extension}"):
            issue("error", file, f"{label} '{reference}' not found at assets/{namespace}/{folder}/{name}{extension} (case must match)")

    for namespace_dir in sorted(p for p in assets.iterdir() if p.is_dir()):
        for kind, folder in (("model", "models"), ("blockstate", "blockstates")):
            for file in sorted((namespace_dir / folder).rglob("*.json")) if (namespace_dir / folder).is_dir() else []:
                data, error = _read_json(file)
                if error:
                    issue("error", file, error)
                    continue
                if kind == "model":
                    for key, value in (data.get("textures") or {}).items():
                        if isinstance(value, str) and not value.startswith("#"):
                            check_ref(file, value, "textures", ".png", f"texture '{key}'")
                    if isinstance(data.get("parent"), str):
                        check_ref(file, data["parent"], "models", ".json", "parent")
                    continue
                entries = list((data.get("variants") or {}).values())
                for part in data.get("multipart") or []:
                    entries.append(part.get("apply"))
                for entry in entries:
                    for variant in entry if isinstance(entry, list) else [entry]:
                        if isinstance(variant, dict) and isinstance(variant.get("model"), str):
                            check_ref(file, variant["model"], "models", ".json", "model")
        textures = namespace_dir / "textures"
        for file in sorted(textures.rglob("*.png")) if textures.is_dir() else []:
            if not NAME_RE.fullmatch(file.relative_to(textures).as_posix()):
                issue("error", file, "texture path must be lowercase [a-z0-9_.-/]")
            try:
                with Image.open(file) as image:
                    width, height = image.size
            except OSError as exc:
                issue("error", file, f"unreadable PNG: {exc}")
                continue
            meta = file.with_name(file.name + ".mcmeta")
            if meta.is_file():
                data, error = _read_json(meta)
                if error:
                    issue("error", meta, error)
                    continue
                if height % width:
                    issue("error", file, f"animated texture height {height} is not a multiple of width {width}")
                    continue
                frames = height // width
                for frame in (data.get("animation") or {}).get("frames") or []:
                    index = frame.get("index") if isinstance(frame, dict) else frame
                    if not isinstance(index, int) or not 0 <= index < frames:
                        issue("error", meta, f"frame index {index} outside 0..{frames - 1}")
            elif width != height:
                issue("warning", file, f"non-square {width}x{height} without .mcmeta (fine for entity/GUI textures only)")
            elif width & (width - 1):
                issue("warning", file, f"{width}x{height} is not a power of two")
    errors = sum(i["severity"] == "error" for i in issues)
    return {"ok": errors == 0, "errors": errors, "warnings": len(issues) - errors, "issues": issues}


def model_uv_regions(root, path):
    file = _resolve(root, path, True)
    data, error = _read_json(file)
    if error:
        raise ValueError(f"{path}: {error}")
    textures = data.get("textures") or {}
    sizes = {}

    def size_of(variable):
        if variable not in sizes:
            reference = textures.get(variable)
            while isinstance(reference, str) and reference.startswith("#"):
                reference = textures.get(reference[1:])
            sizes[variable] = None
            if isinstance(reference, str):
                namespace, name = _split_id(reference, "minecraft")
                png = root / "src/main/resources/assets" / namespace / "textures" / f"{name}.png"
                if png.is_file():
                    with Image.open(png) as image:
                        sizes[variable] = image.size
        return sizes[variable]

    faces = []
    for number, element in enumerate(data.get("elements") or []):
        start, end = element.get("from"), element.get("to")
        for side, face in (element.get("faces") or {}).items():
            if side not in FACE_UV or not isinstance(face, dict):
                continue
            uv = face.get("uv") or FACE_UV[side](start, end)
            variable = str(face.get("texture", "")).lstrip("#")
            size = size_of(variable)
            entry = {"element": number, "face": side, "texture_variable": variable, "uv": uv, "rotation": face.get("rotation", 0)}
            if size:
                sx, sy = size[0] / 16, size[1] / 16
                entry["pixel_rect"] = {"x1": uv[0] * sx, "y1": uv[1] * sy, "x2": uv[2] * sx, "y2": uv[3] * sy, "texture_size": list(size)}
            faces.append(entry)
    return {"ok": True, "path": path, "faces": faces, "note": "uv is in 0..16 units; pixel_rect scales it to the texture; x1>x2 or y1>y2 means the face is mirrored"}
