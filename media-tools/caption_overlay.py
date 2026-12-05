"""Build a static dialogue and lesson caption layer for a Comic Flow run."""

import json
import re
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from caption_layout import CaptionLayout

# The converter and relettering tool can both be run directly from media-tools.
sys.path.append(str(Path(__file__).resolve().parents[1]))
from comic_geometry import omni_canvas_size


DETECTOR = Path(__file__).resolve().parents[1] / "static" / "speech-bubbles.js"
DIALOGUE_FONT = Path(__file__).resolve().parent / "fonts/Bangers-Regular.ttf"
PUNCTUATION_FALLBACKS = {
    "‘": "'", "’": "'", "‚": "'", "“": '"', "”": '"', "„": '"',
    "‐": "-", "‑": "-", "–": "-", "—": "--", "−": "-", "…": "...",
}
DETECT_BUBBLES = """
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
const [file, width, height, mode] = process.argv.slice(1);
const { clearCaptionBoxes, clearSpeechBubbles } = await import(pathToFileURL(file));
const data = readFileSync(0);
const bubbles = [];
const clear = mode === "caption" ? clearCaptionBoxes : clearSpeechBubbles;
clear({ width: Number(width), height: Number(height), data },
  bubble => bubbles.push(bubble));
process.stdout.write(JSON.stringify(bubbles) + "\\n");
if (mode) process.stdout.write(data);
"""


def lettering_regions(image, *, replace=None):
    command = ["node", "--input-type=module", "-e", DETECT_BUBBLES, str(DETECTOR), str(image.width), str(image.height)]
    if replace:
        command.append(replace)
    result = subprocess.run(
        command, input=image.tobytes(), capture_output=True, check=True, timeout=10 if replace else None,
    )
    locations, _, pixels = result.stdout.partition(b"\n")
    if replace:
        image.frombytes(pixels)
    pending = sorted(json.loads(locations), key=lambda box: box["top"])
    ordered = []
    while pending:
        first = pending.pop(0)
        row = [first]
        for box in pending[:]:
            overlap = min(first["bottom"], box["bottom"]) - max(first["top"], box["top"])
            if overlap >= min(first["height"], box["height"]) / 2:
                row.append(box)
                pending.remove(box)
        ordered.extend(sorted(row, key=lambda box: box["left"]))
    return ordered


def wrap_text(text, font, max_width):
    lines = []
    for paragraph in text.splitlines():
        line = ""
        for word in re.findall(r"\S+", paragraph):
            candidate = f"{line} {word}" if line else word
            if font.getlength(candidate) <= max_width:
                line = candidate
                continue
            if line:
                lines.append(line)
                line = ""
            for character in word:
                if line and font.getlength(line + character) > max_width:
                    lines.append(line)
                    line = ""
                line += character
        lines.append(line)
    return "\n".join(lines)


def load_font(size, bold=False):
    fonts = (
        ("DejaVuSans-Bold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf") if bold else
        ("DejaVuSans.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf")
    )
    for name in fonts:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def draw_dialogue(layer, box, dialogue, scale_x, scale_y, offset_x, offset_y, lettering):
    def position(x, y):
        return (offset_x + x) * scale_x, (offset_y + y) * scale_y

    ink = box["lettering"]
    center = box["center"]
    x, y = position(center["x"], center["y"])
    draw = ImageDraw.Draw(layer)
    width = 2 * min(center["x"] - box["left"], box["right"] - center["x"]) + 1
    height = 2 * min(center["y"] - box["top"], box["bottom"] - center["y"]) + 1
    max_width = width * scale_x * 0.72
    max_height = height * scale_y * 0.62
    preferred_size = lettering.size
    missing = bytes(lettering.getmask("\U0010ffff"))
    unsupported = {char for char in set(dialogue) if not char.isspace() and bytes(lettering.getmask(char)) == missing}
    if unsupported <= PUNCTUATION_FALLBACKS.keys():
        dialogue = dialogue.translate(str.maketrans({char: PUNCTUATION_FALLBACKS[char] for char in unsupported}))
    else:
        lettering = load_font(preferred_size, bold=True)
    for size in range(preferred_size, 7, -1):
        font = lettering.font_variant(size=size)
        lines = wrap_text(dialogue, font, max_width)
        spacing = max(1, round(size * 0.12))
        left, top, right, bottom = draw.multiline_textbbox((0, 0), lines, font=font, spacing=spacing, align="center")
        if right - left <= max_width and bottom - top <= max_height:
            break
    else:
        raise ValueError(f"Dialogue does not fit its speech bubble: {dialogue}")

    # Cover any faint lettering left in the video using the original bubble color.
    ink_left, ink_top = position(ink["left"], ink["top"])
    ink_right, ink_bottom = position(ink["right"], ink["bottom"])
    edge = max(2, round(layer.width / 400))
    patch_box = (round(ink_left) - edge, round(ink_top) - edge, round(ink_right) + edge, round(ink_bottom) + edge)
    patch_width, patch_height = patch_box[2] - patch_box[0], patch_box[3] - patch_box[1]
    alpha = Image.new("L", (patch_width, patch_height))
    ImageDraw.Draw(alpha).rounded_rectangle(
        (edge, edge, patch_width - edge - 1, patch_height - edge - 1), radius=edge, fill=255,
    )
    patch = Image.new("RGBA", alpha.size, (*box["color"], 255))
    patch.putalpha(alpha.filter(ImageFilter.GaussianBlur(edge / 2)))
    layer.alpha_composite(patch, patch_box[:2])
    draw.multiline_text(
        (x - (left + right) / 2, y - (top + bottom) / 2),
        lines, font=font, spacing=spacing, align="center", fill="#17171e",
    )


def draw_quote_caption(image, box, dialogue, lettering):
    quote, separator, author = dialogue.rpartition("\n- ")
    quote = quote if separator else dialogue
    attribution = "- " + " ".join(author.split()) if separator else ""
    missing = bytes(lettering.getmask("\U0010ffff"))
    if any(bytes(lettering.getmask(char)) == missing for char in set(dialogue) if not char.isspace()):
        lettering = load_font(lettering.size, bold=True)
    draw = ImageDraw.Draw(image)
    horizontal_inset = 5
    width = box["width"] - 2 * horizontal_inset
    height = box["height"] * 0.84
    for size in range(lettering.size, 7, -1):
        spacing = max(1, round(size * 0.12))
        attribution_gap = max(3, round(size * 0.40))
        font = lettering.font_variant(size=size)
        wrapped = wrap_text(quote, font, width)
        bounds = draw.multiline_textbbox((0, 0), wrapped, font=font, spacing=spacing, align="center")
        lines = [(wrapped, font, bounds)]
        if attribution:
            for author_size in range(max(7, round(size * 0.75)), 0, -1):
                author_font = lettering.font_variant(size=author_size)
                bounds = draw.textbbox((0, 0), attribution, font=author_font)
                if bounds[2] - bounds[0] <= width:
                    break
            lines.append((attribution, author_font, bounds))
        total_height = sum(bottom - top for _, _, (_, top, _, bottom) in lines) + attribution_gap * (len(lines) - 1)
        if total_height <= height and all(right - left <= width for _, _, (left, _, right, _) in lines):
            break
    else:
        raise ValueError("The saved quote does not fit its caption box.")
    x = (box["left"] + box["right"]) / 2
    y = (box["top"] + box["bottom"] - total_height) / 2
    for text, font, (left, top, right, bottom) in lines:
        draw.multiline_text((x - (left + right) / 2, y - top), text, font=font, spacing=spacing, align="center", fill="#17171e")
        y += bottom - top + attribution_gap


def reletter(image, panels, font, mode):
    regions = lettering_regions(image, replace=mode)
    if len(regions) != len(panels):
        kind = "quote caption boxes" if mode == "caption" else "speech bubbles"
        raise ValueError(f"Found {len(regions)} {kind}. The saved script has {len(panels)} text blocks.")
    lettering = ImageFont.truetype(font, max(9, round(image.width * 16 / 9 * 0.021)))
    for region, dialogue in zip(regions, panels, strict=True):
        if mode == "caption":
            draw_quote_caption(image, region, dialogue, lettering)
        else:
            draw_dialogue(image, region, dialogue, 1, 1, 0, 0, lettering)
    return regions


def lesson_caption(text, heading, width):
    paper = "#fffcf5"
    ink = "#17171d"
    shadow = max(2, round(width * 0.009))
    frame_width = width - shadow
    font_size = max(12, round(frame_width * 0.039))
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Comic Sans MS Bold.ttf", font_size)
    except OSError:
        font = load_font(font_size, bold=True)
    border = max(2, round(frame_width * 0.006))
    inset = round(frame_width * 0.039)
    top = max(6, round(frame_width * 0.037))
    line_height = round(font_size * 1.35)
    lines = wrap_text(text, font, frame_width - 2 * inset - round(font_size * 0.25)).split("\n")
    frame_height = len(lines) * line_height + inset + round(frame_width * 0.031)
    band_height = top + frame_height + shadow + round(frame_width * 0.02)
    caption = Image.new("RGBA", (width, band_height), "white")
    draw = ImageDraw.Draw(caption)
    right, bottom = frame_width - 1, top + frame_height - 1
    draw.rectangle((shadow, top + shadow, right + shadow, bottom + shadow), fill=ink)
    draw.rectangle(
        (0, top, right, bottom), fill="#fce9a5", outline=ink, width=border,
    )
    label_height = round(frame_width * 0.045)
    label_padding = round(frame_width * 0.017)
    label_left = inset
    label_top = top - round(label_height * 0.36)
    heading_font = load_font(max(10, round(frame_width * 0.027)), bold=True)
    available = frame_width - 2 * (inset + label_padding)
    heading_width = heading_font.getlength(heading)
    if heading_width > available:
        heading_font = heading_font.font_variant(size=max(1, int(heading_font.size * available / heading_width)))
    label_width = round(heading_font.getlength(heading)) + 2 * label_padding
    draw.rectangle(
        (label_left, label_top, label_left + label_width - 1, label_top + label_height - 1), fill=ink,
    )
    _, heading_top, _, heading_bottom = heading_font.getbbox(heading)
    heading_y = label_top + (label_height - heading_bottom + heading_top) // 2 - heading_top
    draw.text((label_left + label_padding, heading_y), heading, font=heading_font, fill=paper)
    for index, line in enumerate(lines):
        if not line:
            continue
        x1, y1, x2, y2 = font.getbbox(line)
        height = y2 - y1
        slant = round(height * 0.22)
        mask = Image.new("L", (x2 - x1 + slant + 2, height))
        ImageDraw.Draw(mask).text((-x1, -y1), line, font=font, fill=255)
        italic = mask.transform(
            mask.size, Image.Transform.AFFINE,
            (1, 0.22, -slant, 0, 1, 0), resample=Image.Resampling.BICUBIC,
        )
        y = top + inset + index * line_height + (line_height - height) // 2
        caption.paste(ink, (inset, y), italic)
    return caption


def make_caption_overlay(
    run, video_width, video_height, destination, dialogue_font=None, margin=None, *, regions_path=None, quote_font=None,
):
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    request = manifest.get("request", {})
    objective = request.get("text", "").strip()
    script = manifest.get("script", {})
    panels = script.get("panels", [])
    has_narration = script.get("lettering") == "caption"
    if not objective or len(panels) != 3:
        raise ValueError("The comic run needs saved source text and a three-panel storyboard.")
    with Image.open(run / "comic.png") as original:
        art = original.convert("RGBA")
    canvas_width, canvas_height = omni_canvas_size(art.width, art.height)
    scale_x, scale_y = video_width / canvas_width, video_height / canvas_height
    offset_x, offset_y = (canvas_width - art.width) // 2, (canvas_height - art.height) // 2
    if abs(video_width / video_height - 16 / 9) > 0.01:
        raise ValueError("Comic captions expect the landscape video produced from the padded Omni preview.")

    left, top = round(offset_x * scale_x), round(offset_y * scale_y)
    right = round((offset_x + art.width) * scale_x)
    bottom = round((offset_y + art.height) * scale_y)
    width = right - left
    margin = margin if margin is not None else max(4, round(width * 0.017))
    if has_narration:
        layer = Image.new("RGBA", (video_width, video_height))
        regions = json.loads(regions_path.read_text(encoding="utf-8")) if regions_path else []
        if quote_font is not None:
            lines = [panel["dialogue"] for panel in panels if panel["dialogue"].strip()]
            for box in reletter(art, lines, str(quote_font), "caption"):
                regions.append({"x": box["left"], "y": box["top"], "width": box["width"], "height": box["height"]})
        for region in regions:
            x, y = region["x"], region["y"]
            right_edge, bottom_edge = x + region["width"], y + region["height"]
            if not (0 <= x < right_edge <= art.width and 0 <= y < bottom_edge <= art.height):
                raise ValueError("A caption cleanup region falls outside the original quote comic.")
            patch_left = round((offset_x + x) * scale_x)
            patch_top = round((offset_y + y) * scale_y)
            patch_width = round((offset_x + right_edge) * scale_x) - patch_left
            patch_height = round((offset_y + bottom_edge) * scale_y) - patch_top
            if patch_width > 0 and patch_height > 0:
                patch = art.crop((x, y, right_edge, bottom_edge))
                layer.paste(patch.resize((patch_width, patch_height), Image.Resampling.LANCZOS), (patch_left, patch_top))
        layer.save(destination)
        return CaptionLayout(destination, video_height, 0, left, top, width, bottom - top, margin)

    bubbles = lettering_regions(art)
    if len(bubbles) != len(panels):
        raise ValueError(f"Found {len(bubbles)} speech bubbles in the comic. Three are needed to place dialogue.")
    kind = request.get("kind") or "Lesson Objective"
    heading = {"objectives": "Lesson Objective", "definitions": "Key Term Definition"}.get(kind, kind.title())
    if kind == "Goal" and request.get("goal_label"):
        heading = request["goal_label"]
    elif kind == "Greeting":
        recipient = request.get("recipient")
        heading = request.get("greeting_heading") or (f"Dear {recipient}" if recipient else "Greeting")
    caption = lesson_caption(objective, heading, width)
    video_top = max(0, caption.height - top)
    caption_top = video_top + top - caption.height
    content_height = bottom - top + caption.height
    layer = Image.new("RGBA", (video_width, video_height + video_top))
    font = dialogue_font or DIALOGUE_FONT
    if font.suffix.lower() == ".zip":
        with ZipFile(font) as archive:
            members = [name for name in archive.namelist() if Path(name).suffix.lower() in {".otf", ".ttf"}]
            if len(members) != 1:
                raise ValueError("A dialogue-font ZIP must contain exactly one OTF or TTF file.")
            font = BytesIO(archive.read(members[0]))
    else:
        font = str(font)
    lettering = ImageFont.truetype(font, max(9, round(video_width * 0.021)))
    for bubble, panel in zip(bubbles, panels):
        draw_dialogue(
            layer, bubble, panel["dialogue"], scale_x, scale_y, offset_x, offset_y + video_top / scale_y, lettering,
        )
    layer.paste(caption, (left, caption_top))
    layer.save(destination)
    return CaptionLayout(destination, layer.height, video_top, left, caption_top, width, content_height, margin)
