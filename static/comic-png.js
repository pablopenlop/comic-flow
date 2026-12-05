export function omniCanvasSize(width, height) {
  const targetWidth = Math.round(height * 16 / 9);
  if (width <= targetWidth) return [targetWidth, height];
  return [width, Math.round(width * 9 / 16)];
}

export function contextHeading({ kind, recipient, goal_label: goalLabel, greeting_heading: greetingHeading }) {
  if (kind === "Goal" && goalLabel) return goalLabel;
  if (kind === "Greeting") return greetingHeading || (recipient ? `Dear ${recipient}` : "Greeting");
  const name = { objectives: "Lesson objective", definitions: "Key term definition" }[kind];
  return (name ?? kind ?? "Lesson objective").replace(/\b[a-z]/gu, letter => letter.toUpperCase());
}

export function canEnhanceText(comic) {
  if (comic.panels.length !== 3) return false;
  if (comic.lettering === "caption") return comic.panels.some(panel => panel.dialogue.trim());
  return comic.lettering === "speech" && comic.panels.every(panel => panel.dialogue.trim());
}

const replacementChoices = new Map();

export function shouldReplaceText(runId) {
  return replacementChoices.get(runId) ?? true;
}

export function setTextReplacement(runId, enabled) {
  replacementChoices.set(runId, enabled);
  document.dispatchEvent(new CustomEvent("comic-flow:replacement", { detail: { runId, enabled } }));
}

export function reletteredPngUrl(runId) {
  return `/api/runs/${runId}/relettered.png`;
}

async function loadArtwork(image, reletterRunId) {
  if (reletterRunId) {
    const response = await fetch(reletteredPngUrl(reletterRunId));
    if (!response.ok) {
      const { detail } = await response.json().catch(() => ({}));
      throw new Error(detail || "Couldn’t replace the lettering.");
    }
    return createImageBitmap(await response.blob());
  }
  const artwork = new Image();
  artwork.src = image;
  await artwork.decode();
  return artwork;
}

function captionLines(context, value, maxWidth) {
  const graphemes = new Intl.Segmenter();
  const lines = [];
  for (const paragraph of value.split(/\r\n|\r|\n/u)) {
    let line = "";
    for (const part of paragraph.match(/\S+|[^\S\n]+/gu) ?? []) {
      if (line && context.measureText(line + part).width > maxWidth) {
        lines.push(line);
        line = "";
      }
      if (context.measureText(line + part).width <= maxWidth) {
        line += part;
        continue;
      }
      for (const { segment } of graphemes.segment(part)) {
        if (line && context.measureText(line + segment).width > maxWidth) {
          lines.push(line);
          line = "";
        }
        line += segment;
      }
    }
    lines.push(line);
  }
  return lines;
}

export async function renderComicPng(canvas, image, captionText, request, { reletterRunId } = {}) {
  const value = captionText?.textContent ?? "";
  const direction = captionText ? getComputedStyle(captionText).direction : "ltr";
  const style = getComputedStyle(document.querySelector("#caption"));
  const headingStyle = getComputedStyle(document.querySelector("#caption-heading"));
  const captionTextStyle = getComputedStyle(document.querySelector("#caption-text"));
  const heading = contextHeading(request);
  const artwork = await loadArtwork(image, reletterRunId);
  const width = artwork.naturalWidth ?? artwork.width;
  const height = artwork.naturalHeight ?? artwork.height;
  const margin = Math.max(12, Math.round(width * 0.035));
  canvas.width = width + margin * 2;
  const context = canvas.getContext("2d");
  const padding = Math.round(width * 0.045);
  const border = Math.max(2, Math.round(width * 0.006));
  const inset = padding + border;
  const gap = Math.round(width * 0.02);
  const fontSize = Math.round(width * 0.038);
  const lineHeight = fontSize * 1.35;
  const font = `${style.fontStyle} ${style.fontWeight} ${fontSize}px ${style.fontFamily}`;
  const headingSize = Math.round(width * 0.027);
  const headingFont = `${headingStyle.fontWeight} ${headingSize}px ${headingStyle.fontFamily}`;
  const headingHeight = Math.round(headingSize * 1.75);
  const headingPadding = Math.round(headingSize * 0.65);
  context.font = font;
  const lines = captionLines(context, value, width - inset * 2);
  const topInset = Math.max(inset, Math.ceil(headingHeight / 2) + gap);
  const frameHeight = Math.ceil(lines.length * lineHeight + topInset + inset);
  const frameTop = Math.ceil(margin + headingHeight / 2);
  const artworkTop = value ? frameTop + frameHeight + gap : margin;
  canvas.height = artworkTop + height + margin;
  context.fillStyle = "#fffcf4";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(artwork, margin, artworkTop);
  artwork.close?.();
  if (!value) return;
  context.fillStyle = style.borderTopColor;
  context.fillRect(margin, frameTop, width, frameHeight);
  context.fillStyle = style.backgroundColor;
  context.fillRect(margin + border, frameTop + border, width - border * 2, frameHeight - border * 2);
  context.font = headingFont;
  context.direction = "ltr";
  context.textAlign = "left";
  context.textBaseline = "middle";
  context.fillStyle = headingStyle.backgroundColor;
  const headingLeft = margin + inset;
  const headingWidth = Math.min(width - inset * 2, Math.ceil(context.measureText(heading).width) + headingPadding * 2);
  context.fillRect(headingLeft, frameTop - headingHeight / 2, headingWidth, headingHeight);
  context.fillStyle = headingStyle.color;
  context.fillText(heading, headingLeft + headingPadding, frameTop, headingWidth - headingPadding * 2);
  context.font = font;
  context.fillStyle = captionTextStyle.color;
  context.direction = direction;
  context.textAlign = "start";
  context.textBaseline = "middle";
  const textStart = margin + (direction === "rtl" ? width - inset : inset);
  for (const [index, line] of lines.entries()) {
    context.fillText(line, textStart, frameTop + topInset + (index + 0.5) * lineHeight);
  }
}

export async function encodeComicPng(canvas) {
  const blob = await new Promise(resolve => canvas.toBlob(resolve, "image/png"));
  if (!blob) throw new Error("PNG export failed.");
  return blob;
}

export async function downloadComicPng(canvas, id) {
  const url = URL.createObjectURL(await encodeComicPng(canvas));
  const link = document.createElement("a");
  link.href = url;
  link.download = `comic-${id.slice(0, 8)}.png`;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
