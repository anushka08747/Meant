// Apply the saved colours and text size before the page is drawn.
document.documentElement.dataset.look = "daylight";
try {
  const saved = JSON.parse(localStorage.getItem("meant") || "{}");
  if (saved.colours) document.documentElement.dataset.look = saved.colours;
  if (saved.large) document.documentElement.dataset.size = "large";
} catch { /* storage is blocked or empty: keep the light colours */ }
