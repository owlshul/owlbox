"""Automated unit and headless Textual UI tests for OwlBox."""

from __future__ import annotations

import asyncio
import subprocess
import tempfile
import unittest
from pathlib import Path

from owlbox.app import OwlBoxApp
from owlbox.js_tools import (
    BrowserScript,
    discover_browser_scripts,
    save_user_script,
    to_single_line_bookmarklet,
    to_userscript,
)
from owlbox.registry import (
    build_argv,
    clean_user_path,
    discover_tools,
    save_user_tool,
)


class RegistryTests(unittest.TestCase):
    def test_builtin_tools_discovered(self) -> None:
        tools = {t.id: t for t in discover_tools()}
        self.assertIn("yt-lecture-notes", tools)
        self.assertIn("pdf-watermark-remover", tools)

    def test_clean_user_path(self) -> None:
        self.assertEqual(clean_user_path("'/tmp/my book.pdf'"), "/tmp/my book.pdf")
        self.assertEqual(clean_user_path('/tmp/my\\ book.pdf'), "/tmp/my book.pdf")

    def test_build_argv_watermark_remover(self) -> None:
        tools = {t.id: t for t in discover_tools()}
        spec = tools["pdf-watermark-remover"]
        argv = build_argv(
            spec,
            {
                "inputs": '"/tmp/lehs2dd"',
                "output": "/tmp/out.pdf",
                "title": "History Part II",
                "author": "NCERT",
                "no_bookmarks": True,
                "strip_annots": False,
                "force_legacy": True,
            },
        )
        self.assertIn("-o", argv)
        self.assertIn("/tmp/out.pdf", argv)
        self.assertIn("--title", argv)
        self.assertIn("History Part II", argv)
        self.assertIn("--no-bookmarks", argv)
        self.assertNotIn("--strip-annots", argv)
        self.assertIn("--force-legacy", argv)
        self.assertEqual(argv[-1], "/tmp/lehs2dd")

    def test_save_and_load_user_tool(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            user_dir = Path(td)
            saved = save_user_tool(
                {
                    "id": "demo-tool",
                    "name": "Demo Tool",
                    "category": "Custom",
                    "description": "Test",
                    "python": "python3",
                    "script": "/tmp/demo.py",
                    "options": [],
                },
                user_dir=user_dir,
            )
            self.assertTrue(saved.exists())
            loaded = {t.id: t for t in discover_tools(user_dir=user_dir)}
            self.assertIn("demo-tool", loaded)


class BrowserScriptTests(unittest.TestCase):
    def test_bookmarklet_and_userscript_conversion(self) -> None:
        sample = BrowserScript(
            id="demo",
            name="Demo Reader",
            description="Highlights links",
            path=Path("demo.js"),
            source=(
                "// Line comment with https://example.com\n"
                "const url = 'https://example.com/a';\n"
                "const rx = /[\\\\/:*?\"<>|]/g;\n"
                "const msg = `hi ${true ? `world` : 'x'}`;\n"
                "/* block comment */\n"
                "console.log(url, rx, msg);\n"
            ),
            is_userscript=False,
            match_patterns=["*://*/*"],
        )
        bm = to_single_line_bookmarklet(sample)
        self.assertTrue(bm.startswith("javascript:(function(){"))
        self.assertNotIn("\n", bm)

        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tf:
            tf.write(bm[len("javascript:") :])
            tp = Path(tf.name)
        res = subprocess.run(["node", "--check", str(tp)], capture_output=True, text=True)
        tp.unlink()
        self.assertEqual(res.returncode, 0, res.stderr)

        us = to_userscript(sample)
        self.assertIn("// ==UserScript==", us)
        self.assertIn("@name         Demo Reader", us)
        self.assertIn("// ==/UserScript==", us)

    def test_save_user_script(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = save_user_script("My Helper", "console.log('ok');", user_dir=Path(td))
            self.assertTrue(out.exists())
            found = discover_browser_scripts(extra_dirs=[Path(td)])
            self.assertTrue(any(s.name == "My Helper" for s in found))


class TextualAppTests(unittest.TestCase):
    def test_headless_app_mounts_and_switches_items(self) -> None:
        async def _run() -> None:
            app = OwlBoxApp()
            async with app.run_test() as pilot:
                await pilot.pause()
                self.assertIn("yt-lecture-notes", app.tools)
                self.assertIn("pdf-watermark-remover", app.tools)
                app._select_item("tool", "pdf-watermark-remover")
                await pilot.pause()
                preview = str(app.query_one("#cmd-preview").content)
                self.assertIn("remove_watermark.py", preview)
                if app.scripts:
                    first_script = next(iter(app.scripts.keys()))
                    app._select_item("script", first_script)
                    await pilot.pause()
                    self.assertTrue(app.query_one("#script-preview").text.startswith("javascript:"))

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
