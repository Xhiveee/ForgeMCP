import os
import re
import tempfile
import zipfile
from pathlib import Path

from .gradle import run_gradle

_CLASS_RE = re.compile(r"(?:[A-Za-z_$][A-Za-z0-9_$]*\.)*[A-Za-z_$][A-Za-z0-9_$]*")
_MAX_READ_LINES = 500


def gradle_user_home():
    return Path(os.environ.get("GRADLE_USER_HOME", str(Path.home() / ".gradle"))).expanduser()


def sources_name(config):
    return f"forge-{config['mapped_version']}-sources.jar"


def expected_sources_path(config):
    return (
        gradle_user_home()
        / "caches"
        / "forge_gradle"
        / "minecraft_user_repo"
        / "net"
        / "minecraftforge"
        / "forge"
        / config["mapped_version"]
        / sources_name(config)
    )


def validate_sources_archive(path, config):
    archive = Path(path).expanduser().resolve()
    if not archive.is_file():
        raise ValueError(f"sources archive does not exist: {archive}")
    if archive.name != sources_name(config):
        raise ValueError(f"sources archive version mismatch: expected {sources_name(config)}")
    try:
        with zipfile.ZipFile(archive) as zf:
            names = set(zf.namelist())
    except zipfile.BadZipFile as exc:
        raise ValueError(f"sources archive is not a valid ZIP: {archive}") from exc
    if "net/minecraftforge/common/MinecraftForge.java" not in names or "net/minecraft/world/level/Level.java" not in names:
        raise ValueError("sources archive is not the Forge-patched Minecraft mapped sources archive")
    return archive


def _init_script(mapped_version):
    return f"""import org.gradle.jvm.JvmLibrary
import org.gradle.language.base.artifact.SourcesArtifact
import org.gradle.api.artifacts.result.ResolvedArtifactResult

allprojects {{
    tasks.register('forgeMcpResolveSources') {{
        doLast {{
            def resolutionResult = project.dependencies.createArtifactResolutionQuery()
                .forModule('net.minecraftforge', 'forge', '{mapped_version}')
                .withArtifacts(JvmLibrary, SourcesArtifact)
                .execute()
            def resolved = []
            def failures = []
            resolutionResult.resolvedComponents.each {{ component ->
                component.getArtifacts(SourcesArtifact).each {{ artifact ->
                    if (artifact instanceof ResolvedArtifactResult) {{
                        resolved << artifact.file.absolutePath
                    }} else {{
                        failures << artifact.toString()
                    }}
                }}
            }}
            def out = new File(System.getProperty('forgeMcpSourcesOutput'))
            out.parentFile.mkdirs()
            out.text = (resolved.collect {{ 'SOURCE=' + it }} + failures.collect {{ 'FAILURE=' + it }}).join('\\n')
            println('FORGEMCP_RESOLVED=' + resolved.size())
        }}
    }}
}}
"""


def _resolve_with_gradle(config):
    root = config["root"]
    with tempfile.TemporaryDirectory(prefix="forge-mcp-") as scratch:
        init_file = Path(scratch) / "resolve-sources.init.gradle"
        init_file.write_text(_init_script(config["mapped_version"]), encoding="utf-8")
        output_file = Path(scratch) / "sources-result.txt"
        result = run_gradle(
            root,
            "forgeMcpResolveSources",
            timeout=1200,
            extra_args=("-I", str(init_file), f"-DforgeMcpSourcesOutput={output_file}"),
        )
        lines = output_file.read_text(encoding="utf-8", errors="replace").splitlines() if output_file.is_file() else []
    sources = [line.removeprefix("SOURCE=") for line in lines if line.startswith("SOURCE=")]
    failures = [line.removeprefix("FAILURE=") for line in lines if line.startswith("FAILURE=")]
    exact = [Path(item) for item in sources if Path(item).name == sources_name(config)]
    if result["ok"] and exact and exact[0].is_file():
        return validate_sources_archive(exact[0], config), result
    detail = "; ".join(failures) or result.get("error") or (result.get("stderr") or result.get("stdout", ""))[-1000:]
    raise ValueError(f"exact sources artifact was not resolved for {config['mapped_version']}: {detail or 'no sources artifact returned'}")


def prepare_sources(config, explicit_archive=None):
    try:
        if explicit_archive:
            archive = validate_sources_archive(explicit_archive, config)
            return {"ok": True, "status": "explicit", "path": str(archive), "mapped_version": config["mapped_version"]}
        cached = expected_sources_path(config)
        if cached.is_file():
            archive = validate_sources_archive(cached, config)
            return {"ok": True, "status": "cached", "path": str(archive), "mapped_version": config["mapped_version"]}
        archive, gradle = _resolve_with_gradle(config)
        return {
            "ok": True,
            "status": "resolved",
            "path": str(archive),
            "mapped_version": config["mapped_version"],
            "gradle_exit_code": gradle["exit_code"],
        }
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "mapped_version": config["mapped_version"]}


def _archive_path(config, explicit_archive=None):
    if explicit_archive:
        return validate_sources_archive(explicit_archive, config)
    archive = expected_sources_path(config)
    if not archive.is_file():
        raise ValueError("exact mapped sources archive is not cached; call prepare_sources first")
    return validate_sources_archive(archive, config)


def search_source(config, query, package="", offset=0, limit=30, explicit_archive=None):
    if not isinstance(query, str) or not query:
        return {"ok": False, "error": "query must be a non-empty string"}
    if len(query) > 200:
        return {"ok": False, "error": "query is too long"}
    if not isinstance(offset, int) or offset < 0:
        return {"ok": False, "error": "offset must be a non-negative integer"}
    if not isinstance(limit, int) or not 1 <= limit <= 100:
        return {"ok": False, "error": "limit must be between 1 and 100"}
    package_prefix = package.replace(".", "/").strip("/")
    if package_prefix and not re.fullmatch(r"[A-Za-z0-9_$]+(?:/[A-Za-z0-9_$]+)*", package_prefix):
        return {"ok": False, "error": "package must be a Java package name"}
    try:
        archive = _archive_path(config, explicit_archive)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    matches = []
    total = 0
    with zipfile.ZipFile(archive) as zf:
        for name in sorted(n for n in zf.namelist() if n.endswith(".java")):
            if package_prefix and not name.startswith(package_prefix + "/"):
                continue
            if query in name:
                total += 1
                if offset <= total - 1 < offset + limit:
                    matches.append({"path": name, "line": None, "snippet": name})
            try:
                text = zf.read(name).decode("utf-8", "replace")
            except KeyError:
                continue
            for number, line in enumerate(text.splitlines(), 1):
                if query in line:
                    total += 1
                    if offset <= total - 1 < offset + limit:
                        matches.append({"path": name, "line": number, "snippet": line.strip()[:300]})
    return {
        "ok": True,
        "query": query,
        "package": package,
        "offset": offset,
        "limit": limit,
        "total": total,
        "has_more": offset + limit < total,
        "results": matches,
        "archive": str(archive),
    }


def _candidate_names(class_name):
    normalized = class_name.removesuffix(".java").replace("$", ".").strip(".")
    if not _CLASS_RE.fullmatch(normalized):
        raise ValueError("class_name must be a Java class name, not a file path")
    parts = normalized.split(".")
    candidates = []
    for end in range(len(parts), 0, -1):
        candidates.append("/".join(parts[:end]) + ".java")
    return normalized, candidates


def read_source(config, class_name, start_line=1, end_line=120, explicit_archive=None):
    try:
        normalized, candidates = _candidate_names(class_name)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    if not isinstance(start_line, int) or start_line < 1 or (end_line is not None and (not isinstance(end_line, int) or end_line < start_line)):
        return {"ok": False, "error": "invalid line range"}
    if end_line is not None and end_line - start_line + 1 > _MAX_READ_LINES:
        return {"ok": False, "error": f"line range is limited to {_MAX_READ_LINES} lines"}
    try:
        archive = _archive_path(config, explicit_archive)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    with zipfile.ZipFile(archive) as zf:
        names = set(zf.namelist())
        path = next((candidate for candidate in candidates if candidate in names), None)
        parts = normalized.split(".")
        if path is None and len(parts) <= 2:
            outer = parts[0] + ".java"
            hits = sorted(name for name in names if name == outer or name.endswith("/" + outer))
            if len(hits) == 1:
                path = hits[0]
            elif len(hits) > 1:
                return {"ok": False, "error": f"class name is ambiguous; use a full package name: {class_name}"}
        if path is None:
            return {"ok": False, "error": f"class not found in exact mapped sources: {class_name}"}
        lines = zf.read(path).decode("utf-8", "replace").splitlines()
    if start_line > len(lines):
        return {"ok": False, "error": f"start_line {start_line} is beyond end of file ({len(lines)} lines)", "path": path}
    end = len(lines) if end_line is None else min(end_line, len(lines))
    return {
        "ok": True,
        "class_name": normalized,
        "path": path,
        "start_line": start_line,
        "end_line": end,
        "total_lines": len(lines),
        "text": "\n".join(lines[start_line - 1:end]),
        "archive": str(archive),
    }
