import { mediaRequest, processMovie } from "./media.js";
import { contextHeading, downloadComicPng, renderComicPng } from "./comic-png.js";

const gallery = document.querySelector("#gallery");
const workspace = document.querySelector(".workspace");
const toggle = document.querySelector("#toggle-gallery");
const refresh = document.querySelector("#refresh-gallery");
const grid = document.querySelector("#gallery-grid");
const status = document.querySelector("#gallery-status");
const cards = new Map();
const date = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

function button(text, onClick) {
  const control = document.createElement("button");
  control.type = "button";
  control.className = "secondary";
  control.textContent = text;
  control.addEventListener("click", onClick);
  return control;
}

function addMedia(card, file) {
  const previous = card.files.get(file.name);
  if (previous?.modified === file.modified) return;
  card.media.hidden = false;
  const row = document.createElement("li");
  const details = document.createElement("details");
  const summary = document.createElement("summary");
  const label = { mp4: "Omni MP4", mov: "MOV", gif: "GIF" }[file.type];
  const time = document.createElement("time");
  time.dateTime = file.modified;
  time.textContent = date.format(new Date(file.modified));
  summary.append(label, time);
  summary.title = file.name;

  const link = document.createElement("a");
  const versionedUrl = `${file.url}?v=${encodeURIComponent(file.modified)}`;
  link.href = versionedUrl;
  link.download = file.name;
  link.textContent = `Download ${label}`;
  details.append(summary, link);
  details.addEventListener("toggle", () => {
    if (!details.open) {
      details.querySelector("video")?.pause();
      return;
    }
    if (details.querySelector(".gallery-preview")) return;
    const preview = document.createElement(file.type === "gif" ? "img" : "video");
    preview.className = "gallery-preview";
    if (file.type === "gif") {
      preview.alt = `Animated ${card.title} comic`;
    } else {
      preview.controls = true;
      preview.playsInline = true;
      preview.preload = "metadata";
      preview.setAttribute("aria-label", `${card.title} ${label}`);
      preview.addEventListener("error", () => {
        const note = document.createElement("p");
        note.className = "gallery-preview";
        note.textContent = "This browser couldn’t preview the video.";
        preview.replaceWith(note);
      }, { once: true });
    }
    preview.src = versionedUrl;
    details.insertBefore(preview, link);
  });
  row.append(details);
  if (file.type === "mp4") {
    row.append(button("Process movie", async event => {
      const control = event.currentTarget;
      control.disabled = true;
      card.status.textContent = "Processing MOV and GIF…";
      try {
        await processMovie(card.id, file);
        card.status.textContent = "MOV and GIF saved.";
      } catch (error) {
        card.status.textContent = error.message;
      } finally {
        control.disabled = false;
      }
    }));
  }
  card.files.set(file.name, { modified: file.modified, row });
  if (previous) {
    const expanded = previous.row.querySelector("details").open;
    previous.row.replaceWith(row);
    details.open = expanded;
  } else {
    card.media.prepend(row);
  }
}

function renderCard(comic) {
  const element = document.createElement("article");
  element.className = "gallery-card";
  const cover = document.createElement("a");
  cover.className = "gallery-cover";
  cover.href = comic.image;
  cover.target = "_blank";
  cover.rel = "noopener";
  const image = document.createElement("img");
  image.src = comic.image;
  image.alt = comic.alt;
  image.loading = "lazy";
  const rawLabel = document.createElement("span");
  rawLabel.textContent = "Raw PNG";
  cover.append(image, rawLabel);
  const title = document.createElement("h3");
  title.dir = "auto";
  title.textContent = comic.request.lesson_title;
  const media = document.createElement("ul");
  media.className = "gallery-media";
  media.hidden = true;
  const cardStatus = document.createElement("p");
  cardStatus.className = "gallery-card-status";
  cardStatus.setAttribute("role", "status");
  const card = { id: comic.id, title: title.textContent, media, status: cardStatus, files: new Map() };
  cards.set(comic.id, card);
  for (const file of [...comic.media].reverse()) addMedia(card, file);
  const prepare = button("Prepare movie for Omni", async event => {
    const control = event.currentTarget;
    control.disabled = true;
    cardStatus.textContent = "";
    try {
      const { openOmniEditor } = await import("./omni.js?v=2");
      await openOmniEditor(comic.image, comic.id, comic.lettering);
    } catch {
      cardStatus.textContent = "Couldn’t open the comic artwork. Try again.";
    } finally {
      control.disabled = false;
    }
  });
  const body = document.createElement("div");
  body.className = "gallery-card-body";
  body.append(title, prepare, cardStatus);
  element.append(cover, body);
  const composition = document.createElement("details");
  composition.className = "gallery-composition";
  const summary = document.createElement("summary");
  summary.textContent = "Composition PNG";
  const preview = document.createElement("canvas");
  preview.className = "gallery-preview";
  preview.setAttribute("role", "img");
  preview.setAttribute("aria-label", `Composed comic for ${card.title}`);
  preview.hidden = true;
  const previewStatus = document.createElement("p");
  previewStatus.className = "gallery-card-status";
  previewStatus.setAttribute("role", "status");
  const download = button("Download PNG", async event => {
    const control = event.currentTarget;
    control.disabled = true;
    previewStatus.textContent = "";
    try {
      await downloadComicPng(preview, comic.id);
    } catch {
      previewStatus.textContent = "Couldn’t download the PNG. Try again.";
    } finally {
      control.disabled = false;
    }
  });
  download.hidden = true;
  composition.append(summary, preview, download, previewStatus);
  const text = document.createElement("p");
  text.dir = "auto";
  text.textContent = comic.lettering === "caption" ? "" : comic.request.text ?? "";
  let loading = false;
  composition.addEventListener("toggle", async () => {
    if (!composition.open || !preview.hidden || loading) return;
    loading = true;
    previewStatus.textContent = "Loading composition…";
    try {
      await renderComicPng(preview, comic.image, title, text, comic.request);
      preview.hidden = false;
      download.hidden = false;
      previewStatus.textContent = "";
    } catch {
      previewStatus.textContent = "Couldn’t load the composition. Close and reopen to try again.";
    } finally {
      loading = false;
    }
  });
  element.append(composition);
  if (text.textContent) {
    const caption = document.createElement("div");
    caption.className = "gallery-caption";
    const label = document.createElement("strong");
    label.textContent = contextHeading(comic.request.kind, comic.request.recipient);
    caption.append(label, text);
    element.prepend(caption);
  }
  element.append(media);
  return element;
}

async function loadGallery() {
  if (refresh.disabled) return;
  refresh.disabled = true;
  status.textContent = "Loading rendered comics…";
  try {
    const comics = await mediaRequest("/api/gallery");
    cards.clear();
    grid.replaceChildren(...comics.map(renderCard));
    status.textContent = comics.length ? "" : "Rendered comics will appear here.";
  } catch (error) {
    status.textContent = error.message;
  } finally {
    refresh.disabled = false;
  }
}

toggle.addEventListener("click", () => {
  const showGallery = gallery.hidden;
  gallery.hidden = !showGallery;
  workspace.hidden = showGallery;
  toggle.textContent = showGallery ? "Back to comic" : "Media gallery";
  toggle.setAttribute("aria-expanded", String(showGallery));
  if (showGallery) {
    document.querySelector("#gallery-title").focus();
    loadGallery();
  } else {
    for (const video of grid.querySelectorAll("video")) video.pause();
  }
});
refresh.addEventListener("click", loadGallery);
document.addEventListener("comic-flow:media", event => {
  const { runId, files } = event.detail;
  const card = cards.get(runId);
  if (card) {
    for (const file of files) addMedia(card, file);
  }
});
