import json
import re
from collections.abc import Sequence
from typing import Literal
from unicodedata import category, name

from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_ai import Agent, ModelRetry, NativeOutput
from pydantic_ai.models.openai import OpenAIResponsesModel
from pydantic_ai.providers.deepseek import DeepSeekProvider
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.settings import ModelSettings

from constants import (
    ART_STYLE_PROMPTS,
    AUTHOR_MAX_LENGTH,
    BODY_MAX_LENGTH,
    CONTEXT_TYPES,
    DEFAULT_ART_STYLE,
    DEFAULT_LESSON_TITLE,
    GOAL_INSTRUCTIONS,
    GOAL_TYPE,
    GREETING_INSTRUCTIONS,
    GREETING_TYPE,
    HEADING_MAX_LENGTH,
    QUOTE_INSTRUCTIONS,
    QUOTE_MAX_LENGTH,
    QUOTE_TYPES,
    SPEECH_FORMAT,
    TITLE_MAX_LENGTH,
    VARIATION_INSTRUCTIONS,
    ArtStyle,
    TextModelProvider,
)


class LessonTitle(BaseModel):
    lesson_title: str = Field(default=DEFAULT_LESSON_TITLE, max_length=TITLE_MAX_LENGTH)

    @field_validator("lesson_title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        return " ".join(value.split()) or DEFAULT_LESSON_TITLE


class ComicRequest(LessonTitle):
    """Accept saved comic requests, including text from before the current limits."""

    model_config = ConfigDict(extra="forbid")

    kind: str
    character: str
    text: str = Field(max_length=3200)
    goal_label: str = Field(default="", max_length=80)
    greeting_heading: str = Field(default="", max_length=80)
    author: str = Field(default="", max_length=80)
    recipient: str = Field(default="", max_length=80)
    art_style: ArtStyle = DEFAULT_ART_STYLE

    @field_validator("kind")
    @classmethod
    def require_context_type(cls, value: str) -> str:
        value = value.strip()
        if value not in CONTEXT_TYPES:
            raise ValueError("Choose Quote, Goal or Activity, or Greeting.")
        return value

    @field_validator("character")
    @classmethod
    def require_character(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Enter a character.")
        return value

    @field_validator("text")
    @classmethod
    def require_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Enter your text.")
        return value

    @field_validator("author", "recipient")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        return " ".join(value.split())

    @field_validator("goal_label", "greeting_heading")
    @classmethod
    def trim_heading(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def validate_context_details(self):
        if self.kind == GOAL_TYPE and not self.goal_label:
            raise ValueError("Enter a label for your goal or activity.")
        if self.kind == GREETING_TYPE and not (self.greeting_heading or self.recipient):
            raise ValueError("Enter a greeting heading.")
        if self.kind in QUOTE_TYPES and not quote_text(self.text):
            raise ValueError("Enter the words of the quote.")
        return self


class NewComicRequest(ComicRequest):
    goal_label: str = Field(default="", max_length=HEADING_MAX_LENGTH)
    greeting_heading: str = Field(default="", max_length=HEADING_MAX_LENGTH)
    author: str = Field(default="", max_length=AUTHOR_MAX_LENGTH)

    @model_validator(mode="after")
    def validate_new_comic(self):
        if self.kind == GREETING_TYPE and not self.greeting_heading:
            raise ValueError("Enter a greeting heading.")
        limit = QUOTE_MAX_LENGTH if self.kind in QUOTE_TYPES else BODY_MAX_LENGTH
        if len(self.text) > limit:
            raise ValueError(f"Enter {limit} characters or fewer.")
        return self


class Panel(BaseModel):
    direction: str = Field(min_length=1)
    dialogue: str


class SpokenPanel(Panel):

    @field_validator("direction", "dialogue")
    @classmethod
    def require_line(cls, value: str) -> str:
        value = value.strip()
        if not value or len(value.splitlines()) != 1:
            raise ValueError("Use a single nonempty line.")
        return value

    @field_validator("dialogue")
    @classmethod
    def limit_dialogue(cls, value: str) -> str:
        if len(value.split()) > 14:
            raise ValueError("Use fewer than 15 words in each speech bubble.")
        return value


class Storyboard(BaseModel):
    panels: list[Panel] = Field(min_length=3, max_length=3)
    lettering: Literal["speech", "caption"] = "speech"


class SpokenStoryboard(BaseModel):
    panels: list[SpokenPanel] = Field(min_length=3, max_length=3)


class QuotePanel(BaseModel):
    direction: str = Field(min_length=1)
    quote_part: str


class QuoteDraft(BaseModel):
    panels: list[QuotePanel] = Field(min_length=3, max_length=3)


def quote_text(text: str) -> str:
    value = " ".join(text.split())
    closing_marks = {'"': '"', "'": "'", "“": "”", "‘": "’", "«": "»", "‹": "›", "「": "」", "『": "』"}
    while len(value) >= 2 and closing_marks.get(value[0]) == value[-1]:
        value = value[1:-1].strip()
    if value.count('"') == 1:
        value = value.strip('"').strip()
    return value


WORD_CONNECTORS = "'’‐‑-"
UNSPACED_SCRIPTS = ("CJK", "HIRAGANA", "KATAKANA", "THAI", "LAO", "KHMER", "MYANMAR")


def quote_break_allowed(text: str, offset: int) -> bool:
    if offset == len(text):
        return True

    left, right = text[offset - 1], text[offset]
    if category(right).startswith("M"):
        return False
    left_is_word = left.isalnum() or category(left).startswith("M") or left == "_"
    right_is_word = right.isalnum() or right == "_"
    if left_is_word and right_is_word:
        # These scripts can separate words without whitespace.
        return any(name(char, "").startswith(UNSPACED_SCRIPTS) for char in (left, right))
    if right in WORD_CONNECTORS and left_is_word:
        return offset + 1 == len(text) or not text[offset + 1].isalnum()
    if left in WORD_CONNECTORS and right_is_word:
        return offset < 2 or not (text[offset - 2].isalnum() or category(text[offset - 2]).startswith("M"))
    return True


def quote_storyboard(draft: QuoteDraft, text: str, author: str) -> Storyboard:
    parts = [" ".join(panel.quote_part.split()) for panel in draft.panels]
    original = quote_text(text)
    offset = 0
    for part in filter(None, parts):
        if not original.startswith(part, offset):
            raise ValueError("Quote parts must preserve the supplied words and punctuation in order.")
        offset += len(part)
        if not quote_break_allowed(original, offset):
            raise ValueError("Break the quote between words.")
        if original[offset:offset + 1] == " ":
            offset += 1
    single_word = re.fullmatch(rf"[^\w\s]*\w+(?:[{WORD_CONNECTORS}]\w+)*[^\w\s]*", original) is not None
    if offset != len(original) or not parts[-1] or (not parts[0] and not (single_word and not parts[1])):
        raise ValueError("Use the complete quote, with text in the first and last panels.")

    panels = []
    for index, (panel, part) in enumerate(zip(draft.panels, parts)):
        if not panel.direction.strip():
            raise ValueError("Give each panel a stage direction.")
        if part:
            if not any(parts[:index]):
                part = "“" + part
            elif not part.startswith(("...", "…")):
                part = "..." + part
            if index == 2:
                part += "”"
            elif not part.endswith(("...", "…")):
                part += "..."
        if index == 2 and author:
            part += f"\n- {author}"
        panels.append(Panel(direction=panel.direction.strip(), dialogue=part))
    return Storyboard(panels=panels, lettering="caption")


def reject_repeated_story(panels: Sequence[Panel], previous_stories: Sequence[Storyboard]) -> None:
    def directions(story_panels: Sequence[Panel]) -> list[list[str]]:
        return [re.findall(r"\w+", panel.direction.casefold()) for panel in story_panels]

    proposed = directions(panels)
    if any(proposed == directions(story.panels) for story in previous_stories):
        raise ModelRetry("These stage directions repeat a previous story. Change the setting, action, and ending.")


async def write_comic(
    request: ComicRequest, api_key: str, model_name: str, previous_stories: Sequence[Storyboard] = (),
    *, provider: TextModelProvider,
) -> Storyboard:
    source = request.model_dump(include={"kind", "character", "text"})
    if request.kind == GOAL_TYPE:
        source["goal_label"] = request.goal_label
    if request.kind in QUOTE_TYPES:
        source["text"] = quote_text(request.text)
    if request.kind == GREETING_TYPE:
        source["greeting_heading"] = request.greeting_heading or f"Dear {request.recipient}"
    if previous_stories:
        source["previous_stories"] = [story.model_dump(mode="json") for story in previous_stories]
    prompt = json.dumps(source, ensure_ascii=False)
    variation = f"\n{VARIATION_INSTRUCTIONS}" if previous_stories else ""
    model_settings: ModelSettings = {}
    if provider == "deepseek":
        base_url = "https://api.deepseek.com"
        provider_class = DeepSeekProvider
        model_settings["thinking"] = False
    else:
        base_url = "https://api.openai.com/v1"
        provider_class = OpenAIProvider
    async with AsyncOpenAI(api_key=api_key, base_url=base_url, max_retries=0, timeout=90.0) as client:
        model = OpenAIResponsesModel(model_name, provider=provider_class(openai_client=client))
        if request.kind in QUOTE_TYPES:
            writer = Agent(
                model, instructions=QUOTE_INSTRUCTIONS + variation, output_type=NativeOutput(QuoteDraft, strict=True),
                model_settings=model_settings, retries=1,
            )

            @writer.output_validator
            def validate_quote(draft: QuoteDraft) -> QuoteDraft:
                try:
                    story = quote_storyboard(draft, request.text, request.author)
                except ValueError as error:
                    raise ModelRetry(str(error)) from error
                reject_repeated_story(story.panels, previous_stories)
                return draft

            result = await writer.run(prompt)
            return quote_storyboard(result.output, request.text, request.author)

        instructions = GREETING_INSTRUCTIONS if request.kind == GREETING_TYPE else GOAL_INSTRUCTIONS
        writer = Agent(
            model,
            instructions=f"{instructions}\n{SPEECH_FORMAT}{variation}",
            output_type=NativeOutput(SpokenStoryboard, strict=True),
            model_settings=model_settings,
            retries=1 if previous_stories else 0,
        )

        if previous_stories:
            @writer.output_validator
            def validate_variation(story: SpokenStoryboard) -> SpokenStoryboard:
                reject_repeated_story(story.panels, previous_stories)
                return story

        result = await writer.run(prompt)
        return Storyboard(panels=list(result.output.panels))


def image_prompt(story: Storyboard, art_style: ArtStyle = DEFAULT_ART_STYLE) -> str:
    if story.lettering == "caption":
        instructions = (
            "Letter the supplied text verbatim in square-cornered manga narration boxes. Font size should be LARGER than usual by 50%. "
            "Use white boxes with black borders, no tails and no speech bubbles. "
            "Keep the last line of attribution, when supplied, immediately below the quote fragment (smaller font) "
            "as a separate line in the same box. Leave silent panels free of lettering. "
            "Keep the main character large in every panel: close-ups, shoulders-up, or waist-up only. "
            "No full-body, wide, or distant shots."
        )
        panels = [
            f"Panel {index}\n{panel.direction}\n"
            + (f"Narration box text:\n{panel.dialogue}" if panel.dialogue else "Silent panel.")
            for index, panel in enumerate(story.panels, start=1)
        ]
    else:
        instructions = "Draw each speech bubble with the supplied dialogue verbatim."
        panels = [
            f'Panel {index}\n{panel.direction}\nSpeech bubble: "{panel.dialogue}"'
            for index, panel in enumerate(story.panels, start=1)
        ]

    return "\n\n".join([
        "Generate a square (1:1) image with exactly three panels arranged in two equal-height rows:\n"
        "- Top row: Two side-by-side panels, each 50% wide.\n"
        "- Bottom row: One full-width panel.",
        instructions,
        "Use the stage directions for the artwork and keep them out of the lettering. Epic shots only.",
        *panels,
        ART_STYLE_PROMPTS[art_style],
    ])
