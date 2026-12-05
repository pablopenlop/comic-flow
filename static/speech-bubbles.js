// Visit a four-connected region. The caller owns the mask and queue.
export function flood(width, height, start, mask, queue, accepts, mark = 1) {
  let count = 0;
  function add(x, y) {
    if (x < 0 || x >= width || y < 0 || y >= height) return;
    const pixel = y * width + x;
    if (mask[pixel] || !accepts(pixel)) return;
    mask[pixel] = mark;
    queue[count++] = pixel;
  }
  add(start % width, Math.floor(start / width));
  for (let index = 0; index < count; index++) {
    const pixel = queue[index];
    const x = pixel % width;
    const y = Math.floor(pixel / width);
    add(x - 1, y);
    add(x + 1, y);
    add(x, y - 1);
    add(x, y + 1);
  }
  return count;
}

function bounds(queue, count, stride, width, height) {
  let left = width;
  let right = 0;
  let top = height;
  let bottom = 0;
  for (let index = 0; index < count; index++) {
    const x = queue[index] % stride;
    const y = Math.floor(queue[index] / stride);
    left = Math.min(left, x);
    right = Math.max(right, x);
    top = Math.min(top, y);
    bottom = Math.max(bottom, y);
  }
  return { left, right, top, bottom, width: right - left + 1, height: bottom - top + 1 };
}

function clearInterior(data, stride, regions, mark, box, fillColor, caption) {
  const width = box.width + 2;
  const height = box.height + 2;
  const holes = new Uint32Array(width * height);
  const queue = new Int32Array(holes.length);
  const imagePixel = pixel =>
    (box.top - 1 + Math.floor(pixel / width)) * stride + box.left - 1 + (pixel % width);
  const outsideBubble = pixel => regions[imagePixel(pixel)] !== mark;
  // Exclude the outside and outline. Only enclosed holes can contain lettering.
  flood(width, height, 0, holes, queue, outsideBubble);
  const marks = [];
  for (let pixel = width + 1; pixel < holes.length - width; pixel++) {
    if (holes[pixel] || !outsideBubble(pixel)) continue;
    const id = marks.length + 2;
    const count = flood(width, height, pixel, holes, queue, outsideBubble, id);
    marks.push({ id, count, ...bounds(queue, count, width, width, height) });
  }
  const glyphs = marks.filter(mark =>
    mark.count >= 4 && mark.width <= box.width * 0.42 &&
    mark.height >= Math.max(3, box.height * 0.055) && mark.height <= box.height * (caption ? 0.7 : 0.48));
  // Require several letter-sized holes on a line to distinguish speech from light artwork.
  const letters = glyphs.filter(glyph => {
    const center = (glyph.top + glyph.bottom) / 2;
    const aligned = glyphs.filter(other =>
      Math.abs((other.top + other.bottom) / 2 - center) <= glyph.height * 0.45 &&
      other.height >= glyph.height * 0.45 && other.height <= glyph.height * 2.2);
    return aligned.length >= 3;
  });
  if (letters.length < (caption ? 3 : 5)) return false;
  if (caption) {
    for (let y = box.top; y <= box.bottom; y++) {
      const start = y * stride + box.left;
      const end = start + box.width;
      data.fill(255, start * 4, end * 4);
      regions.fill(mark, start, end);
    }
    return true;
  }

  const ink = new Set(letters.map(letter => letter.id));
  for (const mark of marks) {
    // Include nearby dots, accents, and punctuation.
    if (letters.some(letter =>
      mark.height <= letter.height * 1.6 && mark.width <= letter.height * 3 &&
      mark.top <= letter.bottom + letter.height * 0.7 &&
      mark.bottom >= letter.top - letter.height * 0.7 &&
      mark.left <= letter.right + letter.height &&
      mark.right >= letter.left - letter.height)) ink.add(mark.id);
  }
  for (let pixel = 0; pixel < holes.length; pixel++) {
    if (!ink.has(holes[pixel])) continue;
    const position = imagePixel(pixel);
    data.set(fillColor, position * 4);
    regions[position] = mark;
  }
  const lettering = marks.filter(mark => ink.has(mark.id));
  return {
    left: box.left - 1 + Math.min(...lettering.map(mark => mark.left)),
    top: box.top - 1 + Math.min(...lettering.map(mark => mark.top)),
    right: box.left - 1 + Math.max(...lettering.map(mark => mark.right)),
    bottom: box.top - 1 + Math.max(...lettering.map(mark => mark.bottom)),
  };
}

function bubbleCenter(regions, stride, mark, box) {
  const rows = new Uint32Array(box.height);
  const columns = new Uint32Array(box.width);
  for (let y = 0; y < box.height; y++) {
    const start = (box.top + y) * stride + box.left;
    for (let x = 0; x < box.width; x++) {
      if (regions[start + x] === mark) {
        rows[y]++;
        columns[x]++;
      }
    }
  }

  // Use the broad part of the bubble on each axis so a narrow tail doesn't shift the center.
  function centerOfBody(spans) {
    const minimum = spans.reduce((peak, span) => Math.max(peak, span), 0) / 2;
    const inBody = span => span >= minimum;
    return (spans.findIndex(inBody) + spans.findLastIndex(inBody)) / 2;
  }
  return { x: box.left + centerOfBody(columns), y: box.top + centerOfBody(rows) };
}

function clearLettering({ data, width, height }, onBox, caption) {
  const size = width * height;
  const minBubbleWidth = Math.max(18, Math.min(width, height) * 0.1);
  const regions = new Int32Array(size);
  const queue = new Int32Array(size);
  const nearWhite = pixel => {
    const i = pixel * 4;
    const low = Math.min(data[i], data[i + 1], data[i + 2]);
    return data[i + 3] >= 240 && low >= 220 &&
      Math.max(data[i], data[i + 1], data[i + 2]) - low <= 25;
  };
  let cleared = 0;
  let mark = 0;
  for (let start = 0; start < size; start++) {
    if (regions[start] || !nearWhite(start)) continue;
    const count = flood(width, height, start, regions, queue, nearWhite, ++mark);
    if (count < size * 0.001 || count > size * (caption ? 0.24 : 0.14)) continue;
    const box = bounds(queue, count, width, width, height);
    const density = count / (box.width * box.height);
    if (box.left === 0 || box.top === 0 || box.right === width - 1 || box.bottom === height - 1 ||
        box.width < (caption ? minBubbleWidth * 0.6 : minBubbleWidth) || box.height < 14 ||
        box.height > height * 0.25 || box.width < box.height * 0.6 ||
        box.width > box.height * (caption ? 16 : 5) ||
        density < (caption ? 0.65 : 0.53) || density > (caption ? 0.995 : 0.9)) continue;

    // Rounded bubbles leave most corners outside the white region. A speech tail can touch one.
    let occupiedCorners = 0;
    for (const x of [box.left, box.right]) {
      for (const y of [box.top, box.bottom]) {
        const innerX = x === box.left ? x + Math.floor(box.width * 0.05) : x - Math.floor(box.width * 0.05);
        const innerY = y === box.top ? y + Math.floor(box.height * 0.05) : y - Math.floor(box.height * 0.05);
        if (regions[innerY * width + innerX] === mark) occupiedCorners++;
      }
    }
    if (caption ? occupiedCorners < 3 : occupiedCorners > 2) continue;

    const totals = [0, 0, 0];
    for (let i = 0; i < count; i++) {
      const offset = queue[i] * 4;
      totals[0] += data[offset];
      totals[1] += data[offset + 1];
      totals[2] += data[offset + 2];
    }
    const color = totals.map(total => Math.round(total / count));
    const lettering = clearInterior(data, width, regions, mark, box, color, caption);
    if (lettering) {
      cleared++;
      onBox(caption ? box : { ...box, lettering, color, center: bubbleCenter(regions, width, mark, box) });
    }
  }
  return cleared;
}

export function clearSpeechBubbles(image, onBubble = () => {}) {
  return clearLettering(image, onBubble, false);
}

export function clearCaptionBoxes(image, onBox = () => {}) {
  return clearLettering(image, onBox, true);
}
