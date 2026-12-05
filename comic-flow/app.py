import base64
import json
import os
import subprocess
import sys
from collections.abc import Iterable
from contextlib import suppress
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from struct import unpack
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request as URLRequest
from urllib.request import urlopen
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from openai import APIConnectionError, APIStatusError, AsyncOpenAI
from pydantic import BaseModel, Field
from pydantic_ai.exceptions import AgentRunError, ModelConnectionError, ModelHTTPError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from characters import CHARACTER_GROUPS
from planning import (
    CONTEXT_TYPES,
    DEFAULT_ART_STYLE,
    DEFAULT_LESSON_TITLE,
    DEFAULT_TEXT_MODEL,
    GREETING_TYPE,
    QUOTE_TYPES,
    ArtStyle,
    ComicRequest,
    LessonTitle,
    Storyboard,
    image_prompt,
    write_comic,
)

ROOT = Path(__file__).resolve().parent
RUNS = ROOT / "runs"
CONVERTER = ROOT.parent / "gif" / "boomerang.py"
GALLERY_FONT = CONVERTER.parent / "fonts" / "XL-TightBoo.otf"
MEDIA_TYPES = {".mp4": "video/mp4", ".mov": "video/quicktime", ".gif": "image/gif"}
IMAGE_SETTINGS = {
    "model": "gpt-image-2.5-flare",
    "size": "1024x1024",
    "quality": "medium",
    "n": 1,
    "output_format": "png",
}
OMNI_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
OMNI_PROMPT = (
    "Animate ALL characters and background inside all three panels simultaneously with fast, energetic, repetitive motion in an EPIC seamless GIF loop."
    "Include epic wind motion on robes and hair if it makes sense.  Preserve the panel layout."
)
PNG_HEADER = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"


class CaptionRegion(BaseModel):
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)


class AnimationRequest(BaseModel):
    image: str = Field(max_length=16 * 1024 * 1024)
    caption_regions: list[CaptionRegion] = Field(default_factory=list)


class RenderOptions(BaseModel):
    art_style: ArtStyle


class VariantOptions(LessonTitle, RenderOptions):
    pass


app = FastAPI(title="Comic Flow", docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
active_renders: set[UUID] = set()
active_animations: set[UUID] = set()
active_processing: set[tuple[UUID, str]] = set()


@app.middleware("http")
async def local_requests(request: Request, call_next):
    if request.method == "POST" and request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse({"detail": "Open Comic Flow directly in the browser."}, status_code=403)
    response = await call_next(request)
    path = request.url.path
    if path == "/" or (path.startswith("/static/") and path.endswith((".js", ".css"))):
        response.headers["Cache-Control"] = "no-cache"
    return response


def setting(name: str, *fallback_paths: Path) -> str | None:
    if value := os.getenv(name, "").strip():
        return value
    for path in (ROOT / ".env", *fallback_paths):
        if path.is_file():
            for line in path.read_text().splitlines():
                key, separator, value = line.partition("=")
                if separator and key.strip().removeprefix("export ").strip() == name:
                    if value := value.strip().strip("'\""):
                        return value
    return None


def require_key(name: str, *fallback_paths: Path) -> str:
    if key := setting(name, *fallback_paths):
        return key
    raise HTTPException(503, f"Set {name} in comic-flow/.env or in the server environment.")


def load_run(run_id: UUID):
    directory = RUNS / str(run_id)
    manifest = directory / "manifest.json"
    if not manifest.is_file():
        raise HTTPException(404, "Comic was not found.")
    run = json.loads(manifest.read_text(encoding="utf-8"))
    if "script" not in run and not (directory / "comic.png").is_file():
        raise HTTPException(404, "Comic was not found.")
    return directory, run


def comic_response(run_id: UUID, directory: Path, run: dict):
    script = run.get("script", {})
    panels = script.get("panels", [])
    alt = " ".join(
        f'Panel {index}. {panel["direction"]}'
        + (f' "{panel["dialogue"]}"' if panel["dialogue"] else "")
        for index, panel in enumerate(panels, start=1)
    )
    return {
        "id": str(run_id),
        "request": {"lesson_title": DEFAULT_LESSON_TITLE, "art_style": DEFAULT_ART_STYLE, **run["request"]},
        "panels": panels,
        "lettering": script.get("lettering", "speech"),
        "image": f"/api/runs/{run_id}/comic.png" if (directory / "comic.png").is_file() else None,
        "alt": alt or run.get("alt", "Lesson comic strip"),
    }


def media_entry(run_id: UUID, path: Path) -> dict:
    return {
        "name": path.name,
        "url": f"/api/runs/{run_id}/media/{quote(path.name, safe='')}",
        "type": path.suffix.lower().lstrip("."),
        "modified": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
    }


def gallery_media(run_id: UUID, directory: Path) -> list[dict]:
    files = [
        media_entry(run_id, path) for path in directory.iterdir()
        if path.suffix.lower() in MEDIA_TYPES and not path.is_symlink() and path.is_file()
    ]
    return sorted(files, key=lambda entry: (entry["modified"], entry["name"]), reverse=True)


def local_media(run_id: UUID, name: str) -> Path:
    directory, _ = load_run(run_id)
    path = directory / name
    if (
        Path(name).name != name or path.suffix.lower() not in MEDIA_TYPES or directory.is_symlink()
        or path.is_symlink() or not path.is_file()
    ):
        raise HTTPException(404, "Media file was not found.")
    return path


@app.get("/api/gallery")
def gallery():
    cards = []
    for directory in RUNS.iterdir() if RUNS.is_dir() else ():
        image = directory / "comic.png"
        if directory.is_symlink() or image.is_symlink() or not image.is_file():
            continue
        try:
            run_id = UUID(directory.name)
            if str(run_id) != directory.name:
                continue
            _, run = load_run(run_id)
            card = comic_response(run_id, directory, run)
            card["media"] = gallery_media(run_id, directory)
            cards.append((image.stat().st_mtime, card))
        except (HTTPException, OSError, ValueError, KeyError):
            continue
    return [card for _, card in sorted(cards, key=lambda row: row[0], reverse=True)]


@app.get("/api/runs/{run_id}/media/{name}")
def get_media(run_id: UUID, name: str):
    path = local_media(run_id, name)
    return FileResponse(path, media_type=MEDIA_TYPES[path.suffix.lower()])


def export_movie(source: Path, destinations: tuple[Path, Path]) -> None:
    dependencies = (
        source, source.parent / "manifest.json", source.parent / "comic.png", CONVERTER,
        CONVERTER.with_name("caption_overlay.py"), GALLERY_FONT, ROOT / "static" / "speech-bubbles.js",
    )
    regions = source.with_suffix(".captions.json")
    if regions.is_file():
        dependencies += (regions,)
    updated = max(path.stat().st_mtime_ns for path in dependencies)
    if all(path.is_file() and path.stat().st_mtime_ns >= updated for path in destinations):
        return
    with TemporaryDirectory(dir=source.parent) as temp:
        staged = [Path(temp) / path.name for path in destinations]
        command = [
            sys.executable, str(CONVERTER), str(source), str(staged[0]), "--comic-run", str(source.parent),
            "--mode", "crossfade", "--crossfade-seconds", "3", "--format", "both", "--margin", "12",
            "--dialogue-font", str(GALLERY_FONT),
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=180)
        if result.returncode:
            detail = result.stderr.strip().splitlines()
            raise ValueError(detail[-1] if detail else "FFmpeg could not process this movie.")
        if not all(path.is_file() and path.stat().st_size for path in staged):
            raise ValueError("The export did not produce both a MOV and a GIF.")
        for path, output in zip(destinations, staged):
            output.replace(path)


@app.post("/api/runs/{run_id}/media/{name}/process")
async def process_movie(run_id: UUID, name: str):
    source = local_media(run_id, name)
    if source.suffix.lower() != ".mp4":
        raise HTTPException(422, "Choose an original Omni MP4 to process.")
    key = (run_id, name)
    if key in active_processing:
        raise HTTPException(409, "This movie is already processing.")
    prefix = f"{source.stem}-captioned-crossfade"
    destinations = tuple(source.with_name(f"{prefix}.{extension}") for extension in ("gif", "mov"))
    if any(path.is_symlink() for path in destinations):
        raise HTTPException(409, "An export path is a symbolic link.")
    active_processing.add(key)
    try:
        await run_in_threadpool(export_movie, source, destinations)
        return {"files": [media_entry(run_id, path) for path in destinations]}
    except subprocess.TimeoutExpired as error:
        raise HTTPException(504, "The movie export timed out. Try again.") from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except OSError as error:
        raise HTTPException(500, "Comic Flow could not save the processed movie files.") from error
    finally:
        active_processing.remove(key)


def save_run(directory: Path, run: dict):
    manifest = directory / "manifest.tmp"
    manifest.write_text(json.dumps(run, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest.replace(directory / "manifest.json")


def select_options(values: Iterable[str]) -> str:
    return "\n".join(f'<option value="{escape(value)}">{escape(value)}</option>' for value in values)


@app.get("/", response_class=HTMLResponse)
def index():
    page = (ROOT / "static/index.html").read_text(encoding="utf-8")
    character_options = "\n".join(
        f'<optgroup label="{escape(label)}">\n{select_options(characters)}\n</optgroup>'
        for label, characters in sorted(CHARACTER_GROUPS.items()) if characters
    )
    name_fields = dict.fromkeys(QUOTE_TYPES, "author")
    name_fields[GREETING_TYPE] = "recipient"
    context_options = "\n".join(
        f'<option value="{escape(kind)}" data-name-field="{name_fields.get(kind, "")}">{escape(kind)}</option>'
        for kind in CONTEXT_TYPES
    )
    return page.replace("<!-- context-options -->", context_options, 1).replace(
        "<!-- character-options -->", character_options, 1,
    )


async def write_and_save_script(
    request: ComicRequest, previous_stories: tuple[Storyboard, ...] = (), variant_of: UUID | None = None,
):
    writer_key = require_key("DEEPSEEK_API_KEY")
    model_name = setting("DEEPSEEK_MODEL") or DEFAULT_TEXT_MODEL
    try:
        story = await write_comic(request, writer_key, model_name, previous_stories)
    except (APIStatusError, ModelHTTPError) as error:
        raise HTTPException(502, f"The writer returned HTTP {error.status_code}.") from error
    except (APIConnectionError, ModelConnectionError) as error:
        raise HTTPException(502, "Could not connect to the writer. Try again.") from error
    except AgentRunError as error:
        detail = (
            "The writer could not produce a different three-panel story. Try again."
            if previous_stories else "The writer could not produce a valid three-panel script. Try again."
        )
        raise HTTPException(502, detail) from error

    run_id = uuid4()
    directory = RUNS / str(run_id)
    directory.mkdir(parents=True)
    run = {"request": request.model_dump(mode="json"), "script": story.model_dump(mode="json")}
    if variant_of is not None:
        run["variant_of"] = str(variant_of)
    save_run(directory, run)
    return comic_response(run_id, directory, run)


@app.post("/api/comics", status_code=201)
async def create_script(request: ComicRequest):
    return await write_and_save_script(request)


@app.post("/api/runs/{run_id}/variant", status_code=201)
async def create_variant(run_id: UUID, options: VariantOptions):
    _, source = load_run(run_id)
    if "script" not in source:
        raise HTTPException(422, "This comic has no saved storyboard to vary.")
    request = ComicRequest.model_validate({**source["request"], **options.model_dump()})
    previous_stories = [Storyboard.model_validate(source["script"])]
    ancestor = source
    for _ in range(2):
        parent = ancestor.get("variant_of")
        if not parent:
            break
        try:
            _, ancestor = load_run(UUID(parent))
            previous_stories.append(Storyboard.model_validate(ancestor["script"]))
        except (HTTPException, KeyError, OSError, ValueError):
            break
    return await write_and_save_script(request, tuple(previous_stories), variant_of=run_id)


@app.post("/api/runs/{run_id}/title")
async def rename_comic(run_id: UUID, title: LessonTitle):
    directory, run = load_run(run_id)
    run["request"]["lesson_title"] = title.lesson_title
    save_run(directory, run)
    return comic_response(run_id, directory, run)


@app.post("/api/runs/{run_id}/render")
async def render_comic(run_id: UUID, options: RenderOptions | None = None):
    directory, run = load_run(run_id)
    if (directory / "comic.png").is_file():
        return comic_response(run_id, directory, run)
    if run_id in active_renders:
        raise HTTPException(409, "This comic is already rendering.")
    active_renders.add(run_id)
    try:
        story = Storyboard.model_validate(run["script"])
        art_style = options.art_style if options else run["request"].get("art_style", DEFAULT_ART_STYLE)
        image = await generate_image(story, art_style)
        directory, run = load_run(run_id)
        temporary = directory / "comic.tmp"
        temporary.write_bytes(image)
        run["request"]["art_style"] = art_style
        save_run(directory, run)
        temporary.replace(directory / "comic.png")
        return comic_response(run_id, directory, run)
    finally:
        active_renders.remove(run_id)


async def generate_image(story: Storyboard, art_style: ArtStyle = DEFAULT_ART_STYLE) -> bytes:
    image_key = require_key(
        "OPENAI_API_KEY", ROOT.parent / "prototype/.env.openai", ROOT.parent / "prototype/.env.cloudflare",
    )
    try:
        async with AsyncOpenAI(api_key=image_key, timeout=160.0, max_retries=0) as client:
            result = await client.images.generate(prompt=image_prompt(story, art_style), **IMAGE_SETTINGS)
        if not result.data or not result.data[0].b64_json:
            raise ValueError("No image data returned.")
        return base64.b64decode(result.data[0].b64_json, validate=True)
    except APIConnectionError as error:
        raise HTTPException(502, "The image request may have been billed. Generating again sends a new request.") from error
    except APIStatusError as error:
        if error.code == "moderation_blocked" or (
            error.status_code == 400 and "rejected by the safety system" in error.message
        ):
            raise HTTPException(422, "The image provider declined to generate this comic.") from error
        raise HTTPException(502, f"The image model returned HTTP {error.status_code}.") from error
    except ValueError as error:
        raise HTTPException(502, "The image model did not return usable image data.") from error


def png_dimensions(header: bytes) -> tuple[int, int]:
    if len(header) < 24 or not header.startswith(PNG_HEADER):
        raise ValueError("Invalid PNG header")
    return unpack(">II", header[16:24])


def generate_omni_video(api_key: str, image: str, lettering: str = "speech") -> bytes:
    prompt = OMNI_PROMPT
    if lettering == "caption":
        prompt += " Keep the square narration boxes stationary. Preserve supplied lettering and leave blank boxes blank."
    payload = {
        "model": "gemini-omni-1.2-flash",
        "input": [
            {"type": "image", "mime_type": "image/png", "data": image},
            {"type": "text", "text": prompt},
        ],
        "response_format": {
            "type": "video",
            "aspect_ratio": "16:9",
            "duration": "3s",
            "resolution": "720p",
        },
    }
    request = URLRequest(
        OMNI_URL, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
    )
    try:
        with urlopen(request, timeout=300) as response:
            result = json.load(response)
        for step in result.get("steps", []):
            if step.get("type") == "model_output":
                for item in step.get("content", []):
                    if item.get("type") == "video" and item.get("data"):
                        return base64.b64decode(item["data"], validate=True)
    except HTTPError as error:
        raise HTTPException(502, f"Omni returned HTTP {error.code}.") from error
    except (URLError, TimeoutError) as error:
        raise HTTPException(502, "The connection to Omni failed. Retrying sends a new request.") from error
    except ValueError as error:
        raise HTTPException(502, "Omni returned invalid video data.") from error
    raise HTTPException(502, "Omni did not return a video.")


@app.post("/api/runs/{run_id}/omni", status_code=201)
async def animate_comic(run_id: UUID, animation: AnimationRequest):
    directory, run = load_run(run_id)
    original = directory / "comic.png"
    if not original.is_file():
        raise HTTPException(404, "Finished comic was not found.")
    if run_id in active_animations:
        raise HTTPException(409, "Omni is already generating a video for this comic.")
    try:
        with original.open("rb") as source:
            width, height = png_dimensions(source.read(24))
        target_width = round(height * 16 / 9)
        expected = (target_width, height) if width <= target_width else (width, (width * 9 + 8) // 16)
        if png_dimensions(base64.b64decode(animation.image, validate=True)) != expected:
            raise ValueError("Unexpected canvas dimensions")
    except ValueError as error:
        raise HTTPException(422, "Prepare a padded PNG for this comic before submitting it.") from error
    lettering = run.get("script", {}).get("lettering", "speech")
    regions = animation.caption_regions
    if regions and (lettering != "caption" or any(
        region.x + region.width > width or region.y + region.height > height for region in regions
    )):
        raise HTTPException(422, "Caption cleanup regions must fit inside the original quote comic.")

    api_key = require_key("GEMINI_API_KEY")
    active_animations.add(run_id)
    try:
        video = await run_in_threadpool(generate_omni_video, api_key, animation.image, lettering)
        destination = directory / f"omni-{uuid4().hex}.mp4"
        temporary = destination.with_suffix(".tmp")
        region_file = destination.with_suffix(".captions.json")
        try:
            temporary.write_bytes(video)
            if regions:
                region_file.write_text(json.dumps([region.model_dump() for region in regions]), encoding="utf-8")
            temporary.replace(destination)
        except OSError as error:
            with suppress(OSError):
                temporary.unlink(missing_ok=True)
            with suppress(OSError):
                region_file.unlink(missing_ok=True)
            raise HTTPException(500, "Omni generated the video, but Comic Flow could not save it.") from error
        return {"path": str(destination), "video": media_entry(run_id, destination)}
    finally:
        active_animations.remove(run_id)


@app.get("/api/runs/{run_id}")
def get_comic(run_id: UUID):
    directory, run = load_run(run_id)
    return comic_response(run_id, directory, run)


@app.get("/api/runs/{run_id}/comic.png")
def comic_image(run_id: UUID):
    directory, _ = load_run(run_id)
    image = directory / "comic.png"
    if not image.is_file():
        raise HTTPException(404, "Finished comic was not found.")
    return FileResponse(image, media_type="image/png")
