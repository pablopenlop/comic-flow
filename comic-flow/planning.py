import json
import re
from collections.abc import Sequence
from typing import Literal

from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_ai import Agent, ModelRetry, NativeOutput
from pydantic_ai.models.openai import OpenAIResponsesModel
from pydantic_ai.providers.deepseek import DeepSeekProvider

DEFAULT_TEXT_MODEL = "deepseek-flash"
DEFAULT_LESSON_TITLE = "Your lesson"
ArtStyle = Literal["anime", "manga"]
DEFAULT_ART_STYLE: ArtStyle = "anime"
ART_STYLE_PROMPTS = {
    "anime": "Full-color anime art style.",
    "manga": "Black-and-white manga art style throughout, with black ink and grayscale screentones.",
}
QUOTE_TYPES = ("Quote", "Motivational quote", "Thought", "Mental note")
GREETING_TYPE = "Greeting"
CONTEXT_TYPES = (
    "Lesson objective", "Objective", "Personal (life) goal", "Learning goal",
    "Starter question", "Key takeaway", "Key Term definition", *QUOTE_TYPES, GREETING_TYPE,
)
SPEECH_FORMAT = """Write exactly three panels in reading order. Give each panel a brief
stage direction naming the selected character and one spoken line of at most 10 words
from that character, without quotation marks."""
GOAL_INSTRUCTIONS = """Use a dramatic situation in the selected character's world to
add context to the supplied idea. Show why the objective, goal, question, takeaway,
or definition matters through concrete actions, stakes, or consequences. The original
text will be displayed above the comic. Use fresh, in-character dialogue grounded
in the scene and avoid repeating or paraphrasing the source as dialogue.
The selected character should address another popular character from
the same franchise."""
GREETING_INSTRUCTIONS = """Show characters in an extreme state of excitement and
disbelief at the recipient's achievement. Escalate from stunned surprise to an
over-the-top celebration. Use the greeting as context and react to the achievement
in fresh, in-character dialogue. The original greeting will appear verbatim above
the comic under the recipient's name. If the achievement is unspecified, celebrate
it without inventing personal details."""
QUOTE_INSTRUCTIONS = """Build an epic visual sequence around the supplied quote,
thought, or mental note, applied to the selected character in each stage direction. Dramatic+epic action and composition.
**AIM FOR 3 contiguous parts, one per panel**. **Use three panels whenever possible.**
Only if two beats feel VERY natural put
them in panels 1 and 3 and leave panel 2 silent. For a one-word quote, use two silent
panels and place the word in panel 3. Keep the final part as short as
possible for maximum impact. Copy the original words and punctuation exactly into
quote_part. The application adds the surrounding quotation marks, ellipses on both
sides of each cut, and author credit. Visualize the meaning through the action and
composition. Add additional characters/opponents from the franchise if relevant.
All lettering is narration in square-cornered manga caption boxes."""
VARIATION_INSTRUCTIONS = """Write a genuinely different story from the examples in previous_stories.
Keep the supplied source and selected character. Invent a different setting, central action,
visual idea, and ending. Changing the wording or camera angles alone is insufficient.
Treat previous_stories as examples to avoid. For quotes, preserve the original words."""


class LessonTitle(BaseModel):
    lesson_title: str = Field(default=DEFAULT_LESSON_TITLE, max_length=40)

    @field_validator("lesson_title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        return " ".join(value.split()) or DEFAULT_LESSON_TITLE


class ComicRequest(LessonTitle):
    model_config = ConfigDict(extra="forbid")

    kind: str
    character: str
    text: str = Field(max_length=3200)
    author: str = Field(default="", max_length=80)
    recipient: str = Field(default="", max_length=80)
    art_style: ArtStyle = DEFAULT_ART_STYLE

    @field_validator("kind")
    @classmethod
    def require_context_type(cls, value: str) -> str:
        value = value.strip()
        if value not in CONTEXT_TYPES:
            raise ValueError("Choose a valid context type.")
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

    @model_validator(mode="after")
    def validate_context_details(self):
        if self.kind == GREETING_TYPE and not self.recipient:
            raise ValueError("Enter the greeting recipient's name.")
        if self.kind in QUOTE_TYPES and not quote_text(self.text):
            raise ValueError("Enter the words of the quote.")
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


def quote_storyboard(draft: QuoteDraft, text: str, author: str) -> Storyboard:
    parts = [" ".join(panel.quote_part.split()) for panel in draft.panels]
    original = quote_text(text)
    remaining = original
    for part in filter(None, parts):
        if not remaining.startswith(part):
            raise ValueError("Quote parts must preserve the supplied words and punctuation in order.")
        remaining = remaining[len(part):].lstrip()
    single_word = re.fullmatch(r"[^\w\s]*\w+[^\w\s]*", original) is not None
    if remaining or not parts[-1] or (not parts[0] and not (single_word and not parts[1])):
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
) -> Storyboard:
    source = request.model_dump(include={"kind", "character", "text", "recipient"})
    if request.kind in QUOTE_TYPES:
        source["text"] = quote_text(request.text)
        source.pop("recipient")
    if previous_stories:
        source["previous_stories"] = [story.model_dump(mode="json") for story in previous_stories]
    prompt = json.dumps(source, ensure_ascii=False)
    variation = f"\n{VARIATION_INSTRUCTIONS}" if previous_stories else ""
    async with AsyncOpenAI(
        api_key=api_key, base_url="https://api.deepseek.com", max_retries=0, timeout=90.0,
    ) as client:
        model = OpenAIResponsesModel(model_name, provider=DeepSeekProvider(openai_client=client))
        if request.kind in QUOTE_TYPES:
            writer = Agent(
                model, instructions=QUOTE_INSTRUCTIONS + variation, output_type=NativeOutput(QuoteDraft, strict=True),
                model_settings={"thinking": False}, retries=1,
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
            model_settings={"thinking": False},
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
            "as a separate line in the same box. Leave silent panels free of lettering."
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
