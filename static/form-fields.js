export function updateCharacterCounts(form) {
  for (const field of form.querySelectorAll("input[data-limit], textarea[data-limit]")) {
    const length = Array.from(field.value).length;
    const limit = Number(field.dataset.limit);
    const overLimit = length > limit;
    const count = document.getElementById(`${field.id}-count`);
    field.setCustomValidity(overLimit ? `Enter ${limit} characters or fewer.` : "");
    count.textContent = `${length} / ${limit} characters`;
    count.classList.toggle("over-limit", overLimit);
  }
}
