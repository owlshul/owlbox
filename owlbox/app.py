"""Main Textual full-screen TUI application for OwlBox."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import (
    Button,
    Checkbox,
    Footer,
    Header,
    Input,
    Label,
    ListItem,
    ListView,
    RichLog,
    Select,
    Static,
    TextArea,
)

from owlbox.js_tools import (
    BrowserScript,
    copy_to_clipboard,
    discover_browser_scripts,
    to_single_line_bookmarklet,
    to_userscript,
)
from owlbox.registry import (
    ToolOption,
    ToolSpec,
    build_argv,
    discover_tools,
    format_command_preview,
    load_state,
    save_state,
)
from owlbox.runner import StreamRunner
from owlbox.wizard import AddScriptModal, AddToolModal


class NavItem(ListItem):
    """ListView item tagged with a tool or browser script reference."""

    def __init__(self, label: str, kind: str, item_id: str) -> None:
        super().__init__(Static(label))
        self.kind = kind  # "header" | "tool" | "script"
        self.item_id = item_id
        if kind == "header":
            self.add_class("section-header")
            self.disabled = True


class OwlBoxApp(App[None]):
    """Unified, plugin-driven TUI hub for local CLI tools and browser scripts."""

    CSS_PATH = "styles.tcss"
    TITLE = "OwlBox"
    SUB_TITLE = "Tools · Bookmarklets · Userscripts"

    BINDINGS = [
        Binding("ctrl+r", "run_current", "Run"),
        Binding("/", "focus_search", "Search"),
        Binding("a", "add_tool", "Add Tool"),
        Binding("b", "add_script", "Add Script"),
        Binding("r", "reload_all", "Reload"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, initial_files: list[str] | None = None) -> None:
        super().__init__()
        self.initial_files = initial_files or []
        self.tools: dict[str, ToolSpec] = {}
        self.scripts: dict[str, BrowserScript] = {}
        self.state: dict[str, dict[str, Any]] = load_state()
        self.active_kind: str | None = None
        self.active_id: str | None = None
        self.active_script_view: str = "bookmarklet"  # bookmarklet | userscript | raw
        self._runner = StreamRunner()
        self._run_task: asyncio.Task[None] | None = None

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Horizontal(id="main-layout"):
            with Vertical(id="sidebar"):
                yield Input(placeholder="/ Search tools & scripts...", id="search-input")
                yield ListView(id="nav-list")
                with Horizontal(id="sidebar-actions"):
                    yield Button("+ Tool", id="btn-add-tool", variant="default")
                    yield Button("+ Script", id="btn-add-script", variant="default")
            with Vertical(id="content-pane"):
                with Vertical(id="item-header"):
                    yield Static("Select a tool or script from the sidebar", id="item-title")
                    yield Static("", id="item-meta")
                    yield Static("", id="item-desc")

                # Tool pane
                with Vertical(id="tool-pane", classes="hidden"):
                    yield VerticalScroll(id="tool-form-scroll")
                    yield Static("", id="cmd-preview")
                    with Horizontal(id="tool-actions"):
                        yield Button("▶ Run (Ctrl+R)", id="btn-run", variant="success")
                        yield Button("⏹ Stop", id="btn-stop", variant="error", disabled=True)
                        yield Button("Copy Cmd", id="btn-copy-cmd", variant="default")
                        yield Button("Reset", id="btn-reset", variant="default")
                        yield Button("Clear Log", id="btn-clear-log", variant="default")
                    yield Static("Output", id="output-header")
                    yield RichLog(id="output-log", wrap=True, highlight=True, markup=False)

                # Browser script pane
                with Vertical(id="script-pane", classes="hidden"):
                    with Horizontal(id="script-actions"):
                        yield Button("Copy Bookmarklet (1-line)", id="btn-copy-bm", variant="success")
                        yield Button("Copy Userscript (Tampermonkey)", id="btn-copy-us", variant="primary")
                        yield Button("Copy Raw JS", id="btn-copy-raw", variant="default")
                    with Horizontal(id="script-preview-tabs"):
                        yield Button("View Bookmarklet", id="btn-view-bm", variant="primary")
                        yield Button("View Userscript", id="btn-view-us", variant="default")
                        yield Button("View Raw", id="btn-view-raw", variant="default")
                    yield TextArea("", id="script-preview", read_only=True)
        yield Footer()

    def on_mount(self) -> None:
        self._load_registry()
        self._populate_sidebar()

        # Pre-select PDF watermark remover if dropped files are PDFs, else first tool
        if self.initial_files:
            first = self.initial_files[0]
            if first.lower().endswith(".pdf") and "pdf-watermark-remover" in self.tools:
                self._select_item("tool", "pdf-watermark-remover")
                self._prefill_first_path(" ".join(f'"{p}"' for p in self.initial_files))
                return
            if "yt-lecture-notes" in self.tools:
                self._select_item("tool", "yt-lecture-notes")
                self._prefill_first_path(first)
                return

        if self.tools:
            first_tool = next(iter(self.tools.keys()))
            self._select_item("tool", first_tool)
        elif self.scripts:
            first_script = next(iter(self.scripts.keys()))
            self._select_item("script", first_script)

    def _load_registry(self) -> None:
        self.tools = {t.id: t for t in discover_tools()}
        self.scripts = {s.id: s for s in discover_browser_scripts()}

    def _populate_sidebar(self, query: str = "") -> None:
        nav = self.query_one("#nav-list", ListView)
        nav.clear()
        q = query.strip().lower()

        grouped_tools: dict[str, list[ToolSpec]] = {}
        for tool in self.tools.values():
            if q and q not in tool.name.lower() and q not in tool.description.lower() and q not in tool.category.lower():
                continue
            grouped_tools.setdefault(tool.category, []).append(tool)

        for cat in sorted(grouped_tools.keys()):
            nav.append(NavItem(f"── {cat.upper()} ──", "header", f"hdr-{cat}"))
            for tool in sorted(grouped_tools[cat], key=lambda t: t.name.lower()):
                badge = "★" if tool.is_user else "•"
                nav.append(NavItem(f" {badge} {tool.name}", "tool", tool.id))

        matching_scripts = [
            s
            for s in self.scripts.values()
            if not q or q in s.name.lower() or q in s.description.lower() or q in s.path.name.lower()
        ]
        if matching_scripts:
            nav.append(NavItem("── BROWSER SCRIPTS ──", "header", "hdr-browser"))
            for s in matching_scripts:
                tag = "[US]" if s.is_userscript else "[JS]"
                nav.append(NavItem(f" {tag} {s.name}", "script", s.id))

    def _select_item(self, kind: str, item_id: str) -> None:
        self.active_kind = kind
        self.active_id = item_id

        tool_pane = self.query_one("#tool-pane")
        script_pane = self.query_one("#script-pane")

        if kind == "tool" and item_id in self.tools:
            tool_pane.remove_class("hidden")
            script_pane.add_class("hidden")
            self._render_tool(self.tools[item_id])
        elif kind == "script" and item_id in self.scripts:
            script_pane.remove_class("hidden")
            tool_pane.add_class("hidden")
            self._render_script(self.scripts[item_id])

    def _render_tool(self, spec: ToolSpec) -> None:
        self.query_one("#item-title", Static).update(spec.name)
        src_badge = f"Source: {spec.source_path}" if spec.source_path else ""
        self.query_one("#item-meta", Static).update(f"Category: {spec.category}  |  Mode: {spec.mode}  |  {src_badge}")
        self.query_one("#item-desc", Static).update(spec.description)

        form = self.query_one("#tool-form-scroll", VerticalScroll)
        form.remove_children()
        saved = self.state.get(spec.id, {})

        for opt in spec.options:
            val = saved.get(opt.id, opt.default)
            wid = self._opt_widget_id(opt.id)
            row = Vertical(classes="field-row")
            form.mount(row)

            if opt.type == "bool":
                row.mount(Checkbox(opt.label, value=bool(val), id=wid))
            elif opt.type == "multiselect":
                row.mount(Label(opt.label, classes="field-label"))
                ms_row = Horizontal(classes="multiselect-row")
                row.mount(ms_row)
                selected = set(val) if isinstance(val, (list, tuple, set)) else set()
                for choice in opt.choices:
                    ms_row.mount(
                        Checkbox(choice.upper(), value=(choice in selected), id=f"{wid}__opt__{choice}")
                    )
            elif opt.type == "select":
                row.mount(Label(opt.label, classes="field-label"))
                opts = [(c, c) for c in opt.choices]
                default_val = str(val) if val is not None and str(val) in opt.choices else (opt.choices[0] if opt.choices else Select.BLANK)
                row.mount(Select(opts, value=default_val, allow_blank=False, id=wid))
            else:
                req_tag = " *" if opt.required else ""
                row.mount(Label(f"{opt.label}{req_tag}", classes="field-label"))
                row.mount(
                    Input(
                        value="" if val is None else str(val),
                        placeholder=opt.placeholder,
                        id=wid,
                    )
                )

            if opt.help:
                row.mount(Static(opt.help, classes="field-help"))

        self.call_after_refresh(self._update_command_preview)

    def _render_script(self, script: BrowserScript) -> None:
        self.query_one("#item-title", Static).update(script.name)
        kind_label = "Userscript (Tampermonkey/Greasemonkey)" if script.is_userscript else "Console / Bookmarklet JS"
        matches = ", ".join(script.match_patterns[:3])
        self.query_one("#item-meta", Static).update(
            f"{kind_label}  |  v{script.version}  |  Match: {matches}  |  {script.path.name}"
        )
        self.query_one("#item-desc", Static).update(script.description)
        self._refresh_script_preview()

    def _refresh_script_preview(self) -> None:
        if self.active_kind != "script" or self.active_id not in self.scripts:
            return
        script = self.scripts[self.active_id]
        area = self.query_one("#script-preview", TextArea)

        btn_bm = self.query_one("#btn-view-bm", Button)
        btn_us = self.query_one("#btn-view-us", Button)
        btn_raw = self.query_one("#btn-view-raw", Button)
        btn_bm.variant = "primary" if self.active_script_view == "bookmarklet" else "default"
        btn_us.variant = "primary" if self.active_script_view == "userscript" else "default"
        btn_raw.variant = "primary" if self.active_script_view == "raw" else "default"

        if self.active_script_view == "bookmarklet":
            bm = to_single_line_bookmarklet(script)
            area.load_text(bm)
        elif self.active_script_view == "userscript":
            area.load_text(to_userscript(script))
        else:
            area.load_text(script.source)

    def _opt_widget_id(self, opt_id: str) -> str:
        return f"opt-{opt_id}"

    def _prefill_first_path(self, path_str: str) -> None:
        if self.active_kind != "tool" or self.active_id not in self.tools:
            return
        spec = self.tools[self.active_id]
        for opt in spec.options:
            if opt.positional and opt.type in ("path", "file", "dir"):
                try:
                    self.query_one(f"#{self._opt_widget_id(opt.id)}", Input).value = path_str
                    self._update_command_preview()
                except Exception:
                    pass
                break

    def _collect_form_values(self, spec: ToolSpec) -> dict[str, Any]:
        values: dict[str, Any] = {}
        for opt in spec.options:
            wid = self._opt_widget_id(opt.id)
            if opt.type == "bool":
                try:
                    values[opt.id] = self.query_one(f"#{wid}", Checkbox).value
                except Exception:
                    values[opt.id] = bool(opt.default)
            elif opt.type == "multiselect":
                selected = []
                for choice in opt.choices:
                    try:
                        if self.query_one(f"#{wid}__opt__{choice}", Checkbox).value:
                            selected.append(choice)
                    except Exception:
                        pass
                values[opt.id] = selected
            elif opt.type == "select":
                try:
                    v = self.query_one(f"#{wid}", Select).value
                    values[opt.id] = str(v) if v != Select.BLANK else opt.default
                except Exception:
                    values[opt.id] = opt.default
            else:
                try:
                    values[opt.id] = self.query_one(f"#{wid}", Input).value.strip()
                except Exception:
                    values[opt.id] = ""
        return values

    def _update_command_preview(self) -> None:
        if self.active_kind != "tool" or self.active_id not in self.tools:
            return
        spec = self.tools[self.active_id]
        values = self._collect_form_values(spec)
        argv = build_argv(spec, values)
        self.query_one("#cmd-preview", Static).update(f"$ {format_command_preview(argv)}")

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "search-input":
            self._populate_sidebar(event.value)
        elif event.input.id and event.input.id.startswith("opt-"):
            self._update_command_preview()

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        if event.checkbox.id and event.checkbox.id.startswith("opt-"):
            self._update_command_preview()

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id and event.select.id.startswith("opt-"):
            self._update_command_preview()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        item = event.item
        if isinstance(item, NavItem) and item.kind in ("tool", "script"):
            self._select_item(item.kind, item.item_id)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-add-tool":
            self.action_add_tool()
        elif bid == "btn-add-script":
            self.action_add_script()
        elif bid == "btn-run":
            self.action_run_current()
        elif bid == "btn-stop":
            self._stop_running()
        elif bid == "btn-copy-cmd":
            self._copy_current_command()
        elif bid == "btn-reset":
            self._reset_current_tool()
        elif bid == "btn-clear-log":
            self.query_one("#output-log", RichLog).clear()
        elif bid == "btn-copy-bm":
            self._copy_script("bookmarklet")
        elif bid == "btn-copy-us":
            self._copy_script("userscript")
        elif bid == "btn-copy-raw":
            self._copy_script("raw")
        elif bid == "btn-view-bm":
            self.active_script_view = "bookmarklet"
            self._refresh_script_preview()
        elif bid == "btn-view-us":
            self.active_script_view = "userscript"
            self._refresh_script_preview()
        elif bid == "btn-view-raw":
            self.active_script_view = "raw"
            self._refresh_script_preview()

    def _copy_current_command(self) -> None:
        if self.active_kind != "tool" or self.active_id not in self.tools:
            return
        spec = self.tools[self.active_id]
        cmd_str = format_command_preview(build_argv(spec, self._collect_form_values(spec)))
        ok, msg = copy_to_clipboard(cmd_str)
        self.notify(msg, severity="information" if ok else "error")

    def _reset_current_tool(self) -> None:
        if self.active_kind != "tool" or self.active_id not in self.tools:
            return
        self.state.pop(self.active_id, None)
        save_state(self.state)
        self._render_tool(self.tools[self.active_id])
        self.notify("Reset options to defaults.")

    def _copy_script(self, mode: str) -> None:
        if self.active_kind != "script" or self.active_id not in self.scripts:
            return
        script = self.scripts[self.active_id]
        if mode == "bookmarklet":
            payload = to_single_line_bookmarklet(script)
            label = "1-line Bookmarklet"
        elif mode == "userscript":
            payload = to_userscript(script)
            label = "Userscript"
        else:
            payload = script.source
            label = "Raw JS"

        ok, msg = copy_to_clipboard(payload)
        self.notify(f"{label}: {msg}" if ok else msg, severity="information" if ok else "error")

    def action_focus_search(self) -> None:
        self.query_one("#search-input", Input).focus()

    def action_reload_all(self) -> None:
        self._load_registry()
        q = self.query_one("#search-input", Input).value
        self._populate_sidebar(q)
        self.notify(f"Reloaded {len(self.tools)} tool(s), {len(self.scripts)} script(s).")

    def action_add_tool(self) -> None:
        def _after_add(path: Path | None) -> None:
            if path:
                self._load_registry()
                self._populate_sidebar()
                self._select_item("tool", path.stem)
                self.notify(f"Added tool manifest: {path}")

        self.push_screen(AddToolModal(), _after_add)

    def action_add_script(self) -> None:
        def _after_add(path: Path | None) -> None:
            if path:
                self._load_registry()
                self._populate_sidebar()
                self.notify(f"Saved script: {path}")

        self.push_screen(AddScriptModal(), _after_add)

    def action_run_current(self) -> None:
        if self.active_kind != "tool" or self.active_id not in self.tools:
            return
        if self._runner.running:
            self.notify("A tool is already running. Stop it first.", severity="warning")
            return

        spec = self.tools[self.active_id]
        values = self._collect_form_values(spec)

        # Save last-used values persistently
        self.state[spec.id] = values
        save_state(self.state)

        argv = build_argv(spec, values)
        log = self.query_one("#output-log", RichLog)
        log.clear()
        log.write(f"▶ Running: {format_command_preview(argv)}")
        log.write("")

        self.query_one("#btn-run", Button).disabled = True
        self.query_one("#btn-stop", Button).disabled = False
        self.query_one("#output-header", Static).update("Output — Running...")

        def _on_line(line: str) -> None:
            log.write(line)

        def _on_done(rc: int, elapsed: float) -> None:
            self.query_one("#btn-run", Button).disabled = False
            self.query_one("#btn-stop", Button).disabled = True
            status = "Completed" if rc == 0 else f"Exited ({rc})"
            self.query_one("#output-header", Static).update(f"Output — {status} in {elapsed:.1f}s")
            log.write("")
            log.write(f"[{status} in {elapsed:.1f}s]")
            self.notify(f"{spec.name}: {status} ({elapsed:.1f}s)", severity="information" if rc == 0 else "error")

        self._run_task = asyncio.create_task(
            self._runner.run(argv, cwd=spec.resolve_cwd(), on_line=_on_line, on_done=_on_done)
        )

    def _stop_running(self) -> None:
        if self._run_task and not self._run_task.done():
            self._run_task.cancel()
            self.notify("Stopping running process...", severity="warning")
