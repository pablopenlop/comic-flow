# Comic Flow

Turn a goal, takeaway, quote, thought, or greeting into a three-panel comic.

1. Choose a context type, character, and art style, then select **Write script**. You can add an optional author for a quote or enter the recipient's name for a greeting.
2. Review all three panels and select **Approve script and generate image**. OpenAI draws two side-by-side panels above one full-width panel. Goals use fresh dialogue to illustrate the original idea. Greetings retain the original message above the artwork under **Dear {name}** while the characters celebrate. Quotes unfold in square narration boxes, with optional author credit in the final panel.

The URL fragment links to the script or finished comic stored in `runs/`. The lesson name defaults to **Your lesson** and can be changed on a finished comic. A downloaded PNG includes the lesson title, artwork, and framed caption.

## Animate a comic with Gemini Omni

Open **Media gallery** to see the **Raw PNG**, preview and download the **Composition PNG** with the lesson title and objective above the artwork, and view any MP4, MOV, and GIF files in the run folder. **Prepare movie for Omni** opens the lettering editor. **Generate video with Omni** saves the raw MP4. **Process movie** creates both a MOV and a looping GIF with XL Tight Boo dialogue, the lesson caption, a 12 px white border, and a 2.58-second crossfade. You can also process a previously saved MP4 from the gallery.

Processing uses FFmpeg, FFprobe, Node.js 22 or later, and Pillow. Dialogue restoration needs three detectable speech bubbles. For quote videos generated in the app, processing restores the original lettering in the edited parts of the caption boxes.

1. Open a finished comic and click **Prepare for Omni**. The editor automatically clears lettering in detected speech bubbles and fills the interiors of rectangular quote captions white. Click a blank spot inside any missed box or use **Fill rectangle**. The rectangle fills with white for quotes and with the color at the start of your drag for speech bubbles. **Undo** reverses the automatic pass or a manual edit.
2. The preview centers the comic at its original pixel size on a white 16:9 canvas. **Download 16:9 PNG** saves a separate copy. The source comic stays intact, and any lettering edits apply to the preview.
3. Click **Generate video with Omni** to submit the padded preview and automatically save the MP4 alongside the comic in `runs/<comic-id>/`. The editor shows the saved path. Comic Flow uses the animation prompt and video settings in `app.py` and a paid Gemini API key. You can also download the PNG and attach it in [Gemini](https://gemini.google.com/) using **Create video**.
4. With FFmpeg installed, run the converter from the project root to make a looping GIF with a 10-frame crossfade. Use `--mode boomerang` for a six-second forward-and-reverse loop or `--mode normal` to repeat the clip from the beginning with no added pause. The converter prints the output path.

```sh
python3 gif/boomerang.py "/path/to/your-video.mp4"
python3 gif/boomerang.py "/path/to/your-video.mp4" --mode boomerang
python3 gif/boomerang.py "/path/to/your-video.mp4" --mode normal
```

Pass the comic's run folder with `--comic-run` to restore dialogue and the lesson caption. The export crops away the Omni padding, aligns the caption with the artwork, and adds a thin white margin. Captioning uses Node.js and Pillow and works with all three loop modes.

```sh
comic-flow/.venv/bin/python -m pip install 'Pillow>=10.1'
comic-flow/.venv/bin/python gif/boomerang.py "/path/to/your-video.mp4" --comic-run "comic-flow/runs/<comic-id>"
comic-flow/.venv/bin/python gif/boomerang.py "/path/to/your-video.mp4" --comic-run "comic-flow/runs/<comic-id>" --format both --dialogue-font "/path/to/font.otf"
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
