// Apply the saved colours before the page is drawn.
try {
  const saved = JSON.parse(localStorage.getItem("meant") || "{}");
  if (saved.look) document.documentElement.dataset.look = saved.look;
} catch { /* storage is blocked or empty: keep the default */ }
