import { requestJson } from "./api.js";
import { processMovie } from "./media.js";
import {
  canEnhanceText, contextHeading, encodeComicPng, renderComicPng, setTextReplacement, shouldReplaceText,
} from "./comic-png.js";
import { updateCharacterCounts } from "./form-fields.js";

const gallery = document.querySelector("#gallery");
const workspace = document.querySelector(".workspace");
const toggle = document.querySelector("#toggle-gallery");
const refresh = document.querySelector("#refresh-gallery");
const grid = document.querySelector("#gallery-grid");
const status = document.querySelector("#gallery-status");
const mediaPresentation = document.querySelector("#media-presentation");
const mediaPresentationFrame = document.querySelector("#media-presentation-frame");
const fullScreenMedia = document.querySelector("#full-screen-media");
let mediaWasFullscreen = false;
const renameDialog = document.querySelector("#rename-comic");
const renameForm = document.querySelector("#rename-form");
const renameTitle = renameForm.elements.lesson_title;
const renameStatus = document.querySelector("#rename-status");
const cancelRename = document.querySelector("#cancel-rename");
const saveTitle = renameForm.querySelector("button[type=submit]");
const cards = new Map();
const deletedComics = new Set();
const date = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const compositionLoads = new WeakMap();
const compositionObserver = new IntersectionObserver(entries => {
  for (const { target, isIntersecting } of entries) {
    if (!isIntersecting) continue;
    compositionObserver.unobserve(target);
    void compositionLoads.get(target)?.();
  }
});

function button(text, onClick) {
  const control = document.createElement("button");
  control.type = "button";
  control.className = "secondary";
  control.textContent = text;
  control.addEventListener("click", onClick);
  return control;
}

function iconButton(label, path, onClick) {
  const control = button(label, onClick);
  control.classList.add("gallery-icon");
  control.setAttribute("aria-label", label);
  control.title = label;
  control.innerHTML = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${path}"/></svg>`;
  return control;
}

async function showFullScreen(url, description) {
  fullScreenMedia.alt = description;
  fullScreenMedia.src = url;
  mediaPresentation.showModal();
  if (mediaPresentationFrame.requestFullscreen) {
    await mediaPresentationFrame.requestFullscreen().catch(() => {});
  }
}

document.querySelector("#close-media-presentation").addEventListener("click", async () => {
  if (document.fullscreenElement === mediaPresentationFrame) {
    await document.exitFullscreen().catch(() => mediaPresentation.close());
  } else {
    mediaPresentation.close();
  }
});
document.addEventListener("fullscreenchange", () => {
  if (document.fullscreenElement === mediaPresentationFrame) {
    mediaWasFullscreen = true;
  } else if (mediaWasFullscreen) {
    mediaWasFullscreen = false;
    mediaPresentation.close();
  }
});
mediaPresentation.addEventListener("close", () => {
  if (mediaPresentation.open) return;
  if (document.fullscreenElement === mediaPresentationFrame) void document.exitFullscreen().catch(() => {});
  fullScreenMedia.removeAttribute("src");
});

function addMedia(card, file) {
  const previous = card.files.get(file.name);
  if (previous?.modified === file.modified) return;
  card.media.hidden = false;
  const row = document.createElement("li");
  const details = document.createElement("details");
  const summary = document.createElement("summary");
  const format = { mp4: "Omni MP4", mov: "MOV", gif: "GIF" }[file.type];
  const label = /-enhanced-crossfade\.(gif|mov)$/u.test(file.name) ? `Enhanced ${format}` : format;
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
        await processMovie(card.id, file, card.lettering === "caption" && shouldReplaceText(card.id));
        card.status.textContent = "MOV and GIF saved.";
      } catch (error) {
        card.status.textContent = error.message;
      } finally {
        control.disabled = false;
      }
    }));
  }
  if (file.type === "gif") {
    const fullScreen = button("See full screen", () => showFullScreen(versionedUrl, `Animated ${card.title} comic`));
    fullScreen.setAttribute("aria-label", `See ${label} full screen`);
    row.append(fullScreen);
  }
  const remove = button("Delete", async () => {
    if (!window.confirm(`Permanently delete ${file.name}?`)) return;
    const hadFocus = document.activeElement === remove;
    remove.disabled = true;
    card.status.textContent = "Deleting file…";
    try {
      await requestJson(file.url, { method: "DELETE" });
      const current = cards.get(card.id);
      const deleted = current?.files.get(file.name);
      if (deleted) {
        const nextControl = deleted.row.nextElementSibling?.querySelector("summary")
          ?? deleted.row.previousElementSibling?.querySelector("summary") ?? current.renameButton;
        if (deleted.row.contains(document.activeElement) || (hadFocus && document.activeElement === document.body)) {
          nextControl.focus();
        }
        deleted.row.remove();
        current.files.delete(file.name);
        current.media.hidden = !current.files.size;
        current.status.textContent = `${label} deleted.`;
      }
    } catch (error) {
      card.status.textContent = error.message;
    } finally {
      remove.disabled = false;
    }
  });
  remove.classList.add("delete-media");
  remove.setAttribute("aria-label", `Delete ${file.name}`);
  row.append(remove);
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
  const raw = document.createElement("details");
  raw.className = "gallery-raw";
  const rawSummary = document.createElement("summary");
  rawSummary.textContent = "Raw PNG";
  const cover = document.createElement("a");
  cover.className = "gallery-cover";
  cover.href = comic.image;
  cover.target = "_blank";
  cover.rel = "noopener";
  const image = document.createElement("img");
  image.src = comic.image;
  image.alt = comic.alt;
  image.loading = "lazy";
  cover.append(image);
  raw.append(rawSummary, cover);
  const title = document.createElement("h3");
  title.dir = "auto";
  title.textContent = comic.request.lesson_title;
  const heading = document.createElement("div");
  heading.className = "gallery-card-heading";
  const headingText = document.createElement("div");
  headingText.append(title);
  if (comic.created_at) {
    const created = document.createElement("p");
    created.className = "gallery-created";
    const time = document.createElement("time");
    time.dateTime = comic.created_at;
    time.textContent = date.format(new Date(comic.created_at));
    created.append("Created on ", time);
    headingText.append(created);
  }
  element.append(heading);
  const media = document.createElement("ul");
  media.className = "gallery-media";
  media.hidden = true;
  const cardStatus = document.createElement("p");
  cardStatus.className = "gallery-card-status";
  cardStatus.setAttribute("role", "status");
  const card = { id: comic.id, lettering: comic.lettering, title: title.textContent, element, media, status: cardStatus, files: new Map() };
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
  card.renameButton = iconButton("Edit comic title", "M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z", () => {
    renameForm.dataset.runId = card.id;
    renameTitle.value = card.title;
    updateCharacterCounts(renameForm);
    renameStatus.textContent = "";
    renameDialog.showModal();
    renameTitle.select();
  });
  const removeComic = iconButton("Delete comic", "M3 6h18M8 6V3h8v3m3 0-1 14H6L5 6m5 4v6m4-6v6", async () => {
    if (!window.confirm(`Permanently delete “${card.title}” and all its saved files?`)) return;
    const hadFocus = document.activeElement === removeComic;
    removeComic.disabled = true;
    cardStatus.textContent = "Deleting comic…";
    try {
      await requestJson(`/api/runs/${card.id}`, { method: "DELETE" });
      const current = cards.get(card.id);
      deletedComics.add(card.id);
      cards.delete(card.id);
      const next = current?.element.nextElementSibling ?? current?.element.previousElementSibling;
      const restoreFocus = current?.element.contains(document.activeElement) || (hadFocus && document.activeElement === document.body);
      current?.disposeComposition();
      current?.element.remove();
      if (restoreFocus && !gallery.hidden) {
        (next?.querySelector(".gallery-icon") ?? refresh).focus();
      }
      status.textContent = cards.size ? "Comic deleted." : "Comic deleted. No rendered comics remain.";
      document.dispatchEvent(new CustomEvent("comic-flow:deleted", { detail: { runId: card.id } }));
    } catch (error) {
      const current = cards.get(card.id);
      if (current) current.status.textContent = error.message;
    } finally {
      removeComic.disabled = false;
    }
  });
  removeComic.classList.add("delete-comic");
  const actions = document.createElement("div");
  actions.className = "gallery-card-actions";
  actions.append(card.renameButton, removeComic);
  heading.append(headingText, actions);
  body.append(prepare, cardStatus);
  const composition = document.createElement("div");
  composition.className = "gallery-composition";
  const open = document.createElement("a");
  open.className = "gallery-composition-open";
  open.target = "_blank";
  open.rel = "noopener";
  open.setAttribute("aria-label", `Open Composition PNG for ${card.title} in a new tab`);
  open.hidden = true;
  const replaceOption = document.createElement("label");
  replaceOption.className = "composition-option";
  replaceOption.hidden = !canEnhanceText(comic);
  const replaceText = document.createElement("input");
  replaceText.type = "checkbox";
  replaceText.checked = !replaceOption.hidden && shouldReplaceText(comic.id);
  replaceOption.append(replaceText, "Enhance text");
  const preview = document.createElement("img");
  preview.className = "gallery-preview";
  preview.alt = "";
  preview.hidden = true;
  open.append(preview);
  const previewStatus = document.createElement("p");
  previewStatus.className = "gallery-card-status";
  previewStatus.setAttribute("role", "status");
  const download = document.createElement("a");
  download.className = "secondary composition-download";
  download.textContent = "Download PNG";
  download.download = `comic-${comic.id.slice(0, 8)}.png`;
  const fullScreen = button("See full screen", () => showFullScreen(previewUrl, `Composition PNG for ${card.title}`));
  fullScreen.setAttribute("aria-label", "See composition full screen");
  const compositionActions = document.createElement("div");
  compositionActions.className = "gallery-composition-actions";
  compositionActions.hidden = true;
  compositionActions.append(download, fullScreen);
  composition.append(open, replaceOption, compositionActions, previewStatus);
  const isQuote = comic.lettering === "caption";
  const text = document.createElement("p");
  text.dir = "auto";
  text.textContent = comic.request.text ?? "";
  let loading = false;
  let revision = 0;
  let previewUrl = "";
  let disposed = false;
  async function loadComposition() {
    if (disposed || previewUrl || loading) return;
    const requestedRevision = revision;
    const reletterRunId = replaceText.checked ? comic.id : undefined;
    loading = true;
    previewStatus.textContent = reletterRunId ? "Replacing lettering…" : "Loading composition…";
    try {
      const canvas = document.createElement("canvas");
      const caption = isQuote ? null : text;
      let notice = "";
      try {
        await renderComicPng(canvas, comic.image, caption, comic.request, { reletterRunId });
      } catch (error) {
        if (!reletterRunId) throw error;
        if (disposed || revision !== requestedRevision) return;
        notice = error.message;
        await renderComicPng(canvas, comic.image, caption, comic.request);
      }
      const png = await encodeComicPng(canvas);
      if (!disposed && revision === requestedRevision) {
        previewUrl = URL.createObjectURL(png);
        preview.src = previewUrl;
        open.href = previewUrl;
        download.href = previewUrl;
        preview.hidden = false;
        open.hidden = false;
        compositionActions.hidden = false;
        previewStatus.textContent = notice;
      }
    } catch (error) {
      if (!disposed && revision === requestedRevision) {
        previewStatus.textContent = reletterRunId ? error.message : "Couldn’t load the composition. Refresh the gallery to try again.";
      }
    } finally {
      loading = false;
      if (revision !== requestedRevision) void loadComposition();
    }
  }
  function clearPreview() {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = "";
    preview.removeAttribute("src");
    open.removeAttribute("href");
    download.removeAttribute("href");
    preview.hidden = true;
    open.hidden = true;
    compositionActions.hidden = true;
  }
  function refreshComposition() {
    revision++;
    clearPreview();
    void loadComposition();
  }
  replaceText.addEventListener("change", () => {
    setTextReplacement(comic.id, replaceText.checked);
    refreshComposition();
  });
  card.setReplacement = enabled => {
    if (replaceOption.hidden || replaceText.checked === enabled) return;
    replaceText.checked = enabled;
    refreshComposition();
  };
  compositionLoads.set(composition, loadComposition);
  compositionObserver.observe(composition);
  card.disposeComposition = () => {
    disposed = true;
    compositionObserver.unobserve(composition);
    compositionLoads.delete(composition);
    clearPreview();
  };
  card.setTitle = lessonTitle => {
    card.title = lessonTitle;
    title.textContent = lessonTitle;
    open.setAttribute("aria-label", `Open Composition PNG for ${lessonTitle} in a new tab`);
  };
  if (text.textContent) {
    const caption = document.createElement("div");
    caption.className = "gallery-caption";
    const label = document.createElement("strong");
    label.textContent = isQuote ? "Quote" : contextHeading(comic.request);
    caption.append(label, text);
    if (isQuote && comic.request.author?.trim()) {
      const author = document.createElement("p");
      author.className = "gallery-quote-author";
      author.dir = "auto";
      author.textContent = `— ${comic.request.author}`;
      caption.append(author);
    }
    element.append(caption);
  }
  element.append(composition, body, raw, media);
  return element;
}

async function loadGallery() {
  if (refresh.disabled) return;
  refresh.disabled = true;
  status.textContent = "Loading rendered comics…";
  try {
    const comics = (await requestJson("/api/gallery")).filter(comic => !deletedComics.has(comic.id));
    for (const card of cards.values()) card.disposeComposition();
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
cancelRename.addEventListener("click", () => renameDialog.close());
renameForm.addEventListener("input", () => updateCharacterCounts(renameForm));
renameDialog.addEventListener("cancel", event => {
  if (saveTitle.disabled) event.preventDefault();
});
renameForm.addEventListener("submit", async event => {
  event.preventDefault();
  if (saveTitle.disabled) return;
  const { runId } = renameForm.dataset;
  const lessonTitle = renameTitle.value;
  for (const control of renameForm.elements) control.disabled = true;
  renameStatus.textContent = "Saving title…";
  try {
    const { request } = await requestJson(`/api/runs/${runId}/title`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lesson_title: lessonTitle }),
    });
    cards.get(runId)?.setTitle(request.lesson_title);
    document.dispatchEvent(new CustomEvent("comic-flow:title", {
      detail: { runId, lessonTitle: request.lesson_title },
    }));
    renameDialog.close();
  } catch (error) {
    renameStatus.textContent = error.message;
  } finally {
    for (const control of renameForm.elements) control.disabled = false;
  }
});
document.addEventListener("comic-flow:media", event => {
  const { runId, files } = event.detail;
  const card = cards.get(runId);
  if (card) {
    for (const file of files) addMedia(card, file);
  }
});
document.addEventListener("comic-flow:replacement", event => {
  const { runId, enabled } = event.detail;
  cards.get(runId)?.setReplacement(enabled);
});
