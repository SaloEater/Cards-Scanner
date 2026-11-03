"""
Downloads team logos from ESPN CDN and saves them into images/<sport>/<snakecase_name>.png
so the Card-Scanner app picks them up automatically.

URL pattern: https://a.espncdn.com/i/teamlogos/<sport>/500/<short_name>.png

Edit the dicts below to add/remove teams or sports.

Historical franchise names from team_aliases.json are fetched from Wikipedia
(see the "Historical" section). Flags: --force re-download, --historical only
the Wikipedia part, --current only the ESPN part.
"""

import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE

# ---------------------------------------------------------------------------
# Team data: {short_espn_code: "Full Team Name"}
# ---------------------------------------------------------------------------

NFL_TEAMS = {
    "ari": "Arizona Cardinals",
    "atl": "Atlanta Falcons",
    "bal": "Baltimore Ravens",
    "buf": "Buffalo Bills",
    "car": "Carolina Panthers",
    "chi": "Chicago Bears",
    "cin": "Cincinnati Bengals",
    "cle": "Cleveland Browns",
    "dal": "Dallas Cowboys",
    "den": "Denver Broncos",
    "det": "Detroit Lions",
    "gb":  "Green Bay Packers",
    "hou": "Houston Texans",
    "ind": "Indianapolis Colts",
    "jax": "Jacksonville Jaguars",
    "kc":  "Kansas City Chiefs",
    "lv":  "Las Vegas Raiders",
    "lac": "Los Angeles Chargers",
    "lar": "Los Angeles Rams",
    "mia": "Miami Dolphins",
    "min": "Minnesota Vikings",
    "ne":  "New England Patriots",
    "no":  "New Orleans Saints",
    "nyg": "New York Giants",
    "nyj": "New York Jets",
    "phi": "Philadelphia Eagles",
    "pit": "Pittsburgh Steelers",
    "sf":  "San Francisco 49ers",
    "sea": "Seattle Seahawks",
    "tb":  "Tampa Bay Buccaneers",
    "ten": "Tennessee Titans",
    "wsh": "Washington Commanders",
}

MLB_TEAMS = {
    "ari": "Arizona Diamondbacks",
    "ath": "Athletics",
    "atl": "Atlanta Braves",
    "bal": "Baltimore Orioles",
    "bos": "Boston Red Sox",
    "chc": "Chicago Cubs",
    "chw": "Chicago White Sox",
    "cin": "Cincinnati Reds",
    "cle": "Cleveland Guardians",
    "col": "Colorado Rockies",
    "det": "Detroit Tigers",
    "hou": "Houston Astros",
    "kc":  "Kansas City Royals",
    "laa": "Los Angeles Angels",
    "lad": "Los Angeles Dodgers",
    "mia": "Miami Marlins",
    "mil": "Milwaukee Brewers",
    "min": "Minnesota Twins",
    "nym": "New York Mets",
    "nyy": "New York Yankees",
    "phi": "Philadelphia Phillies",
    "pit": "Pittsburgh Pirates",
    "sd":  "San Diego Padres",
    "sf":  "San Francisco Giants",
    "sea": "Seattle Mariners",
    "stl": "St. Louis Cardinals",
    "tb":  "Tampa Bay Rays",
    "tex": "Texas Rangers",
    "tor": "Toronto Blue Jays",
    "wsh": "Washington Nationals",
}

NBA_TEAMS = {
    "atl": "Atlanta Hawks",
    "bos": "Boston Celtics",
    "bkn": "Brooklyn Nets",
    "cha": "Charlotte Hornets",
    "chi": "Chicago Bulls",
    "cle": "Cleveland Cavaliers",
    "dal": "Dallas Mavericks",
    "den": "Denver Nuggets",
    "det": "Detroit Pistons",
    "gs": "Golden State Warriors",
    "hou": "Houston Rockets",
    "ind": "Indiana Pacers",
    "lac": "Los Angeles Clippers",
    "lal": "Los Angeles Lakers",
    "mem": "Memphis Grizzlies",
    "mia": "Miami Heat",
    "mil": "Milwaukee Bucks",
    "min": "Minnesota Timberwolves",
    "no":  "New Orleans Pelicans",
    "ny": "New York Knicks",
    "okc": "Oklahoma City Thunder",
    "orl": "Orlando Magic",
    "phx": "Phoenix Suns",
    "por": "Portland Trail Blazers",
    "phi": "Philadelphia 76ers",
    "sa": "San Antonio Spurs",
    "sac": "Sacramento Kings",
    "tor": "Toronto Raptors",
    "wsh": "Washington Wizards",
    "utah": "Utah Jazz",
}

NHL_TEAMS = {
    "ana": "Anaheim Ducks",
    "ari": "Arizona Coyotes",
    "bos": "Boston Bruins",
    "buf": "Buffalo Sabres",
    "car": "Carolina Hurricanes",
    "cbj": "Columbus Blue Jackets",
    "chi": "Chicago Blackhawks",
    "col": "Colorado Avalanche",
    "cgy": "Calgary Flames",
    "dal": "Dallas Stars",
    "det": "Detroit Red Wings",
    "fla": "Florida Panthers",
    "edm": "Edmonton Oilers",
    "la": "Los Angeles Kings",
    "min": "Minnesota Wild",
    "mtl": "Montreal Canadiens",
    "nsh": "Nashville Predators",
    "nj": "New Jersey Devils",
    "nyi": "New York Islanders",
    "nyr": "New York Rangers",
    "ott": "Ottawa Senators",
    "phi": "Philadelphia Flyers",
    "pit": "Pittsburgh Penguins",
    "sea": "Seattle Kraken",
    "sj": "San Jose Sharks",
    "stl": "St. Louis Blues",
    "tb": "Tampa Bay Lightning",
    "tor": "Toronto Maple Leafs",
    "van": "Vancouver Canucks",
    "vgk": "Vegas Golden Knights",
    "wsh": "Washington Capitals",
    "utah": "Utah Mammoth",
    "wpg": "Winnipeg Jets",
}

SOCCER_TEAMS = {
    "111": "Juventus",
    "382": "Manchester United",
    "257": "Rangers FC",
    "103": "AC Milan",
    "363": "Chelsea FC",
    "132": "FC Bayern Munchen",
    "364": "Liverpool FC",
    "83": "FC Barcelona",
    "176": "Olympique de Marselle",
    "110": "FC Internazionale Milano",
    "86": "Real Madrid FC",
    "160": "Paris Saint-Germain",
    "2790": "FC Salzburg",
    "256": "Celtic FC",
    "367": "Tottenham Hotspur",
    "1068": "Atletico de Madrid",
    "124": "Borussia Dortmund"
}

# ---------------------------------------------------------------------------
# Sport registry: {espn_sport_code: team_dict}
# ---------------------------------------------------------------------------

SPORTS = {
    "nfl": NFL_TEAMS,
    "mlb": MLB_TEAMS,
    "nba": NBA_TEAMS,
    "nhl": NHL_TEAMS,
    "soccer": SOCCER_TEAMS,
}

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

OUTPUT_DIR = Path(__file__).parent / "images"
ESPN_URL = "https://a.espncdn.com/i/teamlogos/{sport}/500/{short}.png"
DELAY_SECONDS = 0.15   # polite pause between requests
TIMEOUT = 10

# ---------------------------------------------------------------------------

def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def download_logos(force: bool = False) -> None:
    total = sum(len(teams) for teams in SPORTS.values())
    done = skipped = failed = 0

    for sport, teams in SPORTS.items():
        sport_dir = OUTPUT_DIR / sport
        sport_dir.mkdir(parents=True, exist_ok=True)

        for short, full_name in teams.items():
            dest = sport_dir / f"{_slug(full_name)}.png"

            if dest.exists() and not force:
                skipped += 1
                print(f"  skip  {sport}/{dest.name}")
                continue

            url = ESPN_URL.format(sport=sport, short=short)
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=TIMEOUT, context=_SSL_CTX) as resp:
                    dest.write_bytes(resp.read())
                print(f"  ok    {sport}/{dest.name}  ({url})")
                done += 1
            except Exception as exc:
                print(f"  FAIL  {sport}/{short} -> {full_name}: {exc}")
                failed += 1

            time.sleep(DELAY_SECONDS)

    print(f"\nDone: {done} downloaded, {skipped} skipped, {failed} failed  (total {total})")


# ---------------------------------------------------------------------------
# Historical / relocated franchises (names come from team_aliases.json)
#
# ESPN's CDN only has current teams, so these come from the English Wikipedia
# page-summary API: the "page image" of a defunct-franchise article is almost
# always its last logo. Files are saved as images/<sport>/<slug(alias name)>.png,
# which is exactly where the picker's _own_icon() looks, so a downloaded logo
# wins over the current team's logo automatically.
#
# Names whose article title differs from the alias name are mapped here.
# Names that only redirect to a *current* team's article (or to a "History of"
# page with no image) are skipped; the picker then falls back to the current
# team's logo, which is usually the same mark anyway.
# ---------------------------------------------------------------------------

ALIASES_FILE = Path(__file__).parent / "team_aliases.json"
WIKI_SUMMARY = "https://en.wikipedia.org/api/rest_v1/page/summary/{title}"
WIKI_UA = "MOB-CardScanner-logos/1.0 (sports-card scanning tool; contact via github.com/SaloEater)"
WIKI_DELAY_SECONDS = 2.0   # Wikimedia throttles bursts with HTTP 429 (two requests per logo)
WIKI_THUMB_WIDTH = 500

# alias name (as in team_aliases.json) -> Wikipedia article title
WIKI_TITLE: dict[str, str] = {
    # qualifiers: the alias file uses ASCII hyphens, Wikipedia uses en dashes
    "Washington Senators (1901-1960)": "Washington Senators (1901–1960)",
    "Washington Senators (1961-1971)": "Washington Senators (1961–1971)",
    "Winnipeg Jets (1972-1996)":       "Winnipeg Jets (1972–1996)",
    # same mark as today, so the current article is fine
    "Charlotte Hornets (1988-2002)":   "Charlotte Hornets",
    "Cleveland Browns (1946-1995)":    "Cleveland Browns",
    # disambiguated articles
    "Dallas Texans (1960)":            "Dallas Texans (NFL)",
    "Cleveland Barons":                "Cleveland Barons (NHL)",
    "Colorado Rockies":                "Colorado Rockies (NHL)",
    "New York Giants":                 "New York Giants (baseball)",
    "St. Louis Cardinals":             "St. Louis Cardinals (NFL)",
    "Utah Hockey Club":                "Utah Mammoth",
}


def _wiki_ssl_context() -> ssl.SSLContext:
    try:
        import certifi  # ships with httpx in the app venv
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return _SSL_CTX


def _current_team_names() -> set[str]:
    teams_file = Path(__file__).parent / "teams.json"
    if not teams_file.exists():
        return set()
    names: set[str] = set()
    for market in json.loads(teams_file.read_text(encoding="utf-8")):
        if isinstance(market, dict):
            names.update(v for v in market.values() if isinstance(v, str))
    return names


def _wiki_summary(title: str, ctx: ssl.SSLContext) -> dict | None:
    url = WIKI_SUMMARY.format(title=urllib.parse.quote(title.replace(" ", "_")))
    req = urllib.request.Request(url, headers={"User-Agent": WIKI_UA, "Accept": "application/json"})
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt == 1:
                time.sleep(15.0)
                continue
            if exc.code == 404:
                return None
            raise
    return None


def _thumb_url(summary: dict) -> str | None:
    thumb = (summary.get("thumbnail") or {}).get("source")
    if not thumb:
        return None
    # thumbnails look like .../thumb/<path>/320px-<file>; ask for a larger render
    return re.sub(r"/\d+px-", f"/{WIKI_THUMB_WIDTH}px-", thumb, count=1)


def download_historical_logos(force: bool = False) -> None:
    if not ALIASES_FILE.exists():
        print(f"No {ALIASES_FILE.name}; nothing historical to download")
        return
    aliases = json.loads(ALIASES_FILE.read_text(encoding="utf-8"))
    current = _current_team_names()
    ctx = _wiki_ssl_context()
    done = skipped = failed = 0

    print("\nHistorical logos (Wikipedia):")
    for sport, entries in aliases.items():
        sport_dir = OUTPUT_DIR / sport
        sport_dir.mkdir(parents=True, exist_ok=True)
        for entry in entries:
            name = entry.get("name")
            if not name:
                continue
            dest = sport_dir / f"{_slug(name)}.png"
            if dest.exists() and not force:
                skipped += 1
                print(f"  skip  {sport}/{dest.name}")
                continue

            title = WIKI_TITLE.get(name, name)
            trusted = name in WIKI_TITLE
            try:
                summary = _wiki_summary(title, ctx)
                if summary is None:
                    print(f"  none  {sport}/{name}: no article '{title}'")
                    skipped += 1
                    continue
                canonical = (summary.get("titles") or {}).get("normalized") or summary.get("title") or ""
                if summary.get("type") != "standard":
                    print(f"  none  {sport}/{name}: '{title}' is {summary.get('type')}")
                    skipped += 1
                    continue
                if not trusted and canonical != title and canonical in current:
                    print(f"  none  {sport}/{name}: redirects to current team '{canonical}'")
                    skipped += 1
                    continue
                if not trusted and canonical.startswith("History of"):
                    # page image of a history article is usually a stadium photo, not a logo
                    print(f"  none  {sport}/{name}: redirects to '{canonical}'")
                    skipped += 1
                    continue
                img = _thumb_url(summary)
                if not img:
                    print(f"  none  {sport}/{name}: '{canonical}' has no page image")
                    skipped += 1
                    continue
                req = urllib.request.Request(img, headers={"User-Agent": WIKI_UA})
                with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as resp:
                    dest.write_bytes(resp.read())
                note = "" if canonical == title else f"  (via '{canonical}')"
                print(f"  ok    {sport}/{dest.name}{note}")
                done += 1
            except Exception as exc:
                print(f"  FAIL  {sport}/{name}: {exc}")
                failed += 1
            time.sleep(WIKI_DELAY_SECONDS)

    print(f"\nHistorical done: {done} downloaded, {skipped} skipped, {failed} failed")


if __name__ == "__main__":
    import sys
    force = "--force" in sys.argv
    if force:
        print("Force mode: re-downloading existing files\n")
    if "--historical" not in sys.argv:
        download_logos(force=force)
    if "--current" not in sys.argv:
        download_historical_logos(force=force)
