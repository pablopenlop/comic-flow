import { requestJson } from "./api.js";

export function publishMedia(runId, files) {
  document.dispatchEvent(new CustomEvent("comic-flow:media", { detail: { runId, files } }));
}

export async function processMovie(runId, movie, enhanceText = false) {
  const { files } = await requestJson(`${movie.url}/process`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ enhance_text: enhanceText }),
  });
  publishMedia(runId, files);
  return files;
}
