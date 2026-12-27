// Keep the group in step with the visibility, unless it was given a custom name.
const group = document.getElementById("group");
for (const radio of document.querySelectorAll('input[name="visibility"]')) {
  radio.addEventListener("change", () => {
    if (["", "public", "private"].includes(group.value))
      group.value = radio.value;
  });
}
