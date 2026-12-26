// Apply the saved colours and text size before the page is drawn.
try {
  const saved = JSON.parse(localStorage.getItem("meant") || "{}");
  if (saved.look) document.documentElement.dataset.look = saved.look;
  if (saved.large) document.documentElement.dataset.size = "large";
} catch { /* storage is blocked or empty: keep the default */ }
