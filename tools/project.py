import re
from pathlib import Path

_VERSION_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


def _properties(path):
    values = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def load_project_config(project_dir):
    root = Path(project_dir).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"project_dir does not exist: {root}")
    build_file = root / "build.gradle"
    properties_file = root / "gradle.properties"
    if not build_file.is_file() or not properties_file.is_file():
        raise ValueError("project_dir must contain build.gradle and gradle.properties")
    build_text = build_file.read_text(encoding="utf-8", errors="replace")
    if "net.minecraftforge.gradle" not in build_text or "net.minecraftforge:forge" not in build_text:
        raise ValueError("project_dir is not a Forge MDK project")
    props = _properties(properties_file)
    minecraft = props.get("minecraft_version", "")
    forge = props.get("forge_version", "")
    channel = props.get("mapping_channel", "")
    mapping = props.get("mapping_version", "")
    if minecraft != "1.20.1":
        raise ValueError(f"only Minecraft 1.20.1 MDK projects are supported, got {minecraft or 'missing minecraft_version'}")
    for name, value in (("forge_version", forge), ("mapping_channel", channel), ("mapping_version", mapping)):
        if not value or not _VERSION_RE.fullmatch(value):
            raise ValueError(f"invalid or missing {name}")
    mapped_version = f"{minecraft}-{forge}_mapped_{channel}_{mapping}"
    return {
        "root": root,
        "minecraft_version": minecraft,
        "forge_version": forge,
        "mapping_channel": channel,
        "mapping_version": mapping,
        "mapped_version": mapped_version,
    }
