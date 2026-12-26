"use strict";
// One state object, one render(). Every piece of text goes in through
// textContent, because transcripts and phrases are not trusted markup.
{
  const MAX_SECONDS = 29; // the server accepts slightly more
  const PLACES = ["At home", "With family", "At the doctor", "At a shop"];
  const LOOKS = [
    ["day", "Day", "Soft and light"],
    ["night", "Night", "Dark, with less glare"],
    ["contrast", "High contrast", "Black, white and yellow"],
  ];
  const $ = (id) => document.getElementById(id);

  // ---- Saved data, kept in this browser only ----
  const defaults = () => ({ look: "day", voice: "", onlineVoices: false, context: "", phrases: [], setupDone: false });
  function load() {
    try {
      const data = { ...defaults(), ...JSON.parse(localStorage.getItem("meant") || "{}") };
      if (!Array.isArray(data.phrases)) data.phrases = [];
      data.phrases = data.phrases.filter((p) => typeof p === "string");
      return data;
    } catch { return defaults(); }
  }
  let saved = load();
  function save(changes) {
    Object.assign(saved, changes);
    document.documentElement.dataset.look = saved.look;
    try { localStorage.setItem("meant", JSON.stringify(saved)); } catch { /* storage is blocked */ }
  }

  // ---- State ----
  const fresh = () => ({
    parts: [],        // {type:"word", text} or {type:"gap", options, shown, choice}
    asking: -1,       // index of the gap being asked about
    more: false,      // "Something else" is open
    editing: -1,      // index of the word being edited
    hypotheses: [],
    others: null,     // null, "loading", "none" or a list of sentences
    spoken: false,
    kept: false,
    reason: "",
    message: "",
  });
  const state = { screen: saved.setupDone ? "idle" : "setup", step: 0, sheet: "", gemini: false, ...fresh() };
  let drawn = "";
  let recorder = null;
  let request = null;

  function go(screen, changes = {}) {
    Object.assign(state, changes, { screen });
    render();
  }
  function reset(screen = "idle") {
    request?.abort();
    speechSynthesis?.cancel();
    go(screen, fresh());
  }

  // ---- Small DOM helpers ----
  function h(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(props)) {
      if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else if (key === "class") node.className = value;
      else if (typeof value === "boolean") node.toggleAttribute(key, value);
      else node.setAttribute(key, value);
    }
    node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
    return node;
  }
  const ICONS = {
    mic: ["M9 6a3 3 0 0 1 6 0v5a3 3 0 0 1-6 0z", "M5 11a7 7 0 0 0 14 0M12 18v3"],
    stop: ["M7 7h10v10H7z", ""],
    speak: ["M4 9v6h4l5 4V5L8 9z", "M17 9a4 4 0 0 1 0 6"],
  };
  function icon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    ICONS[name].forEach((d, i) => {
      const path = document.createElementNS(svg.namespaceURI, "path");
      path.setAttribute("d", d);
      path.setAttribute("fill", i ? "none" : "currentColor");
      path.setAttribute("stroke", "currentColor");
      path.setAttribute("stroke-width", "2");
      path.setAttribute("stroke-linecap", "round");
      path.setAttribute("stroke-linejoin", "round");
      svg.append(path);
    });
    return svg;
  }
  const btn = (label, onclick, kind = "", props = {}) =>
    h("button", { type: "button", class: `btn ${kind}`, onclick, ...props }, label);
  const title = (text) => h("h1", { tabindex: "-1" }, text);

  // ---- The sentence ----
  const partText = (p) => (p.type === "gap" ? p.choice : p.text);
  const sentence = () => state.parts.map(partText).filter(Boolean).join(" ");
  const nextGap = () => state.parts.findIndex((p) => p.type === "gap" && p.choice === null);
  const gapsLeft = () => state.parts.filter((p) => p.type === "gap" && p.choice === null).length;
  const wordsOf = (text) => text.split(/\s+/).filter(Boolean).map((t) => ({ type: "word", text: t }));

  function afterChange() {
    const next = nextGap();
    go(next < 0 ? "check" : "choosing", { asking: next, more: false, editing: -1, others: null, spoken: false, kept: false });
  }
  function choose(text) {
    if (state.asking < 0) return;
    state.parts[state.asking].choice = text;
    afterChange();
  }
  function startFrom(text) { // a saved phrase or another sentence: checked first, never spoken at once
    go("check", { ...fresh(), parts: wordsOf(text), hypotheses: state.hypotheses });
  }

  // ---- Recording ----
  async function startRecording() {
    if (state.screen === "recording" || state.screen === "starting") return;
    reset("starting");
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
      stream.getTracks().forEach((t) => t.stop());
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
      $("record")?.style.setProperty("--level", level.toFixed(2));
      if ($("clock")) $("clock").textContent = `${Math.floor(seconds)} of ${MAX_SECONDS} seconds`;
      if (seconds >= MAX_SECONDS) recorder?.finish(true);
    }, 100);
    media.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    media.onstop = () => {
      clearInterval(timer);
      stream.getTracks().forEach((t) => t.stop());
      audio.close();
      recorder = null;
      if (!keep) return;
      const type = media.mimeType || "audio/webm";
      send(new Blob(chunks, { type }), type.includes("mp4") ? "recording.mp4" : "recording.webm");
    };
    recorder = { finish(use) { keep = use; if (media.state !== "inactive") media.stop(); } };
    media.start();
    go("recording");
  }
  function cancelRecording() {
    recorder?.finish(false);
    reset();
  }

  // ---- Server ----
  const fail = (message) => go("error", { message });
  async function call(path, options) {
    const response = await fetch(path, options);
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.error || "Something went wrong. Please try again.");
    return body;
  }
  async function send(file, name) {
    reset("processing");
    const mine = (request = new AbortController());
    const form = new FormData();
    form.append("audio", file, name);
    form.append("context", saved.context);
    form.append("phrasebook", JSON.stringify(saved.phrases));
    try {
      const body = await call("api/interpret", { method: "POST", body: form, signal: mine.signal });
      if (request !== mine) return;
      if (body.status === "repeat") return go("repeat", { reason: body.reason, hypotheses: body.hypotheses });
      state.hypotheses = body.hypotheses;
      state.parts = body.segments.flatMap((s) =>
        s.type === "locked"
          ? s.words.map((text) => ({ type: "word", text }))
          : [{ type: "gap", options: s.options, shown: s.shown, choice: null }]);
      afterChange();
    } catch (error) {
      if (request !== mine || error.name === "AbortError") return;
      fail(error instanceof TypeError ? "Meant can't reach its server. Check that it is running." : error.message);
    }
  }
  async function showOthers() {
    const current = sentence();
    const mine = (request = new AbortController());
    go("check", { others: "loading" });
    let found = [];
    try {
      const body = await call("api/sentences", {
        method: "POST",
        signal: mine.signal,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sentence: current, hypotheses: state.hypotheses, phrasebook: saved.phrases, context: saved.context }),
      });
      found = body.sentences;
    } catch { /* shown as "none" below */ }
    if (request === mine && state.screen === "check" && state.others === "loading") {
      go("check", { others: found.length ? found : "none" });
    }
  }

  // ---- Speech. Voices that run on this device are used unless the person opts in. ----
  const voices = () =>
    (window.speechSynthesis?.getVoices() || [])
      .filter((v) => v.lang.startsWith("en") && (v.localService || saved.onlineVoices));
  const pickVoice = () => voices().find((v) => v.voiceURI === saved.voice) || voices().find((v) => v.default) || voices()[0];
  function say(text, done = () => {}) {
    const voice = pickVoice();
    if (!voice || !text) return false;
    speechSynthesis.cancel();
    const speech = new SpeechSynthesisUtterance(text);
    speech.voice = voice;
    speech.lang = voice.lang;
    speech.rate = 0.95;
    speech.onend = speech.onerror = done;
    speechSynthesis.speak(speech);
    return true;
  }
  function speak() { // only ever called by the Speak buttons
    if (gapsLeft() || !sentence()) return;
    const back = () => state.screen === "speaking" && go("check", { spoken: true });
    if (say(sentence(), back)) go("speaking", { others: null, editing: -1 });
  }

  // ---- Screens ----
  function sentenceView() {
    return h("div", { class: "sentence clay", role: "group", "aria-label": "Your sentence" },
      state.parts.map((p, i) => {
        if (p.type === "gap" && p.choice === null) {
          const now = i === state.asking;
          return h("button", { type: "button", class: `gap${now ? " now" : ""}`, "aria-label": "Unclear word. Choose it below.",
            onclick: () => go("choosing", { asking: i, more: false, editing: -1 }) }, "?");
        }
        const text = partText(p);
        if (!text) return null;
        return h("button", { type: "button", class: i === state.editing ? "edit" : "", "aria-label": `${text}. Change this word`,
          onclick: () => go(state.screen, { editing: i }) }, text);
      }));
  }
  function textForm(id, label, value, action, onsave, extra = []) {
    const input = h("input", { type: "text", id, autocomplete: "off", maxlength: "200" });
    input.value = value;
    return h("form", { class: "panel", onsubmit: (e) => { e.preventDefault(); if (input.value.trim()) onsave(input.value.trim()); } },
      h("label", { for: id }, label),
      h("div", { class: "field" }, input, h("button", { type: "submit", class: "btn main" }, action), extra));
  }
  function editView() {
    const part = state.parts[state.editing];
    const put = (...words) => { state.parts.splice(state.editing, 1, ...words); afterChange(); };
    const again = part.type === "gap" &&
      btn("Show the choices again", () => { part.choice = null; go("choosing", { asking: state.editing, editing: -1, more: false }); });
    return h("section", { class: "panel" },
      textForm("edit", `Change "${partText(part)}" to`, partText(part), "Save", (text) => put(...wordsOf(text)), [
        btn("Remove word", () => put()),
        btn("Cancel", () => go(state.screen, { editing: -1 })),
      ]), again);
  }
  const optionButton = (o, n) =>
    btn([o.text || "No word here", o.source === "suggested" && h("span", { class: "tag" }, "suggested")], () => choose(o.text), "", { "data-n": String(n + 1) });
  function questionView() {
    const gap = state.parts[state.asking];
    const first = gap.options.slice(0, gap.shown);
    const rest = gap.options.slice(gap.shown);
    const all = state.parts.filter((p) => p.type === "gap");
    const count = all.length > 1 ? `Question ${all.indexOf(gap) + 1} of ${all.length}. ` : "";
    const question = first.length === 1 && first[0].text ? `Did you say "${first[0].text}"?` : "Which did you say?";
    return h("section", { class: "panel" },
      h("h2", { tabindex: "-1", id: "question" }, count + question),
      h("div", { class: "options" }, first.map(optionButton)),
      state.more
        ? [rest.length > 0 && h("div", { class: "options" }, rest.map((o, i) => optionButton(o, first.length + i))),
           textForm("other", "Or type the word", "", "Use this", choose)]
        : btn("Something else", () => { go("choosing", { more: true }); if (!rest.length) $("other").focus(); }));
  }
  const heardView = () => state.hypotheses.length > 0 && h("details", { class: "well" },
    h("summary", {}, "How it heard you"),
    h("ol", {}, state.hypotheses.map((t) => h("li", {}, t || "(nothing)"))));
  function othersView() {
    if (state.others === "loading") return h("p", { class: "quiet" }, "Looking for other sentences...");
    if (state.others === "none") return h("p", { class: "quiet" }, "No other sentences were found. You can tap a word to change it, or say it again.");
    return h("section", { class: "panel" },
      h("h2", { tabindex: "-1", id: "question" }, "Did you mean one of these?"),
      h("div", { class: "options long" }, state.others.map((o, n) =>
        btn([o.text, h("span", { class: "tag" }, "suggested"),
          o.changes_critical && h("span", { class: "warn" }, 'Careful: a "not" or a number is different here')],
        () => startFrom(o.text), "", { "data-n": String(n + 1) }))));
  }
  const noVoice = () => !pickVoice() && h("p", { class: "warn" },
    "No English voice was found on this device. Open Settings to allow online voices.");
  function filePicker() {
    const input = h("input", { type: "file", id: "file", accept: "audio/*,video/webm", hidden: true,
      onchange: () => input.files[0] && send(input.files[0], input.files[0].name) });
    return [input, btn("Use an audio file", () => input.click())];
  }

  const screens = {
    setup() {
      const last = state.step === 2;
      const bodies = [
        () => [title("Which colours are easiest to see?"), lookPicker()],
        () => [title("Which voice should speak for you?"), voicePicker()],
        () => [title("Any phrases you use often?"),
          h("p", { class: "quiet" }, "Names and phrases help Meant suggest the right word. You can skip this."), phrasePicker(false)],
      ];
      const finish = () => { save({ setupDone: true }); go("idle"); };
      return [
        h("div", { class: "row" }, h("span", { class: "pips", role: "img", "aria-label": `Step ${state.step + 1} of 3` },
          [0, 1, 2].map((i) => h("i", { class: i === state.step ? "on" : "" }))), btn("Skip", finish, "plain")),
        h("section", { class: "panel" }, bodies[state.step]()),
        h("div", { class: "row" },
          btn(last ? "Start using Meant" : "Next", () => (last ? finish() : go("setup", { step: state.step + 1 })), "main"),
          state.step > 0 && btn("Back", () => go("setup", { step: state.step - 1 }))),
      ];
    },
    idle: () => [h("div", { class: "centre" },
      title("Tap the button and speak"),
      h("button", { type: "button", class: "record", id: "record", onclick: startRecording }, icon("mic"), "Record"),
      filePicker(),
      h("p", { class: "quiet" }, "Your recording is not saved.", state.gemini ? " Only text is sent to Google Gemini for suggestions." : ""))],
    starting: () => [h("div", { class: "centre" }, title("Allow the microphone"),
      h("p", { class: "quiet" }, "Your browser may ask for permission."), btn("Cancel", () => reset()))],
    recording: () => [h("div", { class: "centre" }, title("Listening"),
      h("button", { type: "button", class: "record on", id: "record", onclick: () => recorder?.finish(true) }, icon("stop"), "Stop"),
      h("p", { id: "clock" }, `0 of ${MAX_SECONDS} seconds`), btn("Cancel", cancelRecording))],
    processing: () => [h("div", { class: "centre" }, title("Working out what you said"),
      h("div", { class: "working well" }, h("i")),
      h("p", { class: "quiet" }, "This usually takes a few seconds."), btn("Cancel", () => reset()))],
    choosing() {
      const left = gapsLeft();
      return [title(left === 1 ? "One part wasn't clear" : `${left} parts weren't clear`), sentenceView(),
        state.editing >= 0 ? editView() : questionView(),
        btn(`${left} ${left === 1 ? "word" : "words"} left to check`, speak, "main speak", { disabled: true }),
        h("div", { class: "row" }, btn("Say it again", startRecording), btn("Start over", () => reset())), heardView()];
    },
    check() {
      const text = sentence();
      const canAsk = state.gemini && state.hypotheses.length > 0 && text;
      const keep = () => { addPhrase(text); go("check", { kept: true }); };
      return [title(state.spoken ? "Done" : "Is this right?"), sentenceView(),
        state.editing >= 0 ? editView() : !state.spoken && h("p", { class: "quiet" }, text ? "Tap any word to change it." : "There are no words left. Say it again, or start over."),
        noVoice(),
        btn([icon("speak"), state.spoken ? "Speak again" : "Speak"], speak, "main speak", { id: "speak", disabled: !text || !pickVoice() }),
        Array.isArray(state.others) || typeof state.others === "string" ? othersView() : null,
        h("div", { class: "row" },
          canAsk && !state.spoken && state.others === null && btn("Show other sentences", showOthers),
          state.spoken && btn(state.kept || saved.phrases.includes(text) ? "Phrase saved" : "Save this phrase", keep, "", { disabled: state.kept || saved.phrases.includes(text) }),
          !state.spoken && btn("Say it again", startRecording),
          btn("Start over", () => reset())),
        heardView()];
    },
    speaking: () => [h("div", { class: "centre" }, title("Speaking"),
      h("p", { class: "sentence big clay" }, sentence()),
      btn([icon("stop"), "Stop"], () => { speechSynthesis.cancel(); go("check", { spoken: true }); }))],
    repeat: () => [h("div", { class: "centre" },
      title(state.reason === "no_speech" ? "I didn't hear any words" : "I didn't catch enough of that"),
      h("p", {}, "Could you say it once more?"),
      h("button", { type: "button", class: "record", id: "record", onclick: startRecording }, icon("mic"), "Try again"),
      btn("Start over", () => reset())), heardView()],
    error: () => [h("div", { class: "centre" }, title("That didn't work"), h("p", {}, state.message),
      btn("Try again", startRecording, "main speak"), filePicker(), btn("Start over", () => reset()))],
  };

  // ---- Settings, phrases and place. Used in setup and in the sheets. ----
  const redraw = () => (state.sheet ? openSheet(state.sheet) : render());
  const lookPicker = () => h("div", { class: "options" }, LOOKS.map(([id, name, about]) =>
    btn([name, h("span", { class: "tag" }, about)], () => { save({ look: id }); redraw(); }, "", { "aria-pressed": String(saved.look === id) })));
  function voicePicker() {
    const list = voices();
    const current = pickVoice();
    return h("div", { class: "panel" },
      h("p", { class: "quiet" }, list.length ? "Tap one to hear it." : "No English voice was found on this device."),
      h("div", { class: "options long" }, list.slice(0, 6).map((v) =>
        btn([v.name.replace(/^Microsoft | - English.*$/g, ""), !v.localService && h("span", { class: "tag" }, "online")],
          () => { save({ voice: v.voiceURI }); say("Hello. This is how I sound."); redraw(); }, "",
          { "aria-pressed": String(v === current) }))),
      btn(saved.onlineVoices ? "Online voices: on" : "Online voices: off", () => { save({ onlineVoices: !saved.onlineVoices }); redraw(); }, "",
        { "aria-pressed": String(saved.onlineVoices) }),
      h("p", { class: "quiet" }, "Online voices send your sentence to the company that provides the voice."));
  }
  function addPhrase(text) {
    const phrase = text.trim().slice(0, 100);
    if (phrase && !saved.phrases.includes(phrase)) save({ phrases: [...saved.phrases, phrase].slice(-50) });
  }
  function phrasePicker(canUse) {
    return h("div", { class: "panel" },
      textForm("phrase", "Add a phrase or a name", "", "Add", (text) => { addPhrase(text); redraw(); $("phrase").focus(); }),
      saved.phrases.length > 0 && h("ul", { class: "phrases" }, saved.phrases.map((p) => h("li", {},
        canUse ? btn(p, () => { closeSheet(); state.hypotheses = []; startFrom(p); }) : h("span", { class: "btn" }, p),
        btn("Remove", () => { save({ phrases: saved.phrases.filter((x) => x !== p) }); redraw(); }, "", { "aria-label": `Remove ${p}` })))));
  }
  const sheets = {
    phrases: () => ["Your phrases", h("p", { class: "quiet" }, "Tap a phrase to use it. You still check it before it is spoken."), phrasePicker(true)],
    place: () => ["Where are you?", h("p", { class: "quiet" }, "This helps Meant suggest words that fit."),
      h("div", { class: "options" }, PLACES.map((p) =>
        btn(p, () => { save({ context: saved.context === p ? "" : p }); redraw(); render(); }, "", { "aria-pressed": String(saved.context === p) }))),
      textForm("place", "Or describe it", PLACES.includes(saved.context) ? "" : saved.context, "Save", (text) => { save({ context: text }); closeSheet(); render(); }),
      saved.context && btn("Clear the place", () => { save({ context: "" }); redraw(); render(); })],
    settings: () => ["Settings", h("h3", {}, "Colours"), lookPicker(), h("h3", {}, "Voice"), voicePicker(),
      h("h3", {}, "Saved data"), h("p", { class: "quiet" }, "Your phrases, place and settings are kept in this browser only."),
      btn("Clear saved data", clearData)],
  };
  function clearData(event) {
    if (event.currentTarget.dataset.sure) {
      try { localStorage.removeItem("meant"); } catch { /* storage is blocked */ }
      saved = defaults();
      document.documentElement.dataset.look = saved.look;
      closeSheet();
      return reset();
    }
    event.currentTarget.dataset.sure = "yes";
    event.currentTarget.textContent = "Tap again to clear everything";
  }
  function openSheet(name) {
    const sheet = $("sheet");
    const top = sheet.open ? sheet.scrollTop : 0;
    const at = sheet.open ? [...sheet.querySelectorAll("button, input")].indexOf(document.activeElement) : -1;
    state.sheet = name;
    const [heading, ...body] = sheets[name]();
    sheet.replaceChildren(h("div", { class: "panel" },
      h("h2", { id: "sheet-title", tabindex: "-1" }, heading), body.filter(Boolean), btn("Done", closeSheet, "main")));
    if (!sheet.open) { sheet.showModal(); $("sheet-title").focus(); }
    else if (at >= 0) sheet.querySelectorAll("button, input")[at]?.focus();
    sheet.scrollTop = top;
  }
  const closeSheet = () => $("sheet").close();
  $("sheet").addEventListener("close", () => { state.sheet = ""; render(); });

  // ---- Drawing ----
  function render() {
    const busy = ["starting", "recording", "processing", "speaking", "setup"].includes(state.screen);
    $("bar").replaceChildren(
      h("a", { class: "brand", href: "index.html" }, h("i"), "Meant"),
      ...(busy ? [] : [
        btn(h("span", {}, saved.context || "Place"), () => openSheet("place"), "", { "aria-label": `Place: ${saved.context || "not set"}` }),
        btn(`Phrases${saved.phrases.length ? ` (${saved.phrases.length})` : ""}`, () => openSheet("phrases")),
        btn("Settings", () => openSheet("settings")),
      ]));

    const stage = $("stage");
    const opened = stage.querySelector("details")?.open;
    const at = [...stage.querySelectorAll("button, input")].indexOf(document.activeElement);
    stage.replaceChildren(...screens[state.screen]().flat().filter(Boolean));
    if (opened && stage.querySelector("details")) stage.querySelector("details").open = true;

    // Move focus only when the view changes, so the keyboard and screen reader follow.
    const view = [state.screen, state.step, state.asking, state.editing, state.spoken, Array.isArray(state.others)].join();
    if (view !== drawn) {
      const target = state.editing >= 0 ? $("edit") : $("question") || stage.querySelector("h1");
      target?.focus({ preventScroll: state.screen !== "check" && state.screen !== "choosing" });
      const h1 = stage.querySelector("h1")?.textContent || "";
      $("live").textContent = state.screen === "check" ? `${h1} ${sentence()}` : h1;
      if (drawn.split(",")[0] !== state.screen) window.scrollTo(0, 0);
      drawn = view;
    } else if (at >= 0) {
      stage.querySelectorAll("button, input")[at]?.focus();
    }
  }

  document.addEventListener("keydown", (event) => {
    if (event.repeat || event.ctrlKey || event.metaKey || event.altKey || $("sheet").open) return;
    const active = document.activeElement;
    if (event.key === "Escape" && state.editing >= 0) return go(state.screen, { editing: -1 });
    if (active?.tagName === "INPUT") return;
    if (/^[1-9]$/.test(event.key)) return void document.querySelector(`#stage [data-n="${event.key}"]`)?.click();
    if (event.key === " " && !active?.closest("button, a, summary")) {
      event.preventDefault();
      if (state.screen === "recording") recorder?.finish(true);
      else if (["idle", "repeat", "error"].includes(state.screen)) startRecording();
    }
  });
  window.speechSynthesis?.addEventListener?.("voiceschanged", () => {
    if (state.sheet === "settings") openSheet("settings");
    else if (["setup", "check"].includes(state.screen)) render();
  });
  call("api/health").then((b) => { state.gemini = b.gemini_configured; if (state.screen === "idle") render(); }).catch(() => {});
  render();
}
