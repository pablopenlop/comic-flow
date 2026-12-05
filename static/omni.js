import { clearCaptionBoxes, clearSpeechBubbles, flood } from "./speech-bubbles.js?v=2";
import { requestJson } from "./api.js";
import { omniCanvasSize, shouldReplaceText } from "./comic-png.js";
import { processMovie, publishMedia } from "./media.js";

const editor = document.querySelector("#omni-editor");
const art = document.querySelector("#omni-art");
const preview = document.querySelector("#omni-preview");
const instructions = document.querySelector("#omni-instructions");
const undo = document.querySelector("#omni-undo");
const status = document.querySelector("#omni-status");
const download = document.querySelector("#omni-download");
const generate = document.querySelector("#omni-generate");
const process = document.querySelector("#omni-process");
const videoStatus = document.querySelector("#omni-video-status");
const selection = document.querySelector("#omni-selection");
const source = art.getContext("2d", { willReadFrequently: true });
const landscape = preview.getContext("2d", { alpha: false });

let loadedRun;
let quoteMode = false;
let drag;
let opening = false;
const savedVideos = new Map();
const automaticCaptionRegions = [];
const history = [];

function renderPreview() {
  const [width, height] = omniCanvasSize(art.width, art.height);
  if (preview.width !== width || preview.height !== height) {
    preview.width = width;
    preview.height = height;
  }

  landscape.fillStyle = "#fff";
  landscape.fillRect(0, 0, width, height);
  landscape.drawImage(art, Math.floor((width - art.width) / 2), Math.floor((height - art.height) / 2));
}

function clearBubble(point) {
  const { width, height } = art;
  const pixelCount = width * height;
  const original = source.getImageData(0, 0, width, height);
  const { data } = original;
  const start = point.y * width + point.x;
  const [r, g, b] = data.subarray(start * 4, start * 4 + 3);
  const region = new Uint8Array(pixelCount);
  const queue = new Int32Array(pixelCount);
  const count = flood(width, height, start, region, queue, pixel => {
    const i = pixel * 4;
    return Math.max(Math.abs(data[i] - r), Math.abs(data[i + 1] - g), Math.abs(data[i + 2] - b)) <= 48;
  });
  let left = width;
  let right = 0;
  let top = height;
  let bottom = 0;
  for (let index = 0; index < count; index++) {
    const x = queue[index] % width;
    const y = Math.floor(queue[index] / width);
    left = Math.min(left, x);
    right = Math.max(right, x);
    top = Math.min(top, y);
    bottom = Math.max(bottom, y);
  }
  const area = (right - left + 1) * (bottom - top + 1);
  if (count < Math.max(50, pixelCount * 0.001) || count > pixelCount * (quoteMode ? 0.24 : 0.22) ||
      count < area * (quoteMode ? 0.65 : 0.25) ||
      left === 0 || top === 0 || right === width - 1 || bottom === height - 1) {
    const regionName = quoteMode ? "caption box" : "bubble";
    status.textContent = `Couldn’t isolate that ${regionName}. Click a blank area inside it or drag over the lettering.`;
    return;
  }

  if (quoteMode) {
    fillRectangle(left, top, right - left + 1, bottom - top + 1, "#fff");
    return;
  }

  // Flood the exterior in a padded box. The remaining holes contain the lettering.
  const boxWidth = right - left + 3;
  const boxHeight = bottom - top + 3;
  const outside = new Uint8Array(boxWidth * boxHeight);
  flood(boxWidth, boxHeight, 0, outside, queue, pixel => {
    const x = left - 1 + pixel % boxWidth;
    const y = top - 1 + Math.floor(pixel / boxWidth);
    return !region[y * width + x];
  });
  remember(left, top, boxWidth - 2, boxHeight - 2);
  for (let y = 1; y < boxHeight - 1; y++) {
    for (let x = 1; x < boxWidth - 1; x++) {
      if (outside[y * boxWidth + x]) continue;
      const i = ((top + y - 1) * width + left + x - 1) * 4;
      data[i] = r;
      data[i + 1] = g;
      data[i + 2] = b;
    }
  }
  source.putImageData(original, 0, 0, left, top, boxWidth - 2, boxHeight - 2);
  status.textContent = "";
  renderPreview();
}

function remember(x, y, width, height) {
  history.push({ region: { x, y, width, height }, pixels: source.getImageData(x, y, width, height) });
  undo.disabled = false;
}

function fillRectangle(x, y, width, height, color) {
  remember(x, y, width, height);
  source.fillStyle = color;
  source.fillRect(x, y, width, height);
  status.textContent = "";
  renderPreview();
}

function pointAt(event) {
  const bounds = art.getBoundingClientRect();
  return {
    x: Math.max(0, Math.min(art.width - 1, Math.floor((event.clientX - bounds.left) * art.width / bounds.width))),
    y: Math.max(0, Math.min(art.height - 1, Math.floor((event.clientY - bounds.top) * art.height / bounds.height))),
  };
}

function rectangle(start, end) {
  return {
    x: Math.min(start.x, end.x),
    y: Math.min(start.y, end.y),
    width: Math.abs(start.x - end.x) + 1,
    height: Math.abs(start.y - end.y) + 1,
  };
}

function isRectangleDrag(event) {
  return Math.hypot(event.clientX - drag.clientX, event.clientY - drag.clientY) >= 4;
}

export async function openOmniEditor(image, runId, lettering = "speech") {
  if (!image || opening || editor.open) return;
  opening = true;
  try {
    if (loadedRun !== runId) {
      const artwork = new Image();
      artwork.src = image;
      await artwork.decode();
      art.width = artwork.naturalWidth;
      art.height = artwork.naturalHeight;
      source.drawImage(artwork, 0, 0);
      history.length = 0;
      automaticCaptionRegions.length = 0;
      undo.disabled = true;
      videoStatus.textContent = "";
      quoteMode = lettering === "caption";
      const regionName = quoteMode ? "caption box" : "speech bubble";
      instructions.textContent = quoteMode
        ? "Caption boxes are cleared automatically. Click inside a missed box or drag to fill an area white."
        : "Speech bubbles are cleared automatically. Click inside a missed bubble or drag from a clean spot to cover remaining text.";
      const pixels = source.getImageData(0, 0, art.width, art.height);
      const cleared = quoteMode
        ? clearCaptionBoxes(pixels, ({ left, top, width, height }) => {
          automaticCaptionRegions.push({ x: left, y: top, width, height });
        })
        : clearSpeechBubbles(pixels);
      if (cleared) source.putImageData(pixels, 0, 0);
      status.textContent = cleared
        ? `Cleared ${cleared} ${regionName}${cleared === 1 ? "" : quoteMode ? "es" : "s"}. Check the preview for remaining lettering.`
        : `Check the preview and click inside any ${regionName} that still has lettering.`;
      loadedRun = runId;
    }
    process.hidden = !savedVideos.has(runId);
    renderPreview();
    editor.showModal();
  } finally {
    opening = false;
  }
}

document.querySelector("#close-omni").addEventListener("click", () => editor.close());

art.addEventListener("pointerdown", event => {
  if (event.button !== 0 || !event.isPrimary) return;
  art.setPointerCapture(event.pointerId);
  drag = { start: pointAt(event), pointer: event.pointerId, clientX: event.clientX, clientY: event.clientY };
});

art.addEventListener("pointermove", event => {
  if (drag?.pointer !== event.pointerId) return;
  selection.hidden = !isRectangleDrag(event);
  if (selection.hidden) return;
  const { x, y, width, height } = rectangle(drag.start, pointAt(event));
  selection.style.left = `${100 * x / art.width}%`;
  selection.style.top = `${100 * y / art.height}%`;
  selection.style.width = `${100 * width / art.width}%`;
  selection.style.height = `${100 * height / art.height}%`;
});

art.addEventListener("pointerup", event => {
  if (drag?.pointer !== event.pointerId) return;
  const { start } = drag;
  if (!isRectangleDrag(event)) {
    clearBubble(start);
    return;
  }
  const { x, y, width, height } = rectangle(start, pointAt(event));
  if (width === 1 && height === 1) return;
  if (quoteMode) {
    fillRectangle(x, y, width, height, "#fff");
    return;
  }
  const [r, g, b] = source.getImageData(start.x, start.y, 1, 1).data;
  fillRectangle(x, y, width, height, `rgb(${r}, ${g}, ${b})`);
});

art.addEventListener("lostpointercapture", () => {
  drag = undefined;
  selection.hidden = true;
});

undo.addEventListener("click", () => {
  const edit = history.pop();
  if (!edit) return;
  source.putImageData(edit.pixels, edit.region.x, edit.region.y);
  undo.disabled = history.length === 0;
  status.textContent = "";
  renderPreview();
});

function saveFile(blob, name) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

download.addEventListener("click", () => {
  const name = `comic-${loadedRun.slice(0, 8)}-omni.png`;
  preview.toBlob(blob => {
    if (blob) {
      saveFile(blob, name);
    } else {
      videoStatus.textContent = "Couldn’t export the preview. Try again.";
    }
  }, "image/png");
});

generate.addEventListener("click", async () => {
  const runId = loadedRun;
  generate.disabled = true;
  videoStatus.textContent = "Omni is generating your video…";
  try {
    const image = preview.toDataURL("image/png").split(",", 2)[1];
    const caption_regions = quoteMode ? [...automaticCaptionRegions, ...history.map(edit => edit.region)] : [];
    const { path, video } = await requestJson(`/api/runs/${runId}/omni`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ image, caption_regions }),
    });
    savedVideos.set(runId, video);
    publishMedia(runId, [video]);
    if (loadedRun === runId) {
      videoStatus.textContent = `Video saved to ${path}`;
      process.hidden = false;
    }
  } catch (error) {
    if (loadedRun === runId) videoStatus.textContent = error.message;
  } finally {
    generate.disabled = false;
  }
});

process.addEventListener("click", async () => {
  const runId = loadedRun;
  const movie = savedVideos.get(runId);
  if (!movie) return;
  process.disabled = true;
  videoStatus.textContent = "Processing MOV and GIF…";
  try {
    await processMovie(runId, movie, quoteMode && shouldReplaceText(runId));
    if (loadedRun === runId) videoStatus.textContent = "MOV and GIF saved. Find them in the gallery.";
  } catch (error) {
    if (loadedRun === runId) videoStatus.textContent = error.message;
  } finally {
    process.disabled = false;
  }
});
