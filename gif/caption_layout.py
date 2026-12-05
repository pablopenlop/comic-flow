from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CaptionLayout:
    overlay: Path
    canvas_height: int
    video_top: int
    left: int
    top: int
    width: int
    height: int
    margin: int
