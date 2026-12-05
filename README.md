# Comic Flow

Comic Flow is a local web app that turns a goal, quote, or greeting into a three-panel comic. Review the storyboard before generating the artwork, then download a PNG or animate the comic and export a MOV or looping GIF.

## Run locally

Use Python 3.11 or later. Lettering enhancement and captioned video exports also use Node.js 22 or later. Movie conversion needs `ffmpeg` and `ffprobe` on your `PATH`, with `libx264` available for MOV exports.

```sh
git clone https://github.com/pablopenlop/comic-flow.git
cd comic-flow
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

Fill in the settings for the features you want to use, then start the server.

```sh
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8765
```

Open [Comic Flow](http://127.0.0.1:8765).

## Configuration

Set these variables in `.env` or in the server environment. Nonempty environment values take precedence. Keep API keys in your local `.env` or server environment.

| Variable | Required for | Value |
| --- | --- | --- |
| `TEXT_MODEL_PROVIDER` | Storyboards | `deepseek` or `openai` |
| `TEXT_MODEL` | Storyboards | A model that supports structured output through the selected provider’s Responses API |
| `TEXT_MODEL_API_KEY` | Storyboards | An API key for the selected text provider |
| `OPENAI_API_KEY` | Artwork | An OpenAI API key with access to the configured image model |
| `GEMINI_API_KEY` | Animation | A Gemini API key with access to Gemini Omni video generation |

The [example configuration](.env.example) uses DeepSeek with `deepseek-flash`. To use OpenAI for storyboards, set `TEXT_MODEL_PROVIDER=openai` and supply an OpenAI model ID and key in `TEXT_MODEL` and `TEXT_MODEL_API_KEY`. Artwork still uses `OPENAI_API_KEY` independently of the storyboard provider.

The app’s [image and animation defaults](app.py) require access to `gpt-image-2.5-flare` and `gemini-omni-1.2-flash`, respectively.

## Create and export a comic

1. Choose **Quote**, **Goal or Activity**, or **Greeting**. Enter the text, select a character and art style, and click **Write script**.
2. Review the three panels. Click **Try a different story** for a new storyboard, or **Approve script and generate image** to render it.
3. Use **Media gallery** to download the composition PNG or view the raw artwork. **Enhance text** redraws the lettering from the saved script when Comic Flow can detect the speech bubbles or caption boxes.
4. To animate a finished comic, choose **Prepare movie for Omni** in the gallery. Review the lettering cleanup, click inside missed boxes or drag over remaining text, then click **Generate video with Omni**. You can also download the padded 16:9 PNG.
5. On a saved MP4, choose **Process movie** to export a MOV and a looping GIF. Comic Flow crops away the padding and restores the lettering where it can.

## Convert a video from the command line

Run the converter from the repository root. The default makes a crossfaded GIF. Use `--mode boomerang` for forward-and-reverse playback or `--mode normal` for a simple repeat.

```sh
.venv/bin/python media-tools/boomerang.py /path/to/clip.mp4
.venv/bin/python media-tools/boomerang.py /path/to/clip.mp4 --mode boomerang
```

For an Omni video generated from a saved comic, pass its run folder to restore the dialogue and lesson caption. Use `--format both` to write a MOV and a GIF.

```sh
.venv/bin/python media-tools/boomerang.py /path/to/clip.mp4 --comic-run runs/COMIC_ID --format both
```

## Local files and provider requests

Comic Flow stores storyboards, artwork, and media in `runs/`. The URL fragment identifies a saved comic on the running instance. Deleting a comic in the gallery removes its run folder and saved media.

Writing a storyboard sends your text and character choice to the selected text provider. Artwork generation sends the storyboard to OpenAI, and animation sends the prepared PNG to Gemini. Those requests may incur charges on your provider accounts.
