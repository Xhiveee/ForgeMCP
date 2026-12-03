import argparse
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP, Image

from . import images, reference, sources
from .gradle import parse_tasks, run_gradle
from .project import load_project_config

mcp = FastMCP("ForgeMCP", log_level="ERROR")
_config = None
_explicit_sources = None


def _unconfigured():
    return {"ok": False, "error": "server is not configured with a trusted project_dir"}


@mcp.tool()
def gradle_tasks() -> dict[str, Any]:
    if _config is None:
        return _unconfigured()
    try:
        result = run_gradle(_config["root"], "tasks", timeout=240)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    result["tasks"] = parse_tasks(result.get("stdout", ""))
    return result


@mcp.tool()
def gradle_run(task: str, runner: str = "wrapper") -> dict[str, Any]:
    if _config is None:
        return _unconfigured()
    try:
        return run_gradle(_config["root"], task, runner=runner, timeout=1200)
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "task": task, "runner": runner}


@mcp.tool()
def prepare_sources() -> dict[str, Any]:
    if _config is None:
        return _unconfigured()
    return sources.prepare_sources(_config, _explicit_sources)


@mcp.tool()
def search_source(query: str, package: str = "", offset: int = 0, limit: int = 30) -> dict[str, Any]:
    if _config is None:
        return _unconfigured()
    return sources.search_source(_config, query, package, offset, limit, _explicit_sources)


@mcp.tool()
def read_source(class_name: str, start_line: int = 1, end_line: int = 120) -> dict[str, Any]:
    if _config is None:
        return _unconfigured()
    return sources.read_source(_config, class_name, start_line, end_line, _explicit_sources)


@mcp.tool()
def read_class(class_name: str) -> dict[str, Any]:
    """Read the entire Java source file containing a class, without pagination."""
    if _config is None:
        return _unconfigured()
    return sources.read_source(_config, class_name, 1, None, _explicit_sources)


def _image_call(function, *args):
    if _config is None:
        return _unconfigured()
    try:
        return function(_config["root"], *args)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}


@mcp.tool()
def image_info(path: str) -> dict[str, Any]:
    """Inspect a PNG in the project: size, power of two, alpha usage, opaque bounding box, palette, tiling edge mismatch. Coordinates are top-left origin."""
    return _image_call(images.image_info, path)


@mcp.tool()
def image_pixels(path: str, x: int = 0, y: int = 0, width: int = 16, height: int = 16) -> dict[str, Any]:
    """Show a region (max 64x64) of a project image as a character grid with x/y rulers and a symbol-to-hex legend."""
    return _image_call(images.image_pixels, path, x, y, width, height)


@mcp.tool()
def svg_to_png(output_path: str, svg: str = "", svg_path: str = "", width: int = 16, height: int = 16, crisp: bool = True) -> dict[str, Any]:
    """Render SVG markup (svg) or a project SVG file (svg_path) to a PNG of width x height inside the project and return its image_info. crisp disables antialiasing for pixel art; use a viewBox such as "0 0 16 16" with 1x1 rects per pixel."""
    return _image_call(images.svg_to_png, output_path, svg, svg_path, width, height, crisp)


@mcp.tool()
def image_preview(path: str, scale: int = 16, tiled: bool = False) -> Image:
    """Return a nearest-neighbor enlarged view of a project image; tiled=True shows 2x2 repetition to judge seams."""
    if _config is None:
        raise ValueError("server is not configured with a trusted project_dir")
    return Image(data=images.image_preview(_config["root"], path, scale, tiled), format="png")


@mcp.tool()
def png_resize(path: str, output_path: str, width: int, height: int, smooth: bool = False) -> dict[str, Any]:
    """Resize a project PNG into output_path; nearest-neighbor by default (keeps pixel art sharp)."""
    return _image_call(images.png_resize, path, output_path, width, height, smooth)


@mcp.tool()
def png_to_svg(path: str, output_path: str) -> dict[str, Any]:
    """Convert a small PNG (max 128px per side) to an editable SVG made of 1px-high rects with crispEdges."""
    return _image_call(images.png_to_svg, path, output_path)


@mcp.tool()
def validate_assets() -> dict[str, Any]:
    """Check src/main/resources/assets: model texture/parent refs, blockstate model refs (exact case), name rules, PNG sizes and .mcmeta animation frames."""
    return _image_call(images.validate_assets)


@mcp.tool()
def model_uv_regions(path: str) -> dict[str, Any]:
    """For a project block/item model JSON, list each element face with its UV and the matching pixel rectangle on the texture."""
    return _image_call(images.model_uv_regions, path)


@mcp.tool()
def forge_docs_search(query: str) -> dict[str, Any]:
    return reference.forge_docs_search(query)


@mcp.tool()
def forge_docs_read(path: str, offset: int = 0) -> dict[str, Any]:
    return reference.forge_docs_read(path, offset)


@mcp.tool()
def opengl_reference(symbol: str, offset: int = 0) -> dict[str, Any]:
    return reference.opengl_reference(symbol, offset)


@mcp.tool()
def mixin_docs(query: str = "", page: str = "", offset: int = 0) -> dict[str, Any]:
    """Find official SpongePowered Mixin pages by keyword, or read Markdown for a returned page slug."""
    return reference.mixin_docs(query, page, offset)


def main() -> None:
    parser = argparse.ArgumentParser(prog="forge-mcp")
    parser.add_argument("project_dir", type=Path)
    parser.add_argument("--sources-jar", type=Path)
    args = parser.parse_args()
    try:
        config = load_project_config(args.project_dir)
        explicit = args.sources_jar
    except ValueError as exc:
        parser.exit(2, f"forge-mcp: error: {exc}\n")
    global _config, _explicit_sources
    _config = config
    _explicit_sources = explicit
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
