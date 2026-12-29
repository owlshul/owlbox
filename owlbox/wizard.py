"""Modal wizards for adding new CLI tools or browser scripts inside OwlBox."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Input, Label, Select, Static, TextArea

from owlbox.js_tools import save_user_script
from owlbox.registry import clean_user_path, save_user_tool


class AddToolModal(ModalScreen[Optional[Path]]):
    """Modal wizard to create a new YAML tool manifest in `~/.config/owlbox/tools/`."""

    def compose(self) -> ComposeResult:
        with Vertical(id="wizard-card"):
            yield Static("+ Add New CLI Tool / Script", id="wizard-title")
            with VerticalScroll():
                yield Label("Tool Name", classes="field-label")
                yield Input(placeholder="e.g. PDF Dark Mode", id="wiz-name")
                yield Label("Category", classes="field-label")
                yield Input(value="Utilities", id="wiz-category")
                yield Label("Description", classes="field-label")
                yield Input(placeholder="What does this tool do?", id="wiz-desc")
                yield Label("Python Executable (optional)", classes="field-label")
                yield Input(value="python3", placeholder="python3 or /path/to/.venv/bin/python3", id="wiz-python")
                yield Label("Script Path (or executable)", classes="field-label")
                yield Input(placeholder="~/Downloads/Code Projects/.../script.py", id="wiz-script")
                yield Checkbox("Add a positional input file/folder field", value=True, id="wiz-has-input")
                yield Checkbox("Add an optional -o output path field", value=True, id="wiz-has-output")
                yield Label("Extra CLI Options (optional, comma-separated flags like --verbose,--dry-run)", classes="field-label")
                yield Input(placeholder="--dry-run, --verbose", id="wiz-extra-flags")
            with Horizontal(id="wizard-buttons"):
                yield Button("Cancel", id="wiz-cancel")
                yield Button("Save Tool", variant="primary", id="wiz-save")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "wiz-cancel":
            self.dismiss(None)
            return

        name = self.query_one("#wiz-name", Input).value.strip()
        script = self.query_one("#wiz-script", Input).value.strip()
        if not name or not script:
            self.notify("Tool Name and Script Path are required.", severity="warning")
            return

        category = self.query_one("#wiz-category", Input).value.strip() or "Utilities"
        desc = self.query_one("#wiz-desc", Input).value.strip() or "Custom user tool"
        python = self.query_one("#wiz-python", Input).value.strip() or "python3"
        has_input = self.query_one("#wiz-has-input", Checkbox).value
        has_output = self.query_one("#wiz-has-output", Checkbox).value
        extra_flags = self.query_one("#wiz-extra-flags", Input).value.strip()

        options: list[dict] = []
        if has_input:
            options.append(
                {
                    "id": "input",
                    "label": "Input File / Folder",
                    "type": "path",
                    "positional": True,
                    "placeholder": "/path/to/input",
                }
            )
        if has_output:
            options.append(
                {
                    "id": "output",
                    "label": "Output Path (-o)",
                    "type": "path",
                    "flag": "-o",
                    "placeholder": "(optional)",
                }
            )
        if extra_flags:
            for raw_flag in extra_flags.split(","):
                flag = raw_flag.strip()
                if not flag:
                    continue
                opt_id = flag.lstrip("-").replace("-", "_")
                options.append(
                    {
                        "id": opt_id,
                        "label": flag,
                        "type": "bool",
                        "flag": flag,
                        "default": False,
                    }
                )

        data = {
            "id": name.lower().replace(" ", "-"),
            "name": name,
            "category": category,
            "description": desc,
            "python": python,
            "script": script,
            "mode": "stream",
            "options": options,
        }
        out_path = save_user_tool(data)
        self.dismiss(out_path)


class AddScriptModal(ModalScreen[Optional[Path]]):
    """Modal wizard to add a new bookmarklet or Tampermonkey/Greasemonkey userscript."""

    def compose(self) -> ComposeResult:
        with Vertical(id="wizard-card"):
            yield Static("+ Add Browser Bookmarklet / Userscript", id="wizard-title")
            yield Label("Script Name", classes="field-label")
            yield Input(placeholder="e.g. Clean Page Reader", id="wiz-s-name")
            yield Label("Type", classes="field-label")
            yield Select(
                [("Plain JS / Bookmarklet (auto-wraps for Userscript too)", "js"), ("Userscript (with ==UserScript== header)", "userscript")],
                value="js",
                id="wiz-s-type",
            )
            yield Label("Import from .js File Path (optional)", classes="field-label")
            yield Input(placeholder="/path/to/script.js (leave blank to paste code below)", id="wiz-s-path")
            yield Label("JavaScript Code", classes="field-label")
            yield TextArea("", id="wiz-code", language="javascript")
            with Horizontal(id="wizard-buttons"):
                yield Button("Cancel", id="wiz-s-cancel")
                yield Button("Save Script", variant="primary", id="wiz-s-save")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "wiz-s-cancel":
            self.dismiss(None)
            return

        name = self.query_one("#wiz-s-name", Input).value.strip()
        file_path_raw = self.query_one("#wiz-s-path", Input).value.strip()
        pasted = self.query_one("#wiz-code", TextArea).text.strip()
        script_type = self.query_one("#wiz-s-type", Select).value

        code = ""
        if file_path_raw:
            p = Path(clean_user_path(file_path_raw))
            if not p.exists():
                self.notify(f"File not found: {p}", severity="error")
                return
            code = p.read_text(encoding="utf-8")
            if not name:
                name = p.stem
        else:
            code = pasted

        if not name or not code.strip():
            self.notify("Script Name and code (or valid file path) are required.", severity="warning")
            return

        if script_type == "userscript" and "==UserScript==" not in code:
            code = (
                "// ==UserScript==\n"
                f"// @name         {name}\n"
                "// @namespace    https://github.com/owlshul/owlbox\n"
                "// @version      1.0\n"
                "// @match        *://*/*\n"
                "// @grant        none\n"
                "// ==/UserScript==\n\n"
                + code
                + "\n"
            )

        out_path = save_user_script(name, code)
        self.dismiss(out_path)
