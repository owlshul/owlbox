"""Browser bookmarklet & userscript loader, converter, and clipboard helper."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from owlbox.registry import REPO_ROOT, USER_CONFIG_DIR

BUILTIN_SCRIPTS_DIR = REPO_ROOT / "scripts"
USER_SCRIPTS_DIR = USER_CONFIG_DIR / "scripts"
DEFAULT_BROWSER_SCRIPTS_DIRS: tuple[Path, ...] = (
    BUILTIN_SCRIPTS_DIR,
    USER_SCRIPTS_DIR,
    Path.home() / "Downloads" / "Code Projects" / "Browser_Scripts",
)

USERSCRIPT_HEADER_RE = re.compile(
    r"//\s*==UserScript==(.*?)//\s*==/UserScript==",
    re.DOTALL,
)
META_LINE_RE = re.compile(r"^//\s*@([a-zA-Z0-9_-]+)\s+(.*)$", re.MULTILINE)


@dataclass
class BrowserScript:
    """A JavaScript bookmarklet, console script, or Tampermonkey/Greasemonkey userscript."""

    id: str
    name: str
    description: str
    path: Path
    source: str
    is_userscript: bool
    match_patterns: list[str]
    version: str = "1.0"
    is_user_dir: bool = False


def parse_script_metadata(source: str, fallback_name: str) -> tuple[bool, str, str, str, list[str]]:
    """Extract metadata from `// ==UserScript==` header if present."""
    match = USERSCRIPT_HEADER_RE.search(source)
    if not match:
        # Try first JSDoc/comment line for description
        desc = ""
        first_line = re.search(r"^\s*(?://|\*)\s*([A-Za-z0-9].{8,110})", source, re.MULTILINE)
        if first_line:
            desc = first_line.group(1).strip(" */")
        return False, fallback_name, desc or "Browser script / bookmarklet", "1.0", ["*://*/*"]

    header = match.group(1)
    fields: dict[str, list[str]] = {}
    for key, value in META_LINE_RE.findall(header):
        fields.setdefault(key.lower(), []).append(value.strip())

    name = fields.get("name", [fallback_name])[0]
    desc = fields.get("description", ["Userscript"])[0]
    version = fields.get("version", ["1.0"])[0]
    matches = fields.get("match", fields.get("include", ["*://*/*"]))
    return True, name, desc, version, matches


def discover_browser_scripts(
    extra_dirs: Sequence[Path] | None = None,
) -> list[BrowserScript]:
    """Discover `.js` and `.user.js` scripts across configured directories."""
    dirs = list(DEFAULT_BROWSER_SCRIPTS_DIRS)
    if extra_dirs:
        dirs.extend(extra_dirs)

    found: dict[str, BrowserScript] = {}
    seen_paths: set[Path] = set()
    for folder in dirs:
        if not folder.exists():
            continue
        is_user_dir = folder == USER_SCRIPTS_DIR
        for path in sorted(folder.glob("*.js")):
            resolved = path.resolve()
            if resolved in seen_paths:
                continue
            seen_paths.add(resolved)
            try:
                source = path.read_text(encoding="utf-8")
            except Exception:
                continue
            fallback_name = path.stem.replace(".user", "").replace("_", " ").replace("-", " ").title()
            is_us, name, desc, version, matches = parse_script_metadata(source, fallback_name)
            script_id = re.sub(r"[^a-z0-9_-]+", "-", path.stem.lower()).strip("-") or path.stem
            found[script_id] = BrowserScript(
                id=script_id,
                name=name,
                description=desc,
                path=path,
                source=source,
                is_userscript=is_us,
                match_patterns=matches,
                version=version,
                is_user_dir=is_user_dir,
            )
    return sorted(found.values(), key=lambda s: s.name.lower())


def _compact_js(code: str, *, single_line: bool) -> str:
    """Strip JS comments and optionally collapse whitespace into one safe line.

    Properly tracks single/double strings, template literals, and regex literals
    so URLs (`https://`), quotes inside regexes, and escaped characters never break.
    """
    out: list[str] = []
    i = 0
    n = len(code)
    in_line_comment = False
    in_block_comment = False

    def _prev_non_ws() -> str:
        for chunk in reversed(out):
            stripped = chunk.rstrip()
            if stripped:
                return stripped[-1]
        return ""

    while i < n:
        ch = code[i]
        nxt = code[i + 1] if i + 1 < n else ""

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
                if single_line:
                    if out and out[-1] != " ":
                        out.append(" ")
                else:
                    out.append("\n")
            i += 1
            continue

        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                if not out or out[-1] != " ":
                    out.append(" ")
                i += 2
            else:
                i += 1
            continue

        # Comments
        if ch == "/" and nxt == "/":
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue

        # Single- or double-quoted string literal
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            i += 1
            while i < n:
                sc = code[i]
                out.append(sc)
                if sc == "\\" and i + 1 < n:
                    out.append(code[i + 1])
                    i += 2
                    continue
                if sc == quote:
                    i += 1
                    break
                i += 1
            continue

        # Template literal with proper recursive `${...}` expression handling
        if ch == "`":
            out.append(ch)
            i += 1
            while i < n:
                tc = code[i]
                if tc == "\\" and i + 1 < n:
                    out.append(tc)
                    out.append(code[i + 1])
                    i += 2
                    continue
                if tc == "$" and i + 1 < n and code[i + 1] == "{":
                    out.append("${")
                    i += 2
                    expr_chunk, i = _consume_template_expr(code, i, single_line=single_line)
                    out.append(expr_chunk)
                    continue
                if single_line and tc == "\n":
                    out.append("\\n")
                    i += 1
                    continue
                if single_line and tc == "\r":
                    i += 1
                    continue
                out.append(tc)
                i += 1
                if tc == "`":
                    break
            continue

        # Regex literal (avoid treating division operator `/` as a regex)
        if ch == "/" and nxt not in ("/", "*"):
            prev = _prev_non_ws()
            if prev in ("", "(", "[", "{", ",", ";", "=", ":", "!", "&", "|", "?", "+", "-", "~", "^", "*", "%"):
                out.append(ch)
                i += 1
                in_char_class = False
                while i < n:
                    rc = code[i]
                    out.append(rc)
                    if rc == "\\" and i + 1 < n:
                        out.append(code[i + 1])
                        i += 2
                        continue
                    if rc == "[":
                        in_char_class = True
                    elif rc == "]":
                        in_char_class = False
                    elif rc == "/" and not in_char_class:
                        i += 1
                        break
                    elif rc == "\n":
                        i += 1
                        break
                    i += 1
                continue

        if single_line and ch in ("\n", "\r", "\t", " "):
            if out and out[-1] != " ":
                out.append(" ")
            i += 1
            continue

        out.append(ch)
        i += 1

    return "".join(out).strip()


def _consume_template_expr(code: str, start: int, *, single_line: bool) -> tuple[str, int]:
    """Consume a `${ ... }` template expression respecting nested braces, strings, regexes, and templates."""
    n = len(code)
    i = start
    depth = 1
    out: list[str] = []

    def _prev_non_ws() -> str:
        for chunk in reversed(out):
            s = chunk.rstrip()
            if s:
                return s[-1]
        return ""

    while i < n and depth > 0:
        ch = code[i]
        nxt = code[i + 1] if i + 1 < n else ""

        if ch == "/" and nxt == "/":
            i += 2
            while i < n and code[i] != "\n":
                i += 1
            if i < n:
                out.append(" " if single_line else "\n")
                i += 1
            continue
        if ch == "/" and nxt == "*":
            i += 2
            while i < n - 1 and not (code[i] == "*" and code[i + 1] == "/"):
                i += 1
            i += 2
            out.append(" ")
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            i += 1
            while i < n:
                sc = code[i]
                out.append(sc)
                if sc == "\\" and i + 1 < n:
                    out.append(code[i + 1])
                    i += 2
                    continue
                if sc == quote:
                    i += 1
                    break
                i += 1
            continue
        if ch == "`":
            out.append(ch)
            i += 1
            while i < n:
                tc = code[i]
                if tc == "\\" and i + 1 < n:
                    out.append(tc)
                    out.append(code[i + 1])
                    i += 2
                    continue
                if tc == "$" and i + 1 < n and code[i + 1] == "{":
                    out.append("${")
                    i += 2
                    nested, i = _consume_template_expr(code, i, single_line=single_line)
                    out.append(nested)
                    continue
                if single_line and tc == "\n":
                    out.append("\\n")
                    i += 1
                    continue
                if single_line and tc == "\r":
                    i += 1
                    continue
                out.append(tc)
                i += 1
                if tc == "`":
                    break
            continue
        if ch == "{":
            depth += 1
            out.append(ch)
            i += 1
            continue
        if ch == "}":
            depth -= 1
            out.append(ch)
            i += 1
            continue
        if ch == "/" and nxt not in ("/", "*"):
            if _prev_non_ws() in ("", "(", "[", "{", ",", ";", "=", ":", "!", "&", "|", "?", "+", "-", "~", "^", "*", "%"):
                out.append(ch)
                i += 1
                in_cc = False
                while i < n:
                    rc = code[i]
                    out.append(rc)
                    if rc == "\\" and i + 1 < n:
                        out.append(code[i + 1])
                        i += 2
                        continue
                    if rc == "[":
                        in_cc = True
                    elif rc == "]":
                        in_cc = False
                    elif rc == "/" and not in_cc:
                        i += 1
                        break
                    elif rc == "\n":
                        i += 1
                        break
                    i += 1
                continue
        if single_line and ch in ("\n", "\r", "\t", " "):
            if out and out[-1] != " ":
                out.append(" ")
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out), i


def strip_js_comments(code: str) -> str:
    """Safely strip JS `//` and `/* */` comments without breaking strings, regexes, or templates."""
    return _compact_js(code, single_line=False)


def to_single_line_bookmarklet(script: BrowserScript) -> str:
    """Convert any JS/userscript into a single-line `javascript:` bookmarklet."""
    cleaned = USERSCRIPT_HEADER_RE.sub("", script.source).strip()
    body = _compact_js(cleaned, single_line=True)
    if body.lower().startswith("javascript:"):
        return body
    return f"javascript:(function(){{{body}}})();void(0);"


def to_userscript(script: BrowserScript) -> str:
    """Return a Tampermonkey/Greasemonkey/Violentmonkey-ready userscript."""
    if script.is_userscript:
        return script.source.strip() + "\n"

    matches = "\n".join(f"// @match        {m}" for m in (script.match_patterns or ["*://*/*"]))
    header = (
        "// ==UserScript==\n"
        f"// @name         {script.name}\n"
        "// @namespace    https://github.com/owlshul/owlbox\n"
        f"// @version      {script.version}\n"
        f"// @description  {script.description}\n"
        f"{matches}\n"
        "// @grant        none\n"
        "// ==/UserScript==\n\n"
    )
    return header + script.source.strip() + "\n"


def save_user_script(name: str, code: str, user_dir: Path = USER_SCRIPTS_DIR) -> Path:
    """Save a new browser script into `~/.config/owlbox/scripts/`."""
    user_dir.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9_-]+", "_", name.lower()).strip("_") or "custom_script"
    suffix = ".user.js" if "==UserScript==" in code else ".js"
    out_path = user_dir / f"{slug}{suffix}"
    out_path.write_text(code, encoding="utf-8")
    return out_path


def copy_to_clipboard(text: str) -> tuple[bool, str]:
    """Copy text to the system clipboard using `pbcopy` (macOS)."""
    try:
        proc = subprocess.run(
            ["pbcopy"],
            input=text.encode("utf-8"),
            capture_output=True,
            check=False,
        )
        if proc.returncode == 0:
            return True, f"Copied {len(text):,} chars to clipboard"
        return False, proc.stderr.decode("utf-8", errors="ignore").strip() or "pbcopy failed"
    except FileNotFoundError:
        return False, "Clipboard tool `pbcopy` not found on this OS"
