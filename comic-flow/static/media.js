export async function mediaRequest(url, options) {
  const response = await fetch(url, options);
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(typeof payload?.detail === "string" ? payload.detail : "Comic Flow could not complete the request.");
  }
  return payload;
}

export function publishMedia(runId, files) {
  document.dispatchEvent(new CustomEvent("comic-flow:media", { detail: { runId, files } }));
}

export async function processMovie(runId, movie) {
  const { files } = await mediaRequest(`${movie.url}/process`, { method: "POST" });
  publishMedia(runId, files);
  return files;
}
