"""Declarative YAML plugin registry, CLI builder, and persistent state store."""

from __future__ import annotations

import json
import os
import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILTIN_TOOLS_DIR = REPO_ROOT / "tools"
USER_CONFIG_DIR = Path.home() / ".config" / "owlbox"
USER_TOOLS_DIR = USER_CONFIG_DIR / "tools"
USER_STATE_FILE = USER_CONFIG_DIR / "state.json"


@dataclass
class ToolOption:
    """Single configurable CLI argument or flag rendered dynamically in the TUI."""

    id: str
    label: str
    type: str = "str"  # str | path | file | dir | int | float | bool | select | multiselect
    flag: str | None = None
    positional: bool = False
    required: bool = False
    default: Any = None
    choices: list[str] = field(default_factory=list)
    placeholder: str = ""
    help: str = ""
    allow_multiple: bool = False  # split space-separated or comma-separated paths


@dataclass
class ToolSpec:
    """Loaded YAML manifest describing an executable tool or script."""

    id: str
    name: str
    category: str
    description: str
    command: list[str] = field(default_factory=list)
    python: str | None = None
    script: str | None = None
    cwd: str | None = None
    mode: str = "stream"  # stream | interactive
    options: list[ToolOption] = field(default_factory=list)
    source_path: Path | None = None
    is_user: bool = False

    def resolve_base_argv(self) -> list[str]:
        """Resolve executable + script path with `~` and `$ENV` expansion."""
        if self.command:
            return [_expand_path_str(part) for part in self.command]
        argv: list[str] = []
        if self.python:
            py = _expand_path_str(self.python)
            argv.append(py if Path(py).exists() else "python3")
        else:
            argv.append("python3")
        if self.script:
            argv.append(_expand_path_str(self.script))
        return argv

    def resolve_cwd(self) -> Path | None:
        if not self.cwd:
            return None
        p = Path(_expand_path_str(self.cwd))
        return p if p.exists() else None


def _expand_path_str(raw: str) -> str:
    return os.path.expandvars(os.path.expanduser(raw))


def clean_user_path(raw: str) -> str:
    """Strip surrounding quotes and shell backslash-escapes (Finder drag-and-drop friendly)."""
    text = raw.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        text = text[1:-1]
    else:
        # Unescape Finder-style '\ ' escapes while keeping normal paths intact
        text = re.sub(r"\\([ '\"()&;])", r"\1", text)
    return _expand_path_str(text)


def load_tool_file(path: Path, is_user: bool = False) -> ToolSpec:
    """Parse a single YAML tool manifest into a `ToolSpec`."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Tool manifest {path} must be a YAML mapping")

    raw_opts = data.get("options") or []
    options: list[ToolOption] = []
    for item in raw_opts:
        if not isinstance(item, dict) or "id" not in item:
            continue
        options.append(
            ToolOption(
                id=str(item["id"]),
                label=str(item.get("label", item["id"])),
                type=str(item.get("type", "str")),
                flag=item.get("flag"),
                positional=bool(item.get("positional", False)),
                required=bool(item.get("required", False)),
                default=item.get("default"),
                choices=[str(c) for c in (item.get("choices") or [])],
                placeholder=str(item.get("placeholder", "")),
                help=str(item.get("help", "")),
                allow_multiple=bool(item.get("allow_multiple", False)),
            )
        )

    command = [str(c) for c in (data.get("command") or [])]
    return ToolSpec(
        id=str(data.get("id") or path.stem),
        name=str(data.get("name") or path.stem),
        category=str(data.get("category") or "Utilities"),
        description=str(data.get("description") or ""),
        command=command,
        python=data.get("python"),
        script=data.get("script"),
        cwd=data.get("cwd"),
        mode=str(data.get("mode") or "stream"),
        options=options,
        source_path=path,
        is_user=is_user,
    )


def discover_tools(
    builtin_dir: Path = BUILTIN_TOOLS_DIR,
    user_dir: Path = USER_TOOLS_DIR,
) -> list[ToolSpec]:
    """Load all built-in and user tool manifests (user overrides built-in by id)."""
    by_id: dict[str, ToolSpec] = {}
    for folder, is_user in ((builtin_dir, False), (user_dir, True)):
        if not folder.exists():
            continue
        for ext in ("*.yaml", "*.yml"):
            for path in sorted(folder.glob(ext)):
                try:
                    spec = load_tool_file(path, is_user=is_user)
                    by_id[spec.id] = spec
                except Exception:
                    continue
    return sorted(by_id.values(), key=lambda t: (t.category.lower(), t.name.lower()))


def build_argv(spec: ToolSpec, values: dict[str, Any]) -> list[str]:
    """Construct an exact subprocess `argv` list from a tool spec and form values."""
    argv = spec.resolve_base_argv()
    positionals: list[str] = []

    for opt in spec.options:
        val = values.get(opt.id, opt.default)

        if opt.type == "bool":
            if bool(val) and opt.flag:
                argv.append(opt.flag)
            continue

        if opt.type == "multiselect":
            items = list(val) if isinstance(val, (list, tuple, set)) else []
            if items and opt.flag:
                argv.append(opt.flag)
                argv.extend(str(x) for x in items)
            continue

        if val is None:
            continue
        text = str(val).strip()
        if not text:
            continue

        if opt.type in ("path", "file", "dir"):
            if opt.allow_multiple:
                try:
                    parts = [clean_user_path(p) for p in shlex.split(text) if p.strip()]
                except ValueError:
                    parts = [clean_user_path(text)]
            else:
                parts = [clean_user_path(text)]
        else:
            parts = [text]

        if opt.positional:
            positionals.extend(parts)
        elif opt.flag:
            if opt.allow_multiple:
                argv.append(opt.flag)
                argv.extend(parts)
            else:
                argv.append(opt.flag)
                argv.append(parts[0])

    argv.extend(positionals)
    return argv


def format_command_preview(argv: list[str]) -> str:
    """Format an `argv` list as a readable shell preview string."""
    return " ".join(shlex.quote(part) for part in argv)


def save_user_tool(data: dict[str, Any], user_dir: Path = USER_TOOLS_DIR) -> Path:
    """Persist a new tool manifest to `~/.config/owlbox/tools/<id>.yaml`."""
    user_dir.mkdir(parents=True, exist_ok=True)
    raw_id = re.sub(r"[^a-z0-9_-]+", "-", str(data.get("id", "custom-tool")).lower()).strip("-")
    tool_id = raw_id or "custom-tool"
    data["id"] = tool_id
    out_path = user_dir / f"{tool_id}.yaml"
    out_path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return out_path


def load_state(state_file: Path = USER_STATE_FILE) -> dict[str, dict[str, Any]]:
    """Load saved per-tool option values from disk."""
    if not state_file.exists():
        return {}
    try:
        parsed = json.loads(state_file.read_text(encoding="utf-8"))
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def save_state(state: dict[str, dict[str, Any]], state_file: Path = USER_STATE_FILE) -> None:
    """Save per-tool option values to disk."""
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
