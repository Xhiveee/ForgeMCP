import argparse
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from . import reference, sources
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
