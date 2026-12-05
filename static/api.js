function errorMessage(detail) {
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail)) {
    const issue = detail.find(item => typeof item?.msg === "string" && item.msg);
    if (issue) return issue.msg.replace(/^Value error, /u, "");
  }
  return "Comic Flow could not complete the request.";
}

export async function requestJson(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new Error(errorMessage(payload?.detail));
  }
  if (response.status === 204 || response.status === 205) return null;
  return response.json();
}
