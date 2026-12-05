import { contextHeading, downloadComicPng, renderComicPng } from "./comic-png.js";

const form = document.querySelector("#lesson");
const lessonName = form.elements.lesson_title;
const kind = form.elements.kind;
const character = form.elements.character;
const artStyle = form.elements.art_style;
const text = form.elements.text;
const textLabel = document.querySelector("#text-label");
const author = form.elements.author;
const recipient = form.elements.recipient;
const status = document.querySelector("#status");
const output = document.querySelector("#output");
const reviewTitle = document.querySelector("#output-title");
const title = document.querySelector("#comic-title");
const review = document.querySelector("#review");
const panels = document.querySelector("#panels");
const approve = document.querySelector("#approve");
const tryVariant = document.querySelector("#try-variant");
const comic = document.querySelector("#comic");
const art = document.querySelector("#art");
const caption = document.querySelector("#caption");
const captionHeading = document.querySelector("#caption-heading");
const captionText = document.querySelector("#caption-text");
const download = document.querySelector("#download-png");
const openOmni = document.querySelector("#open-omni");
const fullscreen = document.querySelector("#fullscreen");
const presentation = document.querySelector("#presentation");

let run;

function message(copy, error = false) {
  status.textContent = copy;
  status.hidden = !copy;
  status.classList.toggle("error", error);
}

function setBusy(busy) {
  for (const control of form.elements) control.disabled = busy;
  updateContextFields(busy);
  approve.disabled = busy;
  tryVariant.disabled = busy;
}

function updateContextFields(busy = false) {
  const field = kind.selectedOptions[0]?.dataset.nameField;
  textLabel.textContent = kind.value;
  for (const input of [author, recipient]) {
    const active = input.name === field;
    input.disabled = busy || !active;
    input.parentElement.hidden = !active;
  }
}

async function request(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) {
    const { detail } = await response.json().catch(() => ({}));
    throw new Error(
      Array.isArray(detail) ? detail[0]?.msg.replace(/^Value error, /, "") :
        detail || "The server could not complete the request."
    );
  }
  return response.json();
}

function show(next) {
  run = next;
  lessonName.value = run.request.lesson_title ?? lessonName.defaultValue;
  artStyle.value = run.request.art_style ?? "anime";
  if (run.request.character) {
    if ([...kind.options].some(option => option.value === run.request.kind)) {
      kind.value = run.request.kind;
    }
    character.value = run.request.character;
    text.value = run.request.text;
    author.value = run.request.author ?? "";
    recipient.value = run.request.recipient ?? "";
  }
  output.setAttribute("aria-labelledby", run.image ? title.id : reviewTitle.id);
  reviewTitle.hidden = Boolean(run.image);
  review.hidden = Boolean(run.image);
  comic.hidden = !run.image;
  fullscreen.hidden = !run.image;
  download.hidden = !run.image;
  openOmni.hidden = !run.image;
  openOmni.dataset.runId = run.id;
  openOmni.dataset.image = run.image ?? "";
  openOmni.dataset.lettering = run.lettering;
  const narration = run.lettering === "caption";
  if (run.image) {
    title.textContent = currentLessonTitle();
    art.alt = run.alt;
    art.src = run.image;
    caption.hidden = narration;
    captionHeading.textContent = contextHeading(run.request.kind, run.request.recipient);
    captionText.textContent = narration ? "" : run.request.text;
    message("");
  } else {
    panels.replaceChildren(...run.panels.map((panel, index) => {
      const item = document.createElement("li");
      const heading = document.createElement("strong");
      const direction = document.createElement("p");
      const dialogue = document.createElement("blockquote");
      heading.textContent = `Panel ${index + 1}`;
      direction.textContent = panel.direction;
      item.append(heading, direction);
      if (panel.dialogue) {
        dialogue.textContent = narration ? panel.dialogue : `“${panel.dialogue}”`;
        dialogue.classList.toggle("narration-box", narration);
        item.append(dialogue);
      }
      return item;
    }));
    message(narration
      ? "Review the stage directions and narration, then approve the script to generate the image."
      : "Review the stage directions and dialogue, then approve the script to generate the image.");
  }
  history.replaceState(null, "", `#${run.id}`);
}

function currentLessonTitle() {
  return lessonName.value.trim().replace(/\s+/gu, " ") || lessonName.defaultValue;
}

async function saveLessonTitle() {
  const current = run;
  const value = currentLessonTitle();
  if (!current || value === current.request.lesson_title) return;
  const saved = await request(`/api/runs/${current.id}/title`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ lesson_title: value }),
  });
  if (run === current) current.request.lesson_title = saved.request.lesson_title;
}

lessonName.addEventListener("change", async () => {
  lessonName.value = currentLessonTitle();
  if (!run?.image) return;
  try {
    await saveLessonTitle();
  } catch (error) {
    message(error.message, true);
  }
});

form.addEventListener("input", event => {
  if (event.target === lessonName) {
    if (run?.image) title.textContent = currentLessonTitle();
    return;
  }
  if (event.target === artStyle) return;
  updateContextFields();
  if (!run || run.image) return;
  run = undefined;
  review.hidden = true;
  history.replaceState(null, "", location.pathname + location.search);
  message("Write a new script to review your changes.");
});

tryVariant.addEventListener("click", async () => {
  if (!run || run.image || tryVariant.disabled) return;
  const options = { lesson_title: currentLessonTitle(), art_style: artStyle.value };
  setBusy(true);
  message("Writing a different story…");
  try {
    show(await request(`/api/runs/${run.id}/variant`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(options),
    }));
  } catch (error) {
    message(error.message, true);
  } finally {
    setBusy(false);
    tryVariant.focus();
  }
});

form.addEventListener("submit", async event => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(form));
  if (!data.text.trim()) {
    message("Enter your text.", true);
    text.focus();
    return;
  }
  setBusy(true);
  message("Writing your script…");
  try {
    show(await request("/api/comics", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    }));
    if (output.getBoundingClientRect().top > window.innerHeight) output.scrollIntoView();
  } catch (error) {
    message(error.message, true);
  } finally {
    setBusy(false);
  }
});

approve.addEventListener("click", async () => {
  if (!run || run.image || approve.disabled) return;
  setBusy(true);
  message("Generating one image for all three panels…");
  try {
    await saveLessonTitle();
    show(await request(`/api/runs/${run.id}/render`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ art_style: artStyle.value }),
    }));
  } catch (error) {
    message(error.message, true);
  } finally {
    setBusy(false);
  }
});

function updateFullscreenButton() {
  const expanded = document.fullscreenElement === output || presentation.open;
  fullscreen.textContent = expanded ? "Exit full screen" : "Full screen";
}

fullscreen.addEventListener("click", async () => {
  if (presentation.open) {
    presentation.close();
  } else if (document.fullscreenElement === output) {
    await document.exitFullscreen();
  } else {
    if (document.fullscreenEnabled) {
      try {
        await output.requestFullscreen();
        return;
      } catch {
        // Use the presentation dialog when an embedded browser denies fullscreen.
      }
    }
    presentation.append(output);
    presentation.showModal();
    fullscreen.focus();
    updateFullscreenButton();
  }
});

document.addEventListener("fullscreenchange", updateFullscreenButton);
presentation.addEventListener("close", () => {
  document.querySelector(".workspace").append(output);
  updateFullscreenButton();
  fullscreen.focus();
});

art.addEventListener("load", () => {
  const width = 70 * art.naturalWidth / art.naturalHeight;
  comic.style.setProperty("--presentation-width", `${width}dvh`);
});

download.addEventListener("click", async () => {
  const { id, image, request } = run;
  const canvas = document.createElement("canvas");
  download.disabled = true;
  try {
    await renderComicPng(canvas, image, title, captionText, request, currentLessonTitle());
    await downloadComicPng(canvas, id);
  } catch {
    message("The PNG could not be downloaded. Try again.", true);
  } finally {
    download.disabled = false;
  }
});

async function restoreComic() {
  const id = location.hash.slice(1);
  if (!/^[\da-f-]{36}$/i.test(id)) return;
  setBusy(true);
  message("Loading your comic…");
  try {
    show(await request(`/api/runs/${id}`));
  } catch (error) {
    message(error.message, true);
  } finally {
    setBusy(false);
  }
}

updateContextFields();
restoreComic();
