"""Retire the imported HTTP proxy settings once, before Home Assistant starts."""

import json
import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile

import yaml


def migrate(root: Path) -> str:
    config = root / "configuration.yaml"
    backup = root / "configuration.yaml.pre-http-migration"
    if not config.is_file() or config.is_symlink() or backup.exists():
        return "Skipped HTTP migration (no regular configuration or already backed up)."

    original = config.read_bytes()
    source = original.decode("utf-8")
    # Compose without constructing !include and !secret values. Only parse the
    # HTTP section, preserving every other byte of the user-managed file.
    document = yaml.compose(source, Loader=yaml.SafeLoader)
    if not isinstance(document, yaml.MappingNode):
        return "No configuration mapping to migrate."
    sections = [(k, v) for k, v in document.value if k.value == "http"]
    if len(sections) != 1:
        return "No unique HTTP section to migrate."

    key, value = sections[0]
    start, end = key.start_mark.index, value.end_mark.index
    block = source[start:end]
    if (
        key.start_mark.column
        or "#" in block
        or not block.startswith("http:\n")
        or not isinstance(value, yaml.MappingNode)
        or value.flow_style
        or len(value.value) != 2
    ):
        return "Skipped unexpected HTTP YAML layout."
    settings = yaml.safe_load(block)["http"]
    if not isinstance(settings, dict) or set(settings) != {
        "use_x_forwarded_for",
        "trusted_proxies",
    }:
        return "Skipped unexpected HTTP settings."

    data = json.loads((root / ".storage/http").read_bytes())["data"]
    if (
        not isinstance(data, dict)
        or data.get("yaml_migration_done") is not True
        or data.get("pending") is not None
        or not isinstance(data.get("stable"), dict)
        or data["stable"].get("error")
        or any(data["stable"].get(k) != v for k, v in settings.items())
    ):
        return "Skipped HTTP migration. Verify imported settings in System > Network."

    updated = (source[:start] + source[end:]).encode("utf-8")
    yaml.compose(updated, Loader=yaml.SafeLoader)
    with NamedTemporaryFile(dir=root, delete=False) as tmp:
        replacement = Path(tmp.name)
        try:
            tmp.write(updated)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.fchmod(tmp.fileno(), stat.S_IMODE(config.stat().st_mode))
            if config.read_bytes() != original:
                return "Skipped concurrent configuration change."
            os.link(config, backup)
            os.replace(replacement, config)
        finally:
            replacement.unlink(missing_ok=True)
    return "Removed imported HTTP YAML. Original saved as configuration.yaml.pre-http-migration."


if __name__ == "__main__":
    try:
        print(migrate(Path("/config")))
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as error:
        # Avoid logging configuration contents or blocking startup on a skipped migration.
        print(
            f"HTTP migration skipped ({type(error).__name__}). Check the HTTP repair."
        )
