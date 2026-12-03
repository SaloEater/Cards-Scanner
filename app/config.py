from pathlib import Path

from dotenv import dotenv_values, set_key

_ROOT = Path(__file__).parent.parent
_env = dotenv_values(_ROOT / ".env")


def _str(key: str, default: str) -> str:
    return _env.get(key, default)


def _int(key: str, default: int) -> int:
    v = _env.get(key)
    return int(v) if v is not None else default


def save(key: str, value: str) -> None:
    set_key(str(_ROOT / ".env"), key, value)


def _float(key: str, default: float) -> float:
    v = _env.get(key)
    return float(v) if v is not None else default


def _bool(key: str, default: bool) -> bool:
    v = _env.get(key)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes")


DATA_DIR: Path = Path(_str("DATA_DIR", str(Path.home() / ".card-scanner")))
MOBWEBAPP_URL: str = _str("MOBWEBAPP_URL", "")
SCANNER_API_KEY: str = _str("SCANNER_API_KEY", "")
SCANNER_CHANNEL_ID: str = _str("SCANNER_CHANNEL_ID", "")
SCANNER_TEMPLATE_ID: str = _str("SCANNER_TEMPLATE_ID", "")

CARD_OUTPUT_W: int = _int("CARD_OUTPUT_W", 750)
CARD_OUTPUT_H: int = _int("CARD_OUTPUT_H", 1050)
JPEG_QUALITY: int = _int("JPEG_QUALITY", 95)

RAW: bool = _bool("RAW", False)

# Shows a "Delete old series" button on the launch screen that removes series
# (state file + photos) untouched for OLD_SERIES_DAYS. Off by default: it
# deletes files from the PC.
ENABLE_OLD_SERIES_CLEANUP: bool = _bool("ENABLE_OLD_SERIES_CLEANUP", False)
OLD_SERIES_DAYS: int = _int("OLD_SERIES_DAYS", 30)

CAMERA_INDEX: int = _int("CAMERA_INDEX", 0)
CAMERA_WIDTH: int = _int("CAMERA_WIDTH", 2560)
CAMERA_HEIGHT: int = _int("CAMERA_HEIGHT", 1440)
CAMERA_ROTATION: int = _int("CAMERA_ROTATION", 0)  # 0 / 90 / 180 / 270
PREVIEW_WIDTH: int = _int("PREVIEW_WIDTH", 1920)

CANNY_LOW: int = _int("CANNY_LOW", 50)
CANNY_HIGH: int = _int("CANNY_HIGH", 150)

STABILIZER_BUFFER: int = _int("STABILIZER_BUFFER", 10)
STABILIZER_MISS_RESET: int = _int("STABILIZER_MISS_RESET", 100)

EXCEL_FILE_URL: str      = _str("EXCEL_FILE_URL", "")
EXCEL_CLIENT_ID: str     = _str("EXCEL_CLIENT_ID", "9f92e623-0c12-421b-9ad6-96a86da46644")
EXCEL_TENANT_ID: str     = _str("EXCEL_TENANT_ID", "consumers")
EXCEL_SHEET: str         = _str("EXCEL_SHEET", "")
EXCEL_SERIES_COLUMN: str = _str("EXCEL_SERIES_COLUMN", "")
EXCEL_NAME_COLUMN: str   = _str("EXCEL_NAME_COLUMN", "")
EXCEL_PRICE_COLUMN: str  = _str("EXCEL_PRICE_COLUMN", "")

MIN_CARD_AREA_FRACTION: float = _float("MIN_CARD_AREA_FRACTION", 0.05)
MAX_CARD_AREA_FRACTION: float = _float("MAX_CARD_AREA_FRACTION", 0.90)
CARD_ASPECT_TARGET: float = _float("CARD_ASPECT_TARGET", 1.40)
CARD_ASPECT_TOLERANCE: float = _float("CARD_ASPECT_TOLERANCE", 0.35)
