from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import Literal


def parse_price(text: str) -> float:
    """Price string as typed ("$12", "1,250.50") to a number; ValueError if it is not one."""
    t = text.strip().replace("$", "").replace(",", "").strip()
    v = float(t)  # ValueError on "" or junk
    if v != v or v in (float("inf"), float("-inf")) or v < 0:
        raise ValueError(text)
    return v


@dataclass
class Photo:
    index: int
    filename: str
    name: str
    uploaded: bool = False
    team: str = ""
    price: str = ""
    art_bounds: tuple[int, int, int, int] | None = None    # x, y, w, h in the stored image's pixels
    label_bounds: tuple[int, int, int, int] | None = None
    label_text: dict | None = None  # {"kind":"psa","rows":[[l,r]x4]} from OCR/operator
    break_number: int | None = None  # exactly one of break_number / box_code is set
    box_code: str = ""
    rotation: int = 0  # display-only rotation in degrees clockwise (0/90/180/270); file on disk stays unrotated


@dataclass
class Series:
    series_id: str
    series_name: str
    status: Literal["scanning", "ready", "uploading", "uploaded"]
    photos: list[Photo] = field(default_factory=list)
    photo_seq: int = 0
    # Planned show (mobwebapp) this batch is scanned into.
    planned_show_id: int = 0
    show_title: str = ""
    show_planned_for: str = ""
    show_channel: str = ""
    # Template the planned show was made from. mode "" = batch from before templates (break number optional).
    template_id: int = 0
    template_name: str = ""
    mode: str = ""  # "per_break" | "series" | ""
    breaks: int = 0
    # Sticky per-card fields: the last value entered is offered for the next card.
    last_break_number: int | None = None
    last_box_code: str = ""
    # Suggestions from the planned show, plus values typed during this batch.
    break_numbers: list[int] = field(default_factory=list)
    box_codes: list[str] = field(default_factory=list)

    def destination_error(self, break_number: int | None, box_code: str = "") -> str:
        """Operator-facing problem with a card's break number for this batch's mode, or ""."""
        if self.mode == "series":
            return "This show is a pool; cards take no break number." if break_number is not None else ""
        if self.mode == "per_break":
            if break_number is None:
                return f"Break number is required (1 to {self.breaks})."
            if not 1 <= break_number <= self.breaks:
                return f"Break number must be 1 to {self.breaks}."
        return ""

    def next_photo_seq(self) -> int:
        """Reserve the next file number for this series.

        Monotonic: a number is never handed out twice, even after photos are
        deleted. Naming files by list position meant a delete freed a name, and
        the next scan reused it — the backend stores objects under the name it
        is given and overwrites silently, so the re-sent file replaced the older
        card's image and left two photo rows sharing one URL.
        """
        seq = self.photo_seq
        self.photo_seq += 1
        return seq

    @classmethod
    def from_dict(cls, d: dict) -> Series:
        valid = {f.name for f in dataclasses.fields(Photo)}
        photos = [Photo(**{k: v for k, v in p.items() if k in valid})
                  for p in d.get("photos", [])]
        for ph in photos:  # JSON gives lists; keep them as tuples (or None)
            ph.art_bounds = tuple(ph.art_bounds) if ph.art_bounds else None
            ph.label_bounds = tuple(ph.label_bounds) if ph.label_bounds else None
        photo_seq = d.get("photo_seq")
        if photo_seq is None:
            # State written before the counter existed: resume past the highest
            # number it ever assigned. Filenames also carry a "c" prefix now, so
            # a new name cannot collide with a legacy bare-number one either way.
            photo_seq = max((p.index for p in photos), default=-1) + 1
        return cls(
            series_id=d["series_id"],
            series_name=d["series_name"],
            status=d["status"],
            photos=photos,
            photo_seq=photo_seq,
            planned_show_id=d.get("planned_show_id", 0),
            show_title=d.get("show_title", ""),
            show_planned_for=d.get("show_planned_for", ""),
            show_channel=d.get("show_channel", ""),
            template_id=int(d.get("template_id") or 0),
            template_name=d.get("template_name", ""),
            mode=d.get("mode", ""),
            breaks=int(d.get("breaks") or 0),
            last_break_number=d.get("last_break_number"),
            last_box_code=d.get("last_box_code", ""),
            break_numbers=list(d.get("break_numbers", [])),
            box_codes=list(d.get("box_codes", [])),
        )

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)
