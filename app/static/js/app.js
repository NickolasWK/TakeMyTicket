document.addEventListener("DOMContentLoaded", () => {
  // Cover image preview on organizer event form
  const coverInput = document.querySelector('input[type="file"][name="cover"]');
  if (coverInput) {
    coverInput.addEventListener("change", (event) => {
      const file = event.target.files && event.target.files[0];
      if (!file) return;
      let preview = document.getElementById("cover-live-preview");
      if (!preview) {
        preview = document.createElement("img");
        preview.id = "cover-live-preview";
        preview.className = "cover-preview";
        preview.alt = "Предпросмотр обложки";
        coverInput.parentElement.appendChild(preview);
      }
      preview.src = URL.createObjectURL(file);
    });
  }

  // Copy to clipboard buttons
  document.querySelectorAll("[data-copy-text]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const value = btn.getAttribute("data-copy-text");
      if (!value) return;
      try {
        await navigator.clipboard.writeText(value);
        const orig = btn.textContent;
        btn.textContent = "Скопировано";
        setTimeout(() => {
          btn.textContent = orig;
        }, 1600);
      } catch (_err) {
        window.prompt("Скопируйте значение:", value);
      }
    });
  });

  // Delete / cancel confirmation
  document.querySelectorAll("[data-confirm]").forEach((el) => {
    el.addEventListener("click", (e) => {
      const msg = el.getAttribute("data-confirm");
      if (msg && !window.confirm(msg)) {
        e.preventDefault();
      }
    });
  });
});
