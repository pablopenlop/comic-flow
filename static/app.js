import { requestJson } from "./api.js";
import {
  canEnhanceText, contextHeading, downloadComicPng, reletteredPngUrl, renderComicPng,
  setTextReplacement, shouldReplaceText,
} from "./comic-png.js";
import { updateCharacterCounts } from "./form-fields.js";

const form = document.querySelector("#lesson");
const lessonName = form.elements.lesson_title;
const kind = form.elements.kind;
const character = form.elements.character;
const artStyle = form.elements.art_style;
const text = form.elements.text;
const textLabel = document.querySelector("#text-label");
const goalLabel = form.elements.goal_label;
const author = form.elements.author;
const greetingHeading = form.elements.greeting_heading;
const status = document.querySelector("#status");
const output = document.querySelector("#output");
const reviewTitle = document.querySelector("#output-title");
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
const replaceDownloadOption = document.querySelector("#replace-download-option");
const replaceDownloadText = document.querySelector("#replace-download-text");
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
  const option = kind.selectedOptions[0];
  const { nameField, placeholder, textLabel: label, limit } = option.dataset;
  textLabel.textContent = label ?? option.textContent;
  text.placeholder = placeholder ?? "";
  text.dataset.limit = limit;
  for (const input of [goalLabel, author, greetingHeading]) {
    const active = input.name === nameField;
    input.disabled = busy || !active;
    input.parentElement.hidden = !active;
  }
  updateCharacterCounts(form);
}

function showArtwork() {
  const enhanced = !replaceDownloadOption.hidden && replaceDownloadText.checked;
  art.src = enhanced ? reletteredPngUrl(run.id) : run.image;
}

function show(next) {
  run = next;
  lessonName.value = run.request.lesson_title ?? lessonName.defaultValue;
  artStyle.value = run.request.art_style ?? "anime";
  if (run.request.character) {
    kind.value = [...kind.options].some(option => option.value === run.request.kind)
      ? run.request.kind : run.lettering === "caption" ? "Quote" : "Goal";
    character.value = run.request.character;
    text.value = run.request.text;
    goalLabel.value = kind.value === "Goal" ? run.request.goal_label || run.request.kind || "Goal" : "";
    author.value = run.request.author ?? "";
    greetingHeading.value = kind.value === "Greeting" ? contextHeading(run.request) : "";
  }
  if (run.image) {
    output.removeAttribute("aria-labelledby");
    output.setAttribute("aria-label", "Comic preview");
  } else {
    output.removeAttribute("aria-label");
    output.setAttribute("aria-labelledby", reviewTitle.id);
  }
  reviewTitle.hidden = Boolean(run.image);
  review.hidden = Boolean(run.image);
  comic.hidden = !run.image;
  fullscreen.hidden = !run.image;
  download.hidden = !run.image;
  replaceDownloadOption.hidden = !run.image || !canEnhanceText(run);
  replaceDownloadText.checked = shouldReplaceText(run.id);
  const narration = run.lettering === "caption";
  if (run.image) {
    art.alt = run.alt;
    showArtwork();
    caption.hidden = narration;
    captionHeading.textContent = contextHeading(run.request);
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
  const saved = await requestJson(`/api/runs/${current.id}/title`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ lesson_title: value }),
  });
  if (run === current) current.request.lesson_title = saved.request.lesson_title;
}

lessonName.addEventListener("change", async () => {
  if (!lessonName.reportValidity()) return;
  lessonName.value = currentLessonTitle();
  updateCharacterCounts(form);
  if (!run?.image) return;
  try {
    await saveLessonTitle();
  } catch (error) {
    message(error.message, true);
  }
});

document.addEventListener("comic-flow:title", event => {
  const { runId, lessonTitle } = event.detail;
  if (run?.id !== runId) return;
  run.request.lesson_title = lessonTitle;
  lessonName.value = lessonTitle;
  updateCharacterCounts(form);
});

document.addEventListener("comic-flow:deleted", event => {
  if (run?.id !== event.detail.runId) return;
  run = undefined;
  form.reset();
  updateContextFields();
  history.replaceState(null, "", location.pathname + location.search);
  output.removeAttribute("aria-label");
  output.setAttribute("aria-labelledby", reviewTitle.id);
  reviewTitle.hidden = false;
  review.hidden = true;
  comic.hidden = true;
  fullscreen.hidden = true;
  download.hidden = true;
  replaceDownloadOption.hidden = true;
  art.removeAttribute("src");
  message("Your three-panel script will appear here.");
});

replaceDownloadText.addEventListener("change", () => {
  if (run?.image) setTextReplacement(run.id, replaceDownloadText.checked);
});

document.addEventListener("comic-flow:replacement", event => {
  const { runId, enabled } = event.detail;
  if (run?.id !== runId || !run.image) return;
  replaceDownloadText.checked = enabled;
  message("");
  showArtwork();
});

form.addEventListener("input", event => {
  if (event.target === lessonName) {
    updateCharacterCounts(form);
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
  if (!run || run.image || tryVariant.disabled || !lessonName.reportValidity()) return;
  const options = { lesson_title: currentLessonTitle(), art_style: artStyle.value };
  setBusy(true);
  message("Writing a different story…");
  try {
    show(await requestJson(`/api/runs/${run.id}/variant`, {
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
    show(await requestJson("/api/comics", {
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
  if (!run || run.image || approve.disabled || !lessonName.reportValidity()) return;
  setBusy(true);
  message("Generating one image for all three panels…");
  try {
    await saveLessonTitle();
    show(await requestJson(`/api/runs/${run.id}/render`, {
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

art.addEventListener("error", () => {
  if (run?.image && art.getAttribute("src") === reletteredPngUrl(run.id)) {
    art.src = run.image;
    message("Couldn’t enhance this comic. Showing the original artwork.");
  }
});

download.addEventListener("click", async () => {
  const { id, image, request } = run;
  const reletterRunId = !replaceDownloadOption.hidden && replaceDownloadText.checked ? id : undefined;
  const canvas = document.createElement("canvas");
  download.disabled = true;
  replaceDownloadText.disabled = true;
  message(reletterRunId ? "Replacing lettering…" : "");
  try {
    await renderComicPng(canvas, image, captionText, request, { reletterRunId });
    await downloadComicPng(canvas, id);
    message("");
  } catch (error) {
    message(reletterRunId ? error.message : "The PNG could not be downloaded. Try again.", true);
  } finally {
    download.disabled = false;
    replaceDownloadText.disabled = false;
  }
});

async function restoreComic() {
  const id = location.hash.slice(1);
  if (!/^[\da-f-]{36}$/i.test(id)) return;
  setBusy(true);
  message("Loading your comic…");
  try {
    show(await requestJson(`/api/runs/${id}`));
  } catch (error) {
    message(error.message, true);
  } finally {
    setBusy(false);
  }
}

updateContextFields();
restoreComic();
