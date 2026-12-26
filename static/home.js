// The small example on the homepage. It uses no microphone and no server.
{
  const gap = document.getElementById("demo-gap");
  const note = document.getElementById("demo-note");
  const picks = document.querySelectorAll("#demo .btn");
  for (const button of picks) {
    button.addEventListener("click", () => {
      for (const other of picks) other.setAttribute("aria-pressed", String(other === button));
      gap.textContent = button.textContent;
      note.textContent = "That's it. In the app, you would now tap Speak.";
    });
  }
}
