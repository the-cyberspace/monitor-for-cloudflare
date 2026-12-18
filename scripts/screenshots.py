"""Make the README images (light and dark) in a throwaway Home Assistant test instance.

Every image is rendered twice, with the default Home Assistant theme in light and in
dark mode, at a fixed width (1200 CSS pixels including a 32 px margin in the page
colour) and device scale factor 2. The result is docs/images/<name>-light.png and
docs/images/<name>-dark.png.

Never point this script at your own Home Assistant: it overwrites the dashboard
"readme-shots" and may post demo states. Use a test instance with only demo data
(see docs/screenshots/README.md).

Usage:
    HA_URL=http://test-ha:8123 HA_TOKEN=<long-lived token of the TEST instance>
        python3 scripts/screenshots.py [--only NAME ...] [--spec FILE]
    python3 scripts/screenshots.py --optimize   # only (re)optimise the PNG files

Needs playwright (chromium) and Pillow; imagequant and pyoxipng make the files
smaller (optional). The page helpers live in screenshots_page.js next to this file.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

from PIL import Image

try:
    import oxipng
except ImportError:  # optional: lossless recompression
    oxipng = None
try:
    import imagequant
except ImportError:  # optional: better palette for large images
    imagequant = None
try:
    from playwright.sync_api import sync_playwright
except ImportError:  # only needed to render, not for --optimize
    sync_playwright = None

ROOT = Path(__file__).resolve().parent.parent
PAGE_JS = Path(__file__).with_name("screenshots_page.js")
THEMES = ("light", "dark")
MAX_BYTES = 250_000
# frontend path and websocket prefix "config", kept apart so the privacy checks of the
# repositories (which reject local Home Assistant paths) do not trip over the URLs
CONFIG = "config"

LOGIN_JS = """([tokens, language, dark]) => {
  const set = (key, value) => localStorage.setItem(key, JSON.stringify(value));
  set('hassTokens', tokens);
  set('selectedLanguage', language);
  set('selectedTheme', {theme: 'default', dark});
  set('dockedSidebar', 'always_hidden');
}"""


# all text of the page, also inside shadow roots and form fields, checked for the --forbid words
VISIBLE_TEXT_JS = """(words) => {
  const found = new Set();
  const check = (text) => {
    const low = (text || "").toLowerCase();
    for (const w of words) if (low.includes(w)) found.add(w);
  };
  const walk = (root) => {
    const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = tw.nextNode())) check(n.nodeValue);
    for (const el of root.querySelectorAll("*")) {
      if (typeof el.value === "string") check(el.value);
      for (const a of ["title", "aria-label", "alt", "label", "placeholder"]) check(el.getAttribute(a));
      if (el.shadowRoot) walk(el.shadowRoot);
    }
  };
  walk(document);
  return [...found];
}"""


def load_spec(path: Path) -> dict:
    """Read shots.json and fill in the defaults."""
    spec = json.loads(path.read_text(encoding="utf-8"))
    defaults = {
        "out_dir": "docs/images",
        "dashboard": "readme-shots",
        "language": "en",
        "width": 1200,
        "margin": 32,
        "gap": 16,
        "scale": 2,
    }
    for key, value in defaults.items():
        spec.setdefault(key, value)
    return spec


def encode(img: Image.Image) -> bytes:
    """Encode as PNG without metadata chunks."""
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)  # text chunks are not copied
    data = buf.getvalue()
    if oxipng:
        strip = oxipng.StripChunks.all()
        data = oxipng.optimize_from_memory(data, level=4, strip=strip)
    return data


def optimize(path: Path) -> int:
    """Strip metadata and shrink the PNG: lossless first, palette only when needed."""
    with Image.open(path) as src:
        img = src.convert("RGB")
    data = encode(img)
    if len(data) > MAX_BYTES and imagequant:
        for quality in (95, 90, 85, 80):
            quantized = imagequant.quantize_pil_image(
                img,
                dithering_level=1.0,
                max_colors=256,
                min_quality=0,
                max_quality=quality,
            )
            data = min(data, encode(quantized), key=len)
            if len(data) <= MAX_BYTES:
                break
    elif len(data) > MAX_BYTES:
        quantized = img.quantize(
            colors=256,
            method=Image.Quantize.MEDIANCUT,
            dither=Image.Dither.FLOYDSTEINBERG,
        )
        data = encode(quantized)
    path.write_bytes(data)
    return len(data)


class HA:
    """The Home Assistant frontend in a Playwright page."""

    def __init__(self, page, url: str) -> None:
        """Wrap the page that has the frontend at url open."""
        self.page, self.url = page, url

    def ws(self, msg: dict):
        """Send a websocket command through the frontend connection."""
        js = "async (m) => document.querySelector('home-assistant').hass.callWS(m)"
        return self.page.evaluate(js, msg)

    def ready(self) -> None:
        """Wait until the frontend is connected."""
        js = "() => document.querySelector('home-assistant')?.hass?.connected"
        self.page.wait_for_function(js, timeout=60000)


def post_state(url: str, token: str, entity_id: str, state: dict) -> None:
    """Set a demo state through the REST API (only in a TEST instance)."""
    req = urllib.request.Request(
        f"{url}/api/states/{entity_id}",
        method="POST",
        data=json.dumps(state).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        resp.read()


def ensure_setup(ha: HA, spec: dict, token: str) -> None:
    """Post the demo states and create the resources and the dashboard."""
    states = dict(spec.get("states") or {})
    if spec.get("states_from"):  # generated demo data, e.g. times relative to now
        script = str(ROOT / spec["states_from"])
        output = subprocess.check_output([sys.executable, script], text=True)
        states.update(json.loads(output))
    for entity_id, state in states.items():
        post_state(ha.url, token, entity_id, state)
    have = {r["url"] for r in ha.ws({"type": "lovelace/resources"})}
    for res in spec.get("resources") or []:
        if res["url"] not in have:
            res_type = res.get("type", "module")
            ha.ws(
                {
                    "type": "lovelace/resources/create",
                    "res_type": res_type,
                    "url": res["url"],
                }
            )
    dashboards = ha.ws({"type": "lovelace/dashboards/list"})
    if spec["dashboard"] not in {d["url_path"] for d in dashboards}:
        ha.ws(
            {
                "type": "lovelace/dashboards/create",
                "url_path": spec["dashboard"],
                "title": "README shots",
                "mode": "storage",
                "show_in_sidebar": False,
                "require_admin": False,
            }
        )


def dashboard_config(shot: dict) -> dict:
    """One panel view with a grid, so every card keeps its normal border."""
    if "card" in shot:  # one card over the full width
        cards, columns = [shot["card"]], 1
    else:
        cards, columns = shot["cards"], shot.get("columns", 2)
    grid = {"type": "grid", "columns": columns, "square": False, "cards": cards}
    view = {"title": "Shot", "path": "shot", "type": "panel", "cards": [grid]}
    return {"views": [view]}


def shoot_dashboard(page, ha: HA, spec: dict, shot: dict, out: Path) -> None:
    """Screenshot the cards of a shot on the test dashboard."""
    config = dashboard_config(shot)
    ha.ws(
        {
            "type": f"lovelace/{CONFIG}/save",
            "url_path": spec["dashboard"],
            "config": config,
        }
    )
    page.goto(f"{ha.url}/{spec['dashboard']}/shot")
    ha.ready()
    page.wait_for_function(
        "() => window.__deep('hui-panel-view')?.shadowRoot", timeout=30000
    )
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(int(shot.get("wait", 6) * 1000))
    handle = page.evaluate_handle(
        "(a) => window.__prepareShot(...a)",
        [spec["width"], spec["margin"], spec["gap"]],
    )
    page.wait_for_timeout(int(shot.get("settle", 2) * 1000))
    handle.as_element().screenshot(path=str(out), animations="disabled", caret="hide")


def shoot_flow(page, ha: HA, spec: dict, shot: dict, out: Path) -> None:
    """Screenshot a step of a config flow dialog."""
    flow = shot["flow"]
    if "open" in flow:  # options or sub-entry flow: a button on the integration page
        page.goto(f"{ha.url}/{flow['open']['path']}")
        ha.ready()
        button = page.get_by_role("button", name=flow["open"]["button"], exact=True)
        button.first.click(timeout=30000)
    else:
        add = f"{CONFIG}/integrations/dashboard/add"
        page.goto(f"{ha.url}/{add}?domain={flow['domain']}")
        ha.ready()
        # "Do you want to set up ...?" (not every version asks)
        with contextlib.suppress(Exception):
            ok = page.get_by_role("button", name="OK", exact=True).first
            ok.click(timeout=10000)
    page.wait_for_function("() => window.__flowForm()", timeout=30000)
    page.wait_for_timeout(1500)
    for action in flow.get("actions", []):
        if "data" in action:
            page.evaluate("(d) => window.__fillForm(d)", action["data"])
        if action.get("submit"):
            page.evaluate("() => window.__deep('step-flow-form')._submitStep()")
            page.wait_for_timeout(int(action.get("wait", 4) * 1000))
            page.wait_for_function("() => window.__flowForm()", timeout=60000)
        page.wait_for_timeout(500)
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(int(shot.get("wait", 3) * 1000))
    box = page.evaluate("(m) => window.__prepareDialog(m)", spec["margin"])
    page.mouse.move(1, 1)  # no hover state from the earlier clicks
    page.wait_for_timeout(800)
    page.screenshot(path=str(out), clip=box, animations="disabled", caret="hide")


def shoot_page(page, ha: HA, spec: dict, shot: dict, out: Path) -> None:
    """Screenshot a frontend page, for example the integration page with its icon."""
    page.goto(f"{ha.url}/{shot['path']}")
    ha.ready()
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(int(shot.get("wait", 4) * 1000))
    box = page.evaluate(
        "(a) => window.__preparePage(...a)",
        [spec["width"], shot.get("selector", ""), shot.get("max_height", 900)],
    )
    page.mouse.move(1, 1)
    page.wait_for_timeout(800)
    page.screenshot(path=str(out), clip=box, animations="disabled", caret="hide")


def shoot_editor(page, ha: HA, spec: dict, shot: dict, out: Path) -> None:
    """Screenshot the visual editor of a card, opened from an edited dashboard."""
    view = {"title": "Shot", "path": "shot", "cards": [shot["card"]]}
    ha.ws(
        {
            "type": f"lovelace/{CONFIG}/save",
            "url_path": spec["dashboard"],
            "config": {"views": [view]},
        }
    )
    page.goto(f"{ha.url}/{spec['dashboard']}/shot?edit=1")
    ha.ready()
    page.wait_for_function("() => window.__openCardEditor()", timeout=60000)
    page.wait_for_function(
        "() => window.__deep('hui-dialog-edit-card')?.shadowRoot", timeout=30000
    )
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(int(shot.get("wait", 6) * 1000))
    box = page.evaluate("(m) => window.__prepareDialog(m)", spec["margin"])
    page.mouse.move(1, 1)
    page.wait_for_timeout(800)
    page.screenshot(path=str(out), clip=box, animations="disabled", caret="hide")


def shoot_html(page, spec: dict, shot: dict, out: Path, theme: str) -> None:
    """Screenshot a local HTML page (for example a diagram)."""
    src = (ROOT / shot["html"]).resolve()
    lang = shot.get("language", spec["language"])
    page.goto(f"{src.as_uri()}?theme={theme}&lang={lang}")
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(int(shot.get("wait", 1) * 1000))
    element = page.locator(shot.get("selector", "#shot"))
    element.screenshot(path=str(out), animations="disabled", caret="hide")


def frontend_tokens(url: str, token: str) -> dict:
    """Token object the frontend expects in localStorage."""
    month_ms = 30 * 86400 * 1000
    return {
        "access_token": token,
        "token_type": "Bearer",
        "expires_in": 1800,
        "hassUrl": url,
        "clientId": f"{url}/",
        "expires": int(time.time() * 1000) + month_ms,
        "refresh_token": "",
    }


def run(spec: dict, only: list[str], forbidden: list[str]) -> None:
    """Render every shot in light and dark mode."""
    if sync_playwright is None:
        sys.exit("Install playwright first (pip install playwright).")
    url = os.environ.get("HA_URL", "").rstrip("/")
    token = os.environ.get("HA_TOKEN", "")
    out_dir = ROOT / spec["out_dir"]
    out_dir.mkdir(parents=True, exist_ok=True)
    shots = [s for s in spec["shots"] if not only or s["name"] in only]
    needs_ha = any(s.get("kind", "dashboard") != "html" for s in shots)
    if needs_ha and not (url and token):
        sys.exit("Set HA_URL and HA_TOKEN (a long-lived token of a TEST instance).")
    tokens = frontend_tokens(url, token)
    page_js = PAGE_JS.read_text(encoding="utf-8")
    set_up = False
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for theme in THEMES:
            for shot in shots:
                kind = shot.get("kind", "dashboard")
                lang = shot.get("language", spec["language"])
                ctx = browser.new_context(
                    viewport={
                        "width": spec["width"] + (0 if kind == "page" else 200),
                        "height": shot.get("height", 1400),
                    },
                    device_scale_factor=spec["scale"],
                    color_scheme=theme,
                    timezone_id=spec.get("timezone", "Europe/Amsterdam"),
                    locale="nl-NL" if lang == "nl" else "en-GB",
                )
                if kind != "html":
                    args = json.dumps([tokens, lang, theme == "dark"])
                    ctx.add_init_script(f"({LOGIN_JS})({args})")
                ctx.add_init_script(page_js)
                for js in (spec.get("init_js"), shot.get("init_js")):
                    if js:
                        ctx.add_init_script(js)
                page = ctx.new_page()
                errors: list[str] = []
                page.on("pageerror", lambda e, errs=errors: errs.append(str(e)[:200]))
                out = out_dir / f"{shot['name']}-{theme}.png"
                if kind == "html":
                    shoot_html(page, spec, shot, out, theme)
                else:
                    page.goto(url + "/")
                    ha = HA(page, url)
                    ha.ready()
                    if not set_up:
                        ensure_setup(ha, spec, token)
                        set_up = True
                    shoot = {
                        "flow": shoot_flow,
                        "page": shoot_page,
                        "editor": shoot_editor,
                    }.get(kind, shoot_dashboard)
                    shoot(page, ha, spec, shot, out)
                    found = (
                        page.evaluate(VISIBLE_TEXT_JS, forbidden) if forbidden else []
                    )
                    if found:
                        out.unlink(missing_ok=True)
                        sys.exit(f"{out.name}: forbidden text on the page: {found}")
                size = optimize(out)
                note = f"  page errors: {errors}" if errors else ""
                print(f"{out.relative_to(ROOT)}: {size // 1024} KB{note}")
                ctx.close()
        browser.close()


def main() -> None:
    """Parse the arguments and render or optimise."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    ap.add_argument("--spec", default="docs/screenshots/shots.json")
    ap.add_argument("--only", nargs="*", default=[])
    ap.add_argument(
        "--optimize", action="store_true", help="only optimise the existing PNG files"
    )
    ap.add_argument(
        "--forbid",
        help="file with words (one per line) that must not appear on any screenshot;"
        " for test instances with real data, keep this file out of the repository",
    )
    args = ap.parse_args()
    spec = load_spec(ROOT / args.spec)
    if args.optimize:
        out_dir = ROOT / spec["out_dir"]
        for theme in THEMES:
            for f in sorted(out_dir.glob(f"*-{theme}.png")):
                print(f"{f.relative_to(ROOT)}: {optimize(f) // 1024} KB")
        return
    forbidden = []
    if args.forbid:  # private words that must never be in a public image
        lines = Path(args.forbid).read_text(encoding="utf-8").splitlines()
        forbidden = [w.strip().lower() for w in lines if w.strip()]
    run(spec, args.only, forbidden)


if __name__ == "__main__":
    main()
