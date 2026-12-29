# OwlBox

A single, open, plugin-driven **Textual TUI hub** (plus a macOS **`/Applications/OwlBox.app`** icon) for your local CLI tools, bookmarklets, and userscripts.

## Included Out of the Box

1. **Lecture Notes Extractor** ([`tools/yt_lecture_notes.yaml`](tools/yt_lecture_notes.yaml)) — All options for [`owlshul/yt-lecture-notes`](https://github.com/owlshul/yt-lecture-notes) (local video / YouTube URL, output folder, `pdf`/`pptx`, composite mode, FPS, max body ratio, min slide sec, ink-loss threshold, `--repack`).
2. **PDF Watermark Remover & Merger** ([`tools/pdf_watermark_remover.yaml`](tools/pdf_watermark_remover.yaml)) — All options for [`owlshul/pdf-watermark-remover`](https://github.com/owlshul/pdf-watermark-remover) (single PDF or chapter folder merge, `-o`, `--title`, `--author`, `--no-bookmarks`, `--strip-annots`, `--force-legacy`).
3. **Browser Scripts (Bookmarklets & Userscripts)** — Auto-discovers `.js` and `.user.js` files from:
   - `~/Downloads/Code Projects/Browser_Scripts/`
   - `~/.config/owlbox/scripts/`
   - `./scripts/`
   And gives you **one-click copy** to clipboard for:
   - **Single-line Bookmarklet** (`javascript:(function(){...})();void(0);`) — safely strips comments & collapses newlines while preserving strings, URLs, regexes, and nested template literals.
   - **Userscript** (Tampermonkey / Greasemonkey / Violentmonkey) — copies verbatim if it has `==UserScript==`, or auto-wraps plain JS with a userscript metadata header.
   - **Raw Console JS** — for DevTools Console.

## Launch

- **Spotlight / Finder:** Open **`OwlBox.app`** from `/Applications` (you can also drag a PDF or video onto the icon).
- **Terminal:**
  ```bash
  owlbox
  ```

### Keyboard Shortcuts

| Key | Action |
| --- | --- |
| `Ctrl+R` | Run selected tool |
| `/` | Focus search bar |
| `a` | Add a new CLI tool (`~/.config/owlbox/tools/*.yaml`) |
| `b` | Add a new browser bookmarklet / userscript (`~/.config/owlbox/scripts/`) |
| `r` | Reload all tools & scripts |
| `q` | Quit |

## Extending OwlBox

- **Add a CLI tool:** Press `a` in the TUI, or drop a `.yaml` manifest in `tools/` or `~/.config/owlbox/tools/`.
- **Add a browser script:** Press `b` in the TUI, or drop any `.js` / `.user.js` file in `~/.config/owlbox/scripts/` or `~/Downloads/Code Projects/Browser_Scripts/`.

## Setup / Rebuild `.app`

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
bash scripts/build_app.sh
```
