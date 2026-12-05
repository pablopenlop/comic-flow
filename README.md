# Comic Flow

Turn a goal, takeaway, quote, thought, or greeting into a three-panel comic.

1. Choose **Quote**, **Goal or Activity**, or **Greeting** and enter your text. For a goal or activity, enter a label such as **Lesson objective**, **Starter question**, or **New Year’s Resolution**. For a greeting, enter a heading such as **Happy birthday Alex!** and the greeting body. You can add an optional author for a quote. Choose a character and art style, then select **Write script**.
2. Review all three panels and select **Approve script and generate image**. OpenAI draws two side-by-side panels above one full-width panel. Goals use fresh dialogue to illustrate the original idea. Greetings show the heading and body above the artwork while the characters celebrate. Quotes unfold in square narration boxes, with optional author credit in the final panel.

New comics allow 50 characters for the title, goal or activity label, greeting heading, and quote author. Quotes, greeting bodies, and goal or activity text allow 300 characters.

The URL fragment links to the script or finished comic stored in `runs/`. The title defaults to **Comic title**. Edit it in the comic form or use the edit icon beside the gallery title. A Composition PNG includes the artwork and any goal or greeting caption.

## Animate a comic with Gemini Omni

Open **Media gallery** to preview or download the composition. Click the preview to open it in a new tab, or use **See full screen** on a composition or GIF. Expand **Raw PNG** farther down the card to see the original artwork. **Prepare movie for Omni** opens the lettering editor. **Generate video with Omni** saves the raw MP4. **Process movie** creates both a MOV and a looping GIF with a 12 px white border and a 2.58-second crossfade. You can also process a previously saved MP4 from the gallery.

Use the trash icon beside the comic title to permanently delete the comic and all its files. Use **Delete** next to an MP4, MOV, or GIF to remove just that file.

**Enhance text** is on by default in comic previews and composition PNGs. It redraws speech bubbles and quote captions from the saved script. Processed quote MOV and GIF exports follow the same setting, and speech bubble movie processing restores dialogue in XL Tight Boo.

Quote caption replacement uses the bundled [Uchiyama font](media-tools/fonts/Uchiyama.otf), released under CC0.

Processing uses FFmpeg, FFprobe, Node.js 22 or later, and Pillow. Dialogue restoration needs three detectable speech bubbles. For quote videos generated in the app, processing restores the original lettering in the edited parts of the caption boxes.

1. Open **Media gallery** and select **Prepare movie for Omni** on a finished comic. The editor automatically clears lettering in detected speech bubbles and fills the interiors of rectangular quote captions white. Click a blank spot inside any missed box, or drag over the remaining text. The drag fills with white for quotes and uses the color at the start of the drag for speech bubbles. **Undo** reverses your manual edits and keeps the automatic cleanup.
2. The preview centers the comic at its original pixel size on a white 16:9 canvas. **Download 16:9 PNG** saves a separate copy. The source comic stays intact, and any lettering edits apply to the preview.
3. Click **Generate video with Omni** to submit the padded preview and automatically save the MP4 alongside the comic in `runs/<comic-id>/`. The editor shows the saved path. Comic Flow uses the animation prompt and video settings in `app.py` and a paid Gemini API key. You can also download the PNG and attach it in [Gemini](https://gemini.google.com/) using **Create video**.
4. With FFmpeg installed, run the converter from the project root to make a looping GIF with a 10-frame crossfade. Use `--mode boomerang` for a six-second forward-and-reverse loop or `--mode normal` to repeat the clip from the beginning with no added pause. The converter prints the output path.

```sh
python3 media-tools/boomerang.py "/path/to/your-video.mp4"
python3 media-tools/boomerang.py "/path/to/your-video.mp4" --mode boomerang
python3 media-tools/boomerang.py "/path/to/your-video.mp4" --mode normal
```

Pass the comic's run folder with `--comic-run` to restore dialogue and the lesson caption. The export crops away the Omni padding, aligns the caption with the artwork, and adds a thin white margin. Captioning uses Node.js and Pillow and works with all three loop modes.

```sh
.venv/bin/python media-tools/boomerang.py "/path/to/your-video.mp4" --comic-run "runs/<comic-id>"
.venv/bin/python media-tools/boomerang.py "/path/to/your-video.mp4" --comic-run "runs/<comic-id>" --format both --dialogue-font "/path/to/font.otf"
```

## Run locally

From the `comic-flow` directory, install the dependencies and start the server.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8765
```

Open [Comic Flow](http://127.0.0.1:8765). Set the keys in `.env` using [.env.example](.env.example). Process environment values take precedence.

| Setting | Used for |
| --- | --- |
| `DEEPSEEK_API_KEY` | Writing the comic script |
| `DEEPSEEK_MODEL` | Writer model, defaults to `deepseek-flash` |
| `OPENAI_API_KEY` | Generating the comic image. The app can also read the existing prototype key |
| `GEMINI_API_KEY` | Submitting the padded image to Gemini Omni |
