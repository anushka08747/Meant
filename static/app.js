"use strict";
// One state object, one render(). Every piece of text goes in through
// textContent, because transcripts, phrases and suggestions are not trusted markup.
{
  const MAX_SECONDS = 29; // the server accepts slightly more
  const PLACES = ["Family", "Home", "Doctor", "Shop"];
  const LOOKS = [
    ["daylight", "Daylight", "Light and warm", ["#fffdfb", "#96402d", "#211b18", "#5d534c"]],
    ["dusk", "Dusk", "Warm and dark, with low glare", ["#111", "#dd937f", "#efe9e4", "#b0a8a2"]],
    ["contrast", "High contrast", "The easiest to read", ["#000", "#ffb59f", "#fff", "#fff"]],
  ];
  const $ = (id) => document.getElementById(id);
  const stage = $("stage");
  const plain = (t) => t.toLowerCase().replace(/[^\p{L}\p{N}' ]/gu, "").replace(/\s+/g, " ").trim();

  // ---- Saved data, kept in this browser only ----
  const defaults = () => ({ colours: "daylight", large: false, voice: "", onlineVoices: false, context: "", book: [], learned: [], setupDone: false });
  function load() {
    try {
      const data = { ...defaults(), ...JSON.parse(localStorage.getItem("meant") || "{}") };
      if (!LOOKS.some(([id]) => id === data.colours)) data.colours = "daylight";
      data.book = Array.isArray(data.book) ? data.book.filter((b) => typeof b?.text === "string") : [];
      data.learned = Array.isArray(data.learned) ? data.learned.filter((c) => typeof c?.heard === "string" && typeof c?.meant === "string") : [];
      return data;
    } catch { return defaults(); }
  }
  let saved = load();
  function applyLook() {
    document.documentElement.dataset.look = saved.colours;
    document.documentElement.dataset.size = saved.large ? "large" : "";
  }
  function save(changes) {
    Object.assign(saved, changes);
    applyLook();
    try { localStorage.setItem("meant", JSON.stringify(saved)); } catch { /* storage is blocked */ }
  }
  function addToBook(kind, texts) {
    const known = new Set(saved.book.map((b) => plain(b.text)));
    const extra = [];
    for (const raw of texts) {
      const text = raw.trim().slice(0, 100);
      if (!plain(text) || known.has(plain(text))) continue;
      known.add(plain(text));
      extra.push({ kind, text });
    }
    save({ book: [...saved.book, ...extra].slice(-50) });
    return extra.length;
  }

  // ---- State ----
  // A turn is one recording and what became of it. Clips have one turn each.
  const newTurn = () => ({
    status: "none",   // none, working, choose, check, repeat or error
    parts: [],        // {type:"word", text} or {type:"gap", options, shown, choice}
    asking: -1,       // the gap being asked about
    more: false,      // "Something else" is open
    changing: false,  // the words can be tapped
    editing: -1,      // the word being edited
    hypotheses: [],
    others: null,     // null, "loading", "none" or a list of sentences
    seconds: 0,
    reason: "",
    message: "",
    clip: null,       // set for a TORGO clip
  });
  const state = {
    screen: location.hash === "#clips" ? "clips" : "welcome",
    step: 0, turn: newTurn(), gemini: "", asrReady: true, clips: null, noted: "", playing: -1, learnedNow: false,
  };
  let drawn = "";
  let recorder = null;
  let request = null;
  let player = null;

  function go(screen, changes = {}) { Object.assign(state, changes, { screen }); render(); }
  function set(turn, changes) { Object.assign(turn, changes); render(); }
  function home() {
    request?.abort();
    window.speechSynthesis?.cancel();
    stopClip();
    go("idle", { turn: newTurn() });
  }

  // ---- Small DOM helpers ----
  function h(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(props)) {
      if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else if (key === "class") node.className = value;
      else if (key === "style") for (const [k, v] of Object.entries(value)) node.style.setProperty(k, v);
      else if (typeof value === "boolean") node.toggleAttribute(key, value);
      else node.setAttribute(key, value);
    }
    node.append(...children.flat(3).filter((c) => c !== null && c !== undefined && c !== false && c !== ""));
    return node;
  }
  const ICONS = {
    mic: "M9 6a3 3 0 0 1 6 0v5a3 3 0 0 1-6 0zM5 11a7 7 0 0 0 14 0M12 18v3",
    speak: "M4 9v6h4l5 4V5L8 9zM17 9a4 4 0 0 1 0 6",
    play: "M8 5.5v13l10.5-6.5z",
    stop: "M7 7h10v10H7z",
    check: "M5 12.5l4.5 4.5L19 7.5",
  };
  function icon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS(svg.namespaceURI, "path");
    path.setAttribute("d", ICONS[name]);
    if (name === "mic") path.setAttribute("fill", "none");
    svg.append(path);
    return svg;
  }
  const btn = (label, onclick, kind = "", props = {}) => h("button", { type: "button", class: `btn ${kind}`, onclick, ...props }, label);
  const title = (text, accent = "", props = {}) => h("h1", { tabindex: "-1", ...props }, text, accent && [" ", h("em", {}, accent)]);
  const bars = (heights, extra = {}) => h("span", { class: "bars", "aria-hidden": "true", ...extra }, heights.map((v, n) => h("i", { style: { "--h": v, "--n": n } })));

  // ---- The sentence ----
  const partText = (p) => (p.type === "gap" ? p.choice : p.text);
  const sentence = (t) => t.parts.map(partText).filter(Boolean).join(" ");
  const open = (p) => p.type === "gap" && p.choice === null;
  const wordsOf = (text) => text.split(/\s+/).filter(Boolean).map((word) => ({ type: "word", text: word }));
  function settle(t) { // after any change to the words
    const next = t.parts.findIndex(open);
    set(t, { status: next < 0 ? "check" : "choose", asking: next, more: false, editing: -1, others: null });
  }
  function choose(t, text) { t.parts[t.asking].choice = text; settle(t); }
  function useSentence(t, text) { set(t, { status: "check", parts: wordsOf(text), asking: -1, others: null, changing: false, editing: -1 }); }

  // ---- Recording ----
  async function startRecording() {
    if (["recording", "starting"].includes(state.screen)) return;
    home();
    go("starting");
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      return fail("This browser can't record here. Open Meant on localhost or over HTTPS, or use an audio file.");
    }
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (error) {
      return fail(error.name === "NotFoundError"
        ? "No microphone was found. You can use an audio file instead."
        : "Meant can't use the microphone. Allow it in your browser, or use an audio file.");
    }
    if (state.screen !== "starting") { // the person left while the browser was asking
      stream.getTracks().forEach((track) => track.stop());
      return;
    }
    const chunks = [];
    const media = new MediaRecorder(stream);
    const audio = new AudioContext();
    const meter = audio.createAnalyser();
    audio.createMediaStreamSource(stream).connect(meter);
    const samples = new Float32Array(meter.fftSize);
    const began = performance.now();
    let keep = false;
    const timer = setInterval(() => {
      const seconds = (performance.now() - began) / 1000;
      meter.getFloatTimeDomainData(samples);
      const level = Math.min(1, Math.sqrt(samples.reduce((s, x) => s + x * x, 0) / samples.length) * 6);
      stage.querySelectorAll(".ring .bars i").forEach((bar, n) => bar.style.setProperty("--h", 14 + 86 * level * (1 - Math.abs(n - 4) / 6)));
      if ($("clock")) $("clock").textContent = `Listening · ${Math.floor(seconds)}s`;
      if (seconds >= MAX_SECONDS) recorder?.finish(true);
    }, 100);
    media.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    media.onstop = () => {
      clearInterval(timer);
      stream.getTracks().forEach((track) => track.stop());
      audio.close();
      recorder = null;
      if (!keep) return;
      const type = media.mimeType || "audio/webm";
      sendFile(new Blob(chunks, { type }), type.includes("mp4") ? "recording.mp4" : "recording.webm");
    };
    recorder = { finish(use) { keep = use; if (media.state !== "inactive") media.stop(); } };
    media.start();
    go("recording");
  }

  // ---- Server ----
  const fail = (message) => go("turn", { turn: { ...newTurn(), status: "error", message } });
  async function call(path, options) {
    const response = await fetch(path, options);
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.error || "Something went wrong. Please try again.");
    return body;
  }
  const post = (path, data, signal) => call(path, { method: "POST", signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
  const personal = () => ({ phrasebook: saved.book.map((b) => b.text), context: saved.context, corrections: saved.learned });

  function sendFile(file, name) {
    home();
    const turn = newTurn();
    go("turn", { turn });
    interpret(turn, file, name);
  }
  async function interpret(turn, file, name) {
    request?.abort();
    const mine = (request = new AbortController());
    set(turn, { status: "working" });
    const form = new FormData();
    form.append("audio", file, name);
    // A clip is someone else speaking, so the person's own data would not fit.
    for (const [key, value] of Object.entries(turn.clip === null ? personal() : {})) {
      form.append(key, typeof value === "string" ? value : JSON.stringify(value));
    }
    const began = performance.now();
    try {
      const body = await call("api/interpret", { method: "POST", body: form, signal: mine.signal });
      Object.assign(turn, { hypotheses: body.hypotheses, seconds: (performance.now() - began) / 1000 });
      if (body.status === "repeat") return set(turn, { status: "repeat", reason: body.reason });
      turn.parts = body.segments.flatMap((s) =>
        s.type === "locked" ? s.words.map((text) => ({ type: "word", text })) : [{ type: "gap", options: s.options, shown: s.shown, choice: null }]);
      settle(turn);
    } catch (error) {
      if (error.name === "AbortError") return set(turn, { status: "none" });
      set(turn, { status: "error", message: error instanceof TypeError ? "Meant can't reach its server. Check that it is running." : error.message });
    }
  }
  async function findOthers(t) {
    set(t, { others: "loading" });
    let found = [];
    try {
      const mine = t.clip === null ? personal() : {};
      found = (await post("api/sentences", { sentence: t.status === "check" ? sentence(t) : "", hypotheses: t.hypotheses, ...mine })).sentences;
    } catch { /* shown as "none" */ }
    if (t.others === "loading") set(t, { others: found.length ? found : "none" });
  }

  // ---- Speech. Voices that run on this device are used unless the person opts in. ----
  const voices = () => (window.speechSynthesis?.getVoices() || []).filter((v) => v.lang.startsWith("en") && (v.localService || saved.onlineVoices));
  const pickVoice = () => voices().find((v) => v.voiceURI === saved.voice) || voices().find((v) => v.default) || voices()[0];
  function say(text, done = () => {}) {
    const voice = pickVoice();
    if (!voice || !text) return false;
    stopClip();
    speechSynthesis.cancel();
    const speech = new SpeechSynthesisUtterance(text);
    speech.voice = voice;
    speech.lang = voice.lang;
    speech.rate = 0.95;
    speech.onend = speech.onerror = done;
    speechSynthesis.speak(speech);
    return true;
  }
  function speak(t) { // only ever called when the person taps the finished sentence
    const text = sentence(t);
    if (t.status !== "check" || t.parts.some(open)) return;
    if (!say(text, () => state.screen === "speaking" && go("spoken"))) return;
    const heard = t.hypotheses[0] || "";
    const corrected = t.clip === null && heard && plain(heard) !== plain(text);
    if (corrected) {
      const rest = saved.learned.filter((c) => plain(c.heard) !== plain(heard));
      save({ learned: [...rest, { heard: heard.slice(0, 100), meant: text.slice(0, 100) }].slice(-20) });
    }
    go("speaking", { turn: t, learnedNow: corrected });
  }

  // ---- TORGO clips ----
  function stopClip() { player?.pause(); player = null; state.playing = -1; }
  function playClip(clip) {
    if (state.playing === clip.id) { stopClip(); return render(); }
    stopClip();
    window.speechSynthesis?.cancel();
    player = new Audio(`api/samples/${clip.id}/audio`);
    player.onended = () => { stopClip(); render(); };
    player.play().catch(() => { stopClip(); render(); });
    state.playing = clip.id;
    render();
  }
  async function runClip(clip) {
    stopClip();
    clip.turn = { ...newTurn(), clip: clip.id, status: "working" };
    render();
    try {
      const response = await fetch(`api/samples/${clip.id}/audio`);
      if (!response.ok) throw new Error("This clip is not available.");
      await interpret(clip.turn, await response.blob(), "clip.wav");
    } catch (error) { set(clip.turn, { status: "error", message: error.message }); }
  }
  async function openClips() {
    home();
    go("clips");
    await loadClips();
  }
  async function loadClips() {
    if (state.clips) return;
    try { state.clips = (await call("api/samples")).map((c) => ({ ...c, turn: newTurn() })); } catch { state.clips = []; }
    render();
  }

  // ---- Results, shared by a recording and by the clips ----
  const nothingSpoken = () => h("p", { class: "note" }, "Nothing is spoken until you tap a sentence.");
  function sentenceWords(t) {
    return t.parts.flatMap((p) => [open(p) ? h("span", { class: "gap" }, h("span", { class: "away" }, "unclear word"), h("span", { "aria-hidden": "true" }, "?")) : partText(p), " "]);
  }
  function textForm(id, label, value, action, onsave, extra) {
    const input = h("input", { type: "text", id, autocomplete: "off", maxlength: "200" });
    input.value = value;
    return h("form", { onsubmit: (e) => { e.preventDefault(); if (input.value.trim()) onsave(input.value.trim()); } },
      h("label", { for: id }, label), h("div", { class: "field" }, input, h("button", { type: "submit", class: "btn tint" }, action), extra));
  }
  function pickCard(t, o, n) {
    const about = o.source === "suggested" ? "suggested" : `heard ${o.votes} of ${t.hypotheses.length} times`;
    return h("button", { type: "button", class: "card tap pick", "data-n": n + 1, onclick: () => choose(t, o.text) },
      h("span", { class: "big" }, o.text || "No word here"), h("span", { class: "tag" }, about));
  }
  function questionView(t, id) {
    const gap = t.parts[t.asking];
    const gaps = t.parts.filter((p) => p.type === "gap");
    const first = gap.options.slice(0, gap.shown);
    const rest = gap.options.slice(gap.shown);
    return [
      title(first.length > 1 ? "Which word" : "Is this the word", first.length > 1 ? "did you say?" : "you said?", { id: "question" }),
      h("p", { class: "card" }, h("span", { class: "big" }, sentenceWords(t)),
        gaps.length > 1 && h("span", { class: "tag" }, `Question ${gaps.indexOf(gap) + 1} of ${gaps.length}`)),
      h("div", { class: "pair" }, first.map((o, n) => pickCard(t, o, n))),
      t.more
        ? h("div", { class: "stack" }, rest.length > 0 && h("div", { class: "pair" }, rest.map((o, n) => pickCard(t, o, first.length + n))),
            textForm(`other${id}`, "Or type it", "", "Use this", (text) => choose(t, text)))
        : btn("Something else", () => { set(t, { more: true }); if (!rest.length) $(`other${id}`)?.focus(); }),
    ];
  }
  function changeView(t, id) {
    const part = t.parts[t.editing];
    const put = (...words) => { t.parts.splice(t.editing, 1, ...words); settle(t); };
    return [
      title("Tap the word", "to change.", { id: "question" }),
      h("div", { class: "words" }, t.parts.map((p, i) => partText(p) &&
        h("button", { type: "button", "aria-pressed": String(i === t.editing), onclick: () => set(t, { editing: i }) }, partText(p)))),
      part && textForm(`edit${id}`, `Change "${partText(part)}" to`, partText(part), "Save", put && ((text) => put(...wordsOf(text))), [
        btn("Remove word", () => put()),
        part.type === "gap" && btn("Show the choices", () => { part.choice = null; set(t, { changing: false }); settle(t); }),
      ]),
      btn("Done", () => set(t, { changing: false, editing: -1 }), "main"),
    ];
  }
  function othersView(t, heading) {
    if (t.others === null) return null;
    if (t.others === "loading") return h("p", { class: "note" }, "Looking for other sentences...");
    if (t.others === "none") return h("p", { class: "note" }, "No other sentences were found.");
    return h("div", { class: "stack" }, h("h2", { tabindex: "-1", id: "others" }, heading),
      t.others.map((o, n) => h("button", { type: "button", class: "card tap", "data-n": n + 1, onclick: () => useSentence(t, o.text) },
        h("span", { class: "big" }, o.text), h("span", { class: "tag" }, "suggested, tap to use"),
        o.changes_critical && t.status === "check" && h("span", { class: "tag careful" }, 'Careful: a "not" or a number is different here'))));
  }
  const canSuggest = (t) => state.gemini && t.hypotheses.some(Boolean) && t.others === null;
  function checkView(t) {
    const text = sentence(t);
    const picked = t.parts.some((p) => p.type === "gap");
    const about = !t.hypotheses.length ? "from your book" : picked ? "with the word you picked" : "please check every word";
    return [
      title("Tap it to", "speak it.", { id: "question" }),
      !pickVoice() && h("p", { class: "amber" }, "No English voice was found on this device. You can allow online voices under Aa."),
      text
        ? h("button", { type: "button", class: "card tap hot", id: t.clip === null ? "say" : `say${t.clip}`, disabled: !pickVoice(), "aria-label": `Speak: ${text}`, onclick: () => speak(t) },
            h("span", { class: "big" }, text), h("span", { class: "tag" }, icon("speak"), about))
        : h("p", { class: "amber" }, "There are no words left."),
      othersView(t, "Did you mean one of these?"),
      h("div", { class: "pair" },
        text && btn("Change a word", () => set(t, { changing: true, others: null })),
        text && canSuggest(t) && btn("Show other sentences", () => findOthers(t))),
    ];
  }
  function repeatView(t) {
    const silent = t.reason === "no_speech";
    return [
      title(silent ? "I didn't hear" : "I didn't catch", silent ? "any words." : "enough of that.", { id: "question" }),
      h("p", { class: "amber" }, silent ? "Could you say it once more?" : t.clip !== null
        ? "Too many words were unclear, so Meant won't guess. In the app, it would ask the person to say it once more."
        : "Too many words were unclear, so I won't guess. Could you say it once more? Nothing has been spoken."),
      othersView(t, "These are only guesses."),
      !silent && canSuggest(t) && btn("Show guesses anyway", () => findOthers(t)),
    ];
  }
  function resultView(t, id = "") {
    const again = t.clip === null;
    const body = t.status === "choose" ? questionView(t, id) : t.status === "repeat" ? repeatView(t) : t.changing ? changeView(t, id) : checkView(t);
    return [
      t.hypotheses[0] && again && h("div", { class: "heard" }, h("p", {}, `heard: “${t.hypotheses[0]}”`), h("span", { class: "pill time" }, `${t.seconds.toFixed(1)}s`)),
      ...body,
      again && !t.changing && btn(t.status === "repeat" ? "Try again" : "None of these, try again", startRecording, t.status === "repeat" ? "main" : "", { id: "again" }),
      again && !t.changing && btn("Start over", home, "bare"),
      !t.changing && nothingSpoken(),
      t.hypotheses.length > 0 && !t.changing && h("details", {}, h("summary", {}, again ? "How it heard you" : "All five transcriptions"), h("ol", {}, t.hypotheses.map((x) => h("li", {}, x || "(nothing)")))),
    ];
  }

  // ---- Screens ----
  const waiting = (text) => h("div", { class: "centre" }, title(text, "", { class: "tagline" }), h("span", { class: "wait" }, h("i")),
    !state.asrReady && h("p", { class: "note" }, "Speech recognition is still starting. The first time can take a while."));
  function filePicker() {
    const input = h("input", { type: "file", id: "file", accept: "audio/*,video/webm", hidden: true, onchange: () => input.files[0] && sendFile(input.files[0], input.files[0].name) });
    return [input, btn("Use an audio file", () => input.click(), "bare")];
  }
  const lookRows = () => h("div", { class: "stack" }, LOOKS.map(([id, name, about, [ground, ...colours]]) =>
    h("button", { type: "button", class: "card tap choice", "aria-pressed": String(saved.colours === id), onclick: () => { save({ colours: id }); render(); } },
      h("span", { class: "swatch", style: { background: ground } }, colours.map((c, n) => h("i", { style: { background: c, height: `${[2, 1.35, 0.6][n]}rem` } }))),
      h("span", {}, h("strong", {}, name), h("span", { class: "soft" }, about)),
      saved.colours === id && h("span", { class: "check" }, icon("check")))));
  const regions = new Intl.DisplayNames(["en"], { type: "region" });
  const region = (v) => v.lang.split(/[-_]/)[1]?.toUpperCase() || "";
  const country = (v) => { try { return regions.of(region(v)); } catch { return ""; } };
  function voiceGroup(list, where, key) {
    const current = pickVoice();
    // The person's own country first, then the US and UK, then the rest.
    const order = [navigator.language.split("-")[1]?.toUpperCase(), "US", "GB"];
    const rank = (v) => (order.includes(region(v)) ? order.indexOf(region(v)) : order.length);
    const sorted = [...list].sort((a, b) => rank(a) - rank(b));
    const shown = sorted.filter((v, n) => state[key] || n < 5 || v === current);
    return [
      shown.map((v) => h("button", { type: "button", class: "card tap choice", "aria-pressed": String(v === current),
        onclick: () => { save({ voice: v.voiceURI }); say("Hello. This is how I sound."); render(); } },
        h("span", { class: "play" }, icon("play")),
        h("span", {}, h("strong", {}, v.name.replace(/^(Microsoft|Google) | Online \(Natural\)| - English.*$/g, "")), h("span", { class: "soft" }, [where, country(v)].filter(Boolean).join(", "))),
        v === current && h("span", { class: "check" }, icon("check")))),
      shown.length < list.length && btn(`Show all ${list.length} ${where.toLowerCase()} voices`, () => { state[key] = true; render(); }),
    ];
  }
  function voiceRows() {
    const local = voices().filter((v) => v.localService);
    const online = voices().filter((v) => !v.localService);
    return h("div", { class: "stack" },
      !local.length && h("p", {}, "No English voice was found on this device."),
      voiceGroup(local, "On this device", "allLocal"),
      btn(saved.onlineVoices ? "Online voices: on" : "Online voices: off", () => { save({ onlineVoices: !saved.onlineVoices }); render(); }, "", { "aria-pressed": String(saved.onlineVoices) }),
      h("p", { class: "soft" }, "Online voices send your sentence to the company that provides the voice."),
      saved.onlineVoices && !online.length && h("p", { class: "amber" }, "This browser has no online voices. Chrome and Edge usually do."),
      voiceGroup(online, "Online", "allOnline"));
  }
  async function readNote() {
    const text = $("note").value.trim();
    if (!text) return $("note").focus();
    state.noted = "Reading your note...";
    render();
    try {
      const found = await post("api/book", { text });
      const count = addToBook("people", found.people) + addToBook("places", found.places) + addToBook("phrases", found.phrases);
      state.noted = count ? `Added ${count} to your book.` : "Nothing new was found.";
      $("note").value = "";
    } catch (error) { state.noted = error.message; }
    render();
  }
  function bookView(inSetup) {
    const note = h("textarea", { id: "note", maxlength: "2000", placeholder: "I see Dr. Shah on Tuesdays. I love gardening with my sister Anna." });
    note.value = $("note")?.value || "";
    const kinds = [["people", "People"], ["places", "Places"], ["phrases", "Frequent phrases"]];
    return [
      h("div", {}, h("label", { for: "note" }, "A note, a list or a few lines about you"), note),
      state.noted && h("p", { class: "soft", role: "status" }, state.noted),
      btn("Read my note", readNote, "tint"),
      kinds.map(([kind, name]) => {
        const items = saved.book.filter((b) => b.kind === kind);
        return items.length > 0 && h("section", { class: "stack" }, h("h2", { class: "over" }, name), h("ul", { class: "chips" }, items.map((b) => h("li", {},
          h("button", { type: "button", disabled: inSetup, "aria-label": inSetup ? b.text : `Use ${b.text}`, onclick: () => { const turn = newTurn(); go("turn", { turn }); useSentence(turn, b.text); } }, b.text),
          h("button", { type: "button", "aria-label": `Remove ${b.text}`, onclick: () => { save({ book: saved.book.filter((x) => x !== b) }); render(); } }, "×")))));
      }),
      textForm("phrase", "Add a phrase or a name", "", "Add", (text) => { addToBook("phrases", [text]); render(); $("phrase").value = ""; $("phrase").focus(); }),
    ];
  }
  function clearData(event) {
    if (!event.currentTarget.dataset.sure) {
      event.currentTarget.dataset.sure = "yes";
      event.currentTarget.textContent = "Tap again to clear everything";
      return;
    }
    try { localStorage.removeItem("meant"); } catch { /* storage is blocked */ }
    saved = defaults();
    applyLook();
    go("welcome", { turn: newTurn() });
  }

  const screens = {
    welcome: () => [
      h("header", { class: "top" }, h("a", { class: "logo", href: "index.html" }, "Meant")),
      h("div", { class: "centre" },
        h("span", { class: "badge" }, bars([40, 75, 100, 75, 40])),
        title("Let's get you ready", "to speak."),
        h("p", { class: "soft" }, "Three quick steps. You can change everything later."),
        h("ol", { class: "steps" }, [["Colours", "Pick what is easy on your eyes"], ["Voice", "Choose who speaks for you"], ["Phrasebook", "Add names and phrases you use"]]
          .map(([name, about], n) => h("li", { class: "card" }, h("b", { "aria-hidden": "true" }, n + 1), h("span", {}, h("strong", {}, name), h("span", { class: "soft" }, about)))))),
      h("div", { class: "stack last" }, btn("Get started", () => go("setup", { step: 0, noted: "" }), "main"),
        saved.setupDone && btn("Skip, I've done this before", home, "bare")),
    ],
    setup() {
      const last = state.step === 2;
      const finish = () => { save({ setupDone: true }); home(); };
      const steps = [
        () => [title("Colours that are", "easy on you."), h("p", { class: "soft" }, "Tap one to see it straight away. You can change it at any time."), lookRows()],
        () => [title("Pick a voice", "to speak for you."), h("p", { class: "soft" }, "Tap one to hear it."), voiceRows()],
        () => [title("Tell it about you,", "in your own words."), h("p", { class: "soft" },
          "Names, places and phrases help Meant suggest the right word.", state.gemini ? " Your note is sent to Google Gemini as text to sort it." : ""), bookView(true)],
      ];
      return [
        h("div", { class: "top" }, h("span", { class: "pips", role: "img", "aria-label": `Step ${state.step + 1} of 3` }, [0, 1, 2].map((i) => h("i", { class: i === state.step ? "on" : "" }))),
          h("span", { class: "soft", "aria-hidden": "true" }, `${state.step + 1} of 3`)),
        steps[state.step](),
        h("div", { class: "stack last" },
          btn(["Next: your voice", "Next: your phrasebook", "Start speaking"][state.step], () => (last ? finish() : go("setup", { step: state.step + 1 })), "main"),
          btn("Back", () => (state.step ? go("setup", { step: state.step - 1 }) : go("welcome")), "bare")),
      ];
    },
    idle: () => [
      h("header", { class: "top" }, h("a", { class: "logo", href: "index.html" }, "Meant"),
        h("button", { type: "button", class: `pill${saved.context ? " on" : ""}`, "aria-label": `Place: ${saved.context || "not set"}`, onclick: () => go("place") }, saved.context && h("span", { class: "dot" }), (saved.context || "Place").slice(0, 16)),
        h("button", { type: "button", class: "pill", "aria-label": "Colours, text size and voice", onclick: () => go("look") }, "Aa"),
        h("button", { type: "button", class: "pill", onclick: () => go("book", { noted: "" }) }, saved.book.length ? `Book · ${saved.book.length}` : "Book")),
      h("div", { class: "centre" },
        h("h1", { class: "tagline", tabindex: "-1" }, "Take your time.", h("br"), "We'll ask if we're not sure."),
        h("p", { class: "soft" }, "Tap the circle and speak."),
        h("button", { type: "button", class: "circle", id: "record", "aria-label": "Start recording", onclick: startRecording }, icon("mic")),
        h("div", { class: "pair" }, btn("Hear real clips", openClips, "bare"), filePicker())),
      h("p", { class: "note" }, "Your recording is turned into text by this Meant server and is not saved.", state.gemini ? " Only text is sent to Google Gemini." : ""),
    ],
    starting: () => [h("div", { class: "centre" }, title("Please allow the microphone.", "", { class: "tagline" }), btn("Cancel", home, "bare"))],
    recording: () => [
      h("div", { class: "centre" },
        h("h1", { class: "listening", tabindex: "-1" }, h("span", { class: "dot" }), h("span", { id: "clock" }, "Listening · 0s")),
        h("div", { class: "ring" }, bars([14, 14, 14, 14, 14, 14, 14, 14, 14]))),
      h("p", { class: "note" }, `Speak at your own pace. It stops by itself after ${MAX_SECONDS} seconds.`),
      btn("Done speaking", () => recorder?.finish(true), "main", { id: "done" }),
      btn("Cancel", () => { recorder?.finish(false); home(); }, "bare"),
    ],
    turn() {
      const t = state.turn;
      if (t.status === "working" || t.status === "none") return [waiting("Working out what you said..."), btn("Cancel", home, "bare")];
      if (t.status === "error") {
        return [h("div", { class: "centre" }, title("That didn't", "work."), h("p", { class: "amber" }, t.message)),
          btn("Try again", startRecording, "main"), filePicker(), btn("Start over", home, "bare")];
      }
      return resultView(t);
    },
    speaking: () => [h("div", { class: "centre" }, h("p", { class: "over" }, "Speaking"), title(sentence(state.turn)),
      bars([40, 75, 100, 75, 40], { class: "bars move" })), btn("Stop", () => { speechSynthesis.cancel(); go("spoken"); })],
    spoken() {
      const text = sentence(state.turn);
      const kept = saved.book.some((b) => plain(b.text) === plain(text));
      const fromClip = state.turn.clip !== null;
      return [h("div", { class: "centre" }, title(text), bars([40, 75, 100, 75, 40]),
          h("p", { class: "good" }, state.learnedNow ? "✓ Spoken · correction kept in this browser" : "✓ Spoken")),
        btn(fromClip ? "Back to the clips" : "Say something new", fromClip ? () => go("clips") : home, "main"),
        h("div", { class: "pair" }, btn("Speak again", () => speak(state.turn), "", { id: "again" }),
          !fromClip && btn(kept ? "In your book" : "Save to my book", () => { addToBook("phrases", [text]); render(); }, "", { disabled: kept }))];
    },
    place: () => [title("Where are you", "right now?"), h("p", { class: "soft" }, "This helps Meant suggest words that fit."),
      h("div", { class: "pair" }, PLACES.map((p) => btn(p, () => { save({ context: saved.context === p ? "" : p }); render(); }, "", { "aria-pressed": String(saved.context === p) }))
        .map((b) => { if (b.getAttribute("aria-pressed") === "true") b.classList.add("tint"); return b; })),
      textForm("place", "Or describe it", PLACES.includes(saved.context) ? "" : saved.context, "Save", (text) => { save({ context: text }); home(); }),
      saved.context && btn("Clear", () => { save({ context: "" }); render(); }, "bare"),
      btn("Done", home, "main last")],
    look: () => [title("Make it", "easier to use."), lookRows(),
      btn(saved.large ? "Larger text: on" : "Larger text: off", () => { save({ large: !saved.large }); render(); }, "", { "aria-pressed": String(saved.large) }),
      h("h2", {}, "Voice"), voiceRows(), btn("Done", home, "main last")],
    book: () => [title("Your", "book."), h("p", { class: "soft" }, "Tap a phrase to use it. You still check it before it is spoken.", state.gemini ? " Notes and phrases are sent to Google Gemini as text." : ""),
      bookView(false),
      h("section", { class: "card stack" }, h("h2", { class: "over" }, `Private learning · ${saved.learned.length}`),
        h("p", {}, "When you correct a sentence, Meant keeps that example in this browser and uses it for similar speech.", state.gemini ? " It is sent to Google Gemini as text along with your next sentence." : ""),
        saved.learned.length > 0 && h("ul", { class: "stack" }, saved.learned.slice(-3).reverse().map((c) => h("li", { class: "quote" }, `“${c.heard}” meant “${c.meant}”`))),
        saved.learned.length > 0 && btn("Clear learned corrections", () => { save({ learned: [] }); render(); })),
      btn("Clear saved data", clearData, "bare"),
      btn("Done", home, "main last")],
    clips: () => [
      h("header", { class: "top" }, h("a", { class: "logo", href: "index.html" }, "Meant"), btn("Use my own voice", () => (saved.setupDone ? home() : go("welcome")), "tint")),
      title("Hear it work", "on real speech."),
      h("p", { class: "soft" }, "Real speakers with dysarthria, from the TORGO dataset. Listen first, then run Meant to see what it hears. Every result is live, including the ones it gets wrong."),
      state.clips === null && h("p", { class: "note" }, "Loading the clips..."),
      state.clips?.length === 0 && h("p", { class: "amber" }, "The TORGO clips are not on this computer. They can't be shared with this project. The README explains how to get them."),
      (state.clips || []).map((clip) => {
        const t = clip.turn;
        const working = t.status === "working";
        return h("section", { class: "card clip", "aria-label": `Clip from speaker ${clip.speaker}` },
          h("button", { type: "button", class: "play", "aria-label": `${state.playing === clip.id ? "Stop" : "Play"} the clip: ${clip.text}`, onclick: () => playClip(clip) }, icon(state.playing === clip.id ? "stop" : "play")),
          h("div", {}, h("p", { class: "over" }, `${clip.speaker} · what they read`), h("p", { class: "line" }, `“${clip.text}”`)),
          btn(working ? "Listening..." : t.status === "none" ? "Run Meant" : "Run again", () => runClip(clip), "tint", { disabled: state.clips.some((c) => c.turn.status === "working") }),
          !["none", "working"].includes(t.status) && h("div", { class: "out" }, t.status === "error" ? h("p", { class: "amber" }, t.message) : [
            h("p", { class: "over" }, "What speech recognition heard first"),
            h("p", { class: "quote" }, `“${t.hypotheses[0] || "(nothing)"}”`),
            resultView(t, `-${clip.id}`),
            h("p", { class: "note" }, `${t.seconds.toFixed(1)}s from speech to result`)]));
      }),
      h("p", { class: "note" }, "TORGO database: Rudzicz, Namasivayam and Wolff (2012), Language Resources and Evaluation 46(4). Used here for academic purposes."),
    ],
  };

  // ---- Drawing ----
  function render() {
    const turns = state.screen === "clips" ? (state.clips || []).map((c) => c.turn) : [state.turn];
    const view = JSON.stringify([state.screen, state.step, turns.map((t) => [t.status, t.asking, t.changing, t.editing, Array.isArray(t.others)])]);
    const moved = view !== drawn;
    const newScreen = !drawn || JSON.parse(drawn)[0] !== state.screen;
    const changed = moved && !newScreen && state.screen === "clips" ? turns.findIndex((t, i) => JSON.stringify(JSON.parse(view)[2][i]) !== JSON.stringify(JSON.parse(drawn)[2][i])) : -1;
    drawn = view;

    const opened = [...stage.querySelectorAll("details")].map((d) => d.open);
    const controls = () => [...stage.querySelectorAll("button, input, textarea, summary")];
    const at = controls().indexOf(document.activeElement);
    document.body.className = ["speaking", "spoken"].includes(state.screen) ? "speaking" : state.screen === "clips" ? "wide-page" : "";
    stage.className = state.screen === "clips" ? "wide" : "";
    stage.replaceChildren(...screens[state.screen]().flat(3).filter(Boolean));
    stage.querySelectorAll(".card.clip h1").forEach((node) => { // one h1 per page
      const h2 = h("h2", { tabindex: "-1", class: "ask" }, [...node.childNodes]);
      node.replaceWith(h2);
    });
    if (!newScreen) stage.querySelectorAll("details").forEach((d, i) => { d.open = Boolean(opened[i]); });

    // Move focus only when the view changes, so the keyboard and screen reader follow.
    if (moved) {
      const area = changed >= 0 ? stage.querySelectorAll(".clip")[changed] : stage;
      const editing = turns.some((t) => t.editing >= 0) && area.querySelector("[id^=edit]");
      const target = editing || area.querySelector("#others") || area.querySelector(changed >= 0 ? ".ask" : "h1");
      target?.focus({ preventScroll: newScreen });
      const t = changed >= 0 ? turns[changed] : state.turn;
      const heading = target && target.tagName !== "INPUT" ? target.textContent : "";
      $("live").textContent = t.status === "check" && ["turn", "clips"].includes(state.screen) ? `${heading} ${sentence(t)}` : heading;
      if (newScreen) window.scrollTo(0, 0);
    } else if (at >= 0) controls()[at]?.focus();
  }

  document.addEventListener("keydown", (event) => {
    if (event.repeat || event.ctrlKey || event.metaKey || event.altKey) return;
    const active = document.activeElement;
    if (["INPUT", "TEXTAREA"].includes(active?.tagName)) return;
    if (/^[1-9]$/.test(event.key) && state.screen === "turn") return void stage.querySelector(`[data-n="${event.key}"]`)?.click();
    if (event.key === " " && !active?.closest("button, a, summary")) {
      event.preventDefault();
      if (state.screen === "recording") recorder?.finish(true);
      else if (state.screen === "idle" || (state.screen === "turn" && ["repeat", "error"].includes(state.turn.status))) startRecording();
    }
  });
  window.speechSynthesis?.addEventListener?.("voiceschanged", () => ["setup", "look", "turn", "clips"].includes(state.screen) && render());
  function checkHealth() {
    call("api/health").then((body) => {
      const name = body.gemini_model.split("-").map((w) => w[0].toUpperCase() + w.slice(1)).join(" ");
      $("live-pill").textContent = `LIVE | ${body.gemini_configured ? name : "Whisper only"}`;
      $("live-pill").hidden = false;
      const changed = state.asrReady !== body.asr_ready || state.gemini !== (body.gemini_configured ? name : "");
      state.asrReady = body.asr_ready;
      state.gemini = body.gemini_configured ? name : "";
      if (changed) render();
      if (!body.asr_ready) setTimeout(checkHealth, 2000);
    }).catch(() => {});
  }
  applyLook();
  render();
  checkHealth();
  if (state.screen === "clips") loadClips();
}
