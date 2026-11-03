from __future__ import annotations

import json
from pathlib import Path

from app import config

_DEFAULT_JSON = Path(__file__).parent.parent / "teams.json"
_USER_JSON = config.DATA_DIR / "teams.json"


def _load_json(path: Path) -> tuple[list[dict], Path] | None:
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    markets = [m for m in data if isinstance(m, dict) and "nfl" in m]
    return (markets, path.parent) if markets else None


def _load_markets() -> tuple[list[dict], Path]:
    return (
        _load_json(_USER_JSON)
        or _load_json(_DEFAULT_JSON)
        or ([], Path(__file__).parent.parent)
    )


MARKETS: list[dict]
ICONS_BASE: Path
MARKETS, ICONS_BASE = _load_markets()

SPORTS: list[str] = ["nfl"] + sorted({
    k for m in MARKETS for k in m if k != "nfl"
})


# --- Historical aliases -----------------------------------------------------

_ALIASES_DEFAULT = Path(__file__).parent.parent / "team_aliases.json"
_ALIASES_USER = config.DATA_DIR / "team_aliases.json"

# (display_name, target market, years or "")
Alias = tuple[str, dict, str]


def _load_aliases() -> dict[str, list[Alias]]:
    raw: dict = {}
    for path in (_ALIASES_USER, _ALIASES_DEFAULT):
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                print(f"[teams] could not read {path}: {e}")
                continue
            if isinstance(data, dict):
                raw = data
                break
    out: dict[str, list[Alias]] = {}
    warned: set[tuple[str, str]] = set()
    for sport, entries in raw.items():
        if not isinstance(entries, list):
            continue
        for e in entries:
            if not isinstance(e, dict) or not e.get("name") or not e.get("to"):
                continue
            matches = [m for m in MARKETS if m.get(sport) == e["to"]]
            if not matches:
                print(f"[teams] unresolved alias {sport}: {e['name']!r} -> {e['to']!r}; dropped")
                continue
            if len(matches) > 1 and (sport, e["to"]) not in warned:
                warned.add((sport, e["to"]))
                print(f"[teams] {sport}: {e['to']!r} matches {len(matches)} markets; using first")
            out.setdefault(sport, []).append((e["name"], matches[0], str(e.get("years", ""))))
    return out


ALIASES: dict[str, list[Alias]] = _load_aliases()
