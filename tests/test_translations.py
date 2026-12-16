"""Translations: en == strings.json, nl has the same keys and placeholders."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

COMP = Path(__file__).parent.parent / "custom_components" / "monitor_for_cloudflare"


def flatten(data: Any, prefix: str = "") -> dict[str, str]:
    """Flatten nested dicts to dotted keys."""
    out: dict[str, str] = {}
    for key, value in data.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            out.update(flatten(value, path))
        else:
            out[path] = value
    return out


def test_translations() -> None:
    """Same keys, same placeholders, no untranslated copies."""
    strings = json.loads((COMP / "strings.json").read_text())
    en = json.loads((COMP / "translations" / "en.json").read_text())
    nl = json.loads((COMP / "translations" / "nl.json").read_text())
    assert strings == en
    flat_en, flat_nl = flatten(en), flatten(nl)
    assert flat_en.keys() == flat_nl.keys()
    for key, text in flat_en.items():
        assert set(re.findall(r"{\w+}", text)) == set(
            re.findall(r"{\w+}", flat_nl[key])
        ), key


def test_icons_cover_entities() -> None:
    """Every translated entity has an icon."""
    strings = json.loads((COMP / "strings.json").read_text())["entity"]
    icons = json.loads((COMP / "icons.json").read_text())["entity"]
    for platform, entities in strings.items():
        assert set(entities) == set(icons[platform]), platform
