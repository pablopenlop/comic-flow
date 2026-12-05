"""Defaults, limits, and prompt text shared by Comic Flow."""

from typing import Literal

DEFAULT_LESSON_TITLE = "Comic title"
TITLE_MAX_LENGTH = 50
HEADING_MAX_LENGTH = 50
AUTHOR_MAX_LENGTH = 50
QUOTE_MAX_LENGTH = 300
BODY_MAX_LENGTH = 300
ArtStyle = Literal["anime", "manga"]
TextModelProvider = Literal["deepseek", "openai"]
DEFAULT_ART_STYLE: ArtStyle = "anime"
ART_STYLE_PROMPTS = {
    "anime": "Full-color anime art style.",
    "manga": "Black-and-white manga art style throughout, with black ink and grayscale screentones.",
}
QUOTE_TYPES = ("Quote", "Motivational quote", "Thought", "Mental note")
GOAL_TYPE = "Goal"
GREETING_TYPE = "Greeting"
CONTEXT_TYPES = (
    GOAL_TYPE, "Lesson objective", "Objective", "Personal (life) goal", "Learning goal",
    "Starter question", "Key takeaway", "Key Term definition", *QUOTE_TYPES, GREETING_TYPE,
)
SPEECH_FORMAT = """Write exactly three panels in reading order. Give each panel a brief
stage direction naming the selected character and one spoken line of at most 10 words
from that character, without quotation marks."""
GOAL_INSTRUCTIONS = """Use a dramatic situation in the selected character's world to
add context to the supplied idea. Show why the objective, goal, activity, question,
takeaway, or definition matters through concrete actions, stakes, or consequences. The original
text will be displayed above the comic. Use fresh, in-character dialogue grounded
in the scene and avoid repeating or paraphrasing the source as dialogue.
The selected character should address another popular character from
the same franchise."""
GREETING_INSTRUCTIONS = """Show characters in an extreme state of excitement. Escalate
from surprise to an over-the-top celebration. Use the greeting heading and body to
identify the occasion and react to it in fresh, in-character dialogue. The heading
and body will appear verbatim above the comic. If the occasion is unspecified,
celebrate without inventing personal details."""
QUOTE_INSTRUCTIONS = """Build an epic visual sequence around the supplied quote,
thought, or mental note, applied to the selected character in each stage direction.
Dramatic+epic action and composition. Frame the selected character in close-up,
shoulders-up, or waist-up shots only. Keep them large in the foreground, with
their expression or action clearly readable. Forbid full-body shots, wide shots,
distant figures, and tiny silhouettes. Show the setting behind or around the
character without pulling the camera back.
**AIM FOR 3 contiguous parts, one per panel**. **Use three panels whenever possible.**
Only if two beats feel VERY natural put
them in panels 1 and 3 and leave panel 2 silent. For a one-word quote, use two silent
panels and place the word in panel 3. Keep the final part as short as
possible for maximum impact. Copy the original words and punctuation exactly into
quote_part. The application adds the surrounding quotation marks, ellipses on both
sides of each cut, and author credit. Visualize the meaning through the action and
composition. Add a second character from the same franchise and their role directly helps illustrate the quote. 
Identify them by name in every panel they appear in. 
Never invent or add unnamed students, opponents, bystanders, or background characters.
All lettering is narration in square-cornered manga caption boxes."""
VARIATION_INSTRUCTIONS = """Write a genuinely different story from the examples in previous_stories.
Keep the supplied source and selected character. Invent a different setting, central action,
visual idea, and ending. Changing the wording or camera angles alone is insufficient.
Treat previous_stories as examples to avoid. For quotes, preserve the original words."""
