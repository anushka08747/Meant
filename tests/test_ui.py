"""The interface in a real browser. Skipped without Playwright and Chromium.

To run these: pip install playwright, then playwright install chromium.
"""

import json
import threading
import time

import pytest

pytest.importorskip("playwright")
uvicorn = pytest.importorskip("uvicorn")
from playwright.sync_api import Error, expect, sync_playwright

from app import config, samples

# Records what would be spoken, and ends each sentence shortly afterwards.
FAKE_SPEECH = """
window.spoken = [];
const local = {name: "Test", lang: "en-US", localService: true, default: true, voiceURI: "test"};
const online = {name: "Online", lang: "en-US", localService: false, default: false, voiceURI: "online"};
window.SpeechSynthesisUtterance = function (text) { this.text = text; };
Object.defineProperty(window, "speechSynthesis", {value: {
  getVoices: () => window.manyVoices || (window.noLocalVoice ? [online] : [local, online]),
  cancel() {}, addEventListener() {},
  speak(u) { window.spoken.push([u.text, u.voice.voiceURI]); setTimeout(() => u.onend(), 150); },
}});
"""


@pytest.fixture(scope="module")
def server():
    from app.main import app

    patch = pytest.MonkeyPatch()
    patch.setattr(config, "FAKE_ASR", True)
    patch.setattr(config, "GEMINI_API_KEY", "")
    instance = uvicorn.Server(uvicorn.Config(app, port=8131, log_level="error"))
    thread = threading.Thread(target=instance.run)
    thread.start()
    while not instance.started:
        time.sleep(0.05)
    yield "http://localhost:8131/"
    instance.should_exit = True
    thread.join()
    patch.undo()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        try:
            chrome = p.chromium.launch(
                args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
            )
        except Error:
            pytest.skip("Chromium is not installed")
        yield chrome
        chrome.close()


def past_welcome(page):
    page.get_by_role("button", name="Skip, I've done this before").click()


@pytest.fixture
def page(server, browser):
    page = browser.new_page(viewport={"width": 375, "height": 760})
    page.set_default_timeout(5000)
    problems = []
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("request", lambda r: problems.append(r.url) if not r.url.startswith((server, "blob:")) else None)
    page.add_init_script(FAKE_SPEECH)
    page.add_init_script("localStorage.meant ??= JSON.stringify({setupDone: true})")
    page.goto(server + "app.html")
    past_welcome(page)
    yield page
    width = page.evaluate("document.documentElement.scrollWidth")
    page.close()
    assert problems == [], "script errors, or requests to other sites"
    assert width <= 375, "the page scrolls sideways"


def upload(page, name):
    page.set_input_files("#file", {"name": f"{name}.wav", "mimeType": "audio/wav", "buffer": b"x"})


def tap(page, name):
    page.get_by_role("button", name=name, exact=True).click()


def heading(page, text):
    expect(page.locator("h1")).to_have_text(text)


def spoken(page):
    return [text for text, _ in page.evaluate("window.spoken")]


IDLE = "Take your time.We'll ask if we're not sure."
WHICH = "Which word did you say?"
CHECK = "Tap it to speak it."


def options(page):
    return page.locator(".pick .big").all_inner_texts()


def say(page):
    page.locator("#say").click()
    expect(page.locator(".good")).to_contain_text("Spoken")


def test_choose_then_speak_then_save(page):
    upload(page, "medicine")
    heading(page, WHICH)
    assert options(page) == ["medicine", "machine"]
    expect(page.locator(".pick").first).to_contain_text("heard 3 of 5 times")
    assert page.locator("#say").count() == 0
    page.keyboard.press("2")
    heading(page, CHECK)
    assert spoken(page) == []
    say(page)
    assert page.evaluate("window.spoken") == [["I need my machine from the kitchen.", "test"]]
    expect(page.locator(".good")).to_contain_text("correction kept in this browser")
    tap(page, "Save to my book")
    tap(page, "Say something new")
    tap(page, "Book · 1")
    expect(page.locator("#stage")).to_contain_text("Private learning · 1")


def test_keyboard_only(page):
    heading(page, IDLE)
    page.keyboard.press("Space")
    expect(page.locator("#clock")).to_be_visible()
    page.wait_for_timeout(400)
    page.keyboard.press("Space")
    heading(page, WHICH)
    page.keyboard.press("1")
    heading(page, CHECK)
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.id") == "say"
    page.keyboard.press("Enter")
    expect(page.locator(".good")).to_be_visible()
    assert spoken(page) == ["I need my medicine from the kitchen."]


def test_something_else(page):
    upload(page, "medicine")
    tap(page, "Something else")
    assert options(page) == ["medicine", "machine", "madison"]
    page.get_by_label("Or type it").fill("magazine")
    page.keyboard.press("Enter")
    expect(page.locator("#say")).to_contain_text("magazine")


def test_single_option_is_a_question(page):
    upload(page, "low_probability")
    heading(page, "Is this the word you said?")
    assert options(page) == ["Water"]


def test_words_can_be_changed_and_removed(page):
    upload(page, "all_agree")
    heading(page, CHECK)
    tap(page, "Change a word")
    tap(page, "need")
    page.locator("#edit").fill("<b>want</b> all")
    tap(page, "Save")
    assert page.locator(".words b").count() == 0  # shown as text, not as markup
    tap(page, "all")
    tap(page, "Remove word")
    tap(page, "Done")
    say(page)
    assert spoken(page) == ["I <b>want</b> my medicine."]


def test_removing_every_word_leaves_nothing_to_speak(page):
    page.evaluate("localStorage.meant = JSON.stringify({setupDone: true, book: [{kind: 'phrases', text: 'Hello'}]})")
    page.reload()
    past_welcome(page)
    tap(page, "Book · 1")
    tap(page, "Use Hello")
    tap(page, "Change a word")
    tap(page, "Hello")
    tap(page, "Remove word")
    tap(page, "Done")
    assert page.locator("#say").count() == 0


def test_a_negation_is_asked_about(page):
    upload(page, "negation")
    heading(page, WHICH)
    assert options(page) == ["not", "No word here"]


@pytest.mark.parametrize(
    "name, text",
    [("too_unclear", "I didn't catch enough of that."), ("no_speech", "I didn't hear any words.")],
)
def test_repeat(page, name, text):
    upload(page, name)
    heading(page, text)
    assert page.locator("#say").count() == 0
    tap(page, "Try again")
    expect(page.locator("#clock")).to_be_visible()


def test_server_error_then_recovery(page):
    page.route("**/api/interpret", lambda r: r.fulfill(status=400, json={"error": "The audio clip is too long."}))
    upload(page, "medicine")
    heading(page, "That didn't work.")
    expect(page.locator("#stage")).to_contain_text("The audio clip is too long.")
    page.unroute("**/api/interpret")
    upload(page, "all_agree")
    heading(page, CHECK)


def test_microphone_refused(page):
    page.evaluate("() => { navigator.mediaDevices.getUserMedia = async () => { throw new DOMException('', 'NotAllowedError'); }; }")
    page.locator("#record").click()
    heading(page, "That didn't work.")
    expect(page.locator("#stage")).to_contain_text("can't use the microphone")


def test_cancelled_recording_is_not_sent(page):
    calls = []
    page.on("request", lambda r: calls.append(r.url) if "interpret" in r.url else None)
    page.locator("#record").click()
    expect(page.locator("#clock")).to_be_visible()
    tap(page, "Cancel")
    heading(page, IDLE)
    page.wait_for_timeout(200)
    assert calls == []


def with_gemini(page, sentences):
    """Pretend that Gemini is set up. Returns the requests for sentences."""
    health = {"ok": True, "asr_ready": True, "gemini_configured": True, "gemini_model": "gemini-3.5-flash-lite"}
    page.route("**/api/health", lambda r: r.fulfill(json=health))
    sent = []

    def reply(route):
        sent.append(json.loads(route.request.post_data))
        route.fulfill(json={"sentences": sentences, "suggestions_available": True})

    page.route("**/api/sentences", reply)
    page.reload()
    past_welcome(page)
    expect(page.locator("#live-pill")).to_have_text("LIVE | Gemini 3.5 Flash Lite")
    return sent


def test_other_sentences_are_checked_before_speaking(page):
    sent = with_gemini(page, [{"text": "I do want my medicine", "changes_critical": True}])
    expect(page.locator("#stage")).to_contain_text("Only text is sent to Google Gemini")
    upload(page, "all_agree")
    tap(page, "Show other sentences")
    option = page.locator("[data-n='1']")
    expect(option).to_contain_text("Careful")
    option.click()
    expect(page.locator("#say")).to_contain_text("I do want my medicine")
    assert spoken(page) == [] and sent[0]["sentence"] == "I need my medicine."
    say(page)
    assert spoken(page) == ["I do want my medicine"]


def test_guesses_are_only_shown_on_request(page):
    sent = with_gemini(page, [{"text": "The boat is here", "changes_critical": False}])
    upload(page, "too_unclear")
    heading(page, "I didn't catch enough of that.")
    assert sent == []
    tap(page, "Show guesses anyway")
    page.locator("[data-n='1']").click()
    heading(page, CHECK)
    assert spoken(page) == []


def test_online_voices_need_permission(page):
    page.evaluate("window.noLocalVoice = true")
    upload(page, "all_agree")
    expect(page.locator("#say")).to_be_disabled()
    expect(page.locator("#stage")).to_contain_text("No English voice was found on this device")
    tap(page, "Start over")
    tap(page, "Colours, text size and voice")
    tap(page, "Online voices: off")
    tap(page, "Done")
    upload(page, "all_agree")
    expect(page.locator("#say")).to_be_enabled()


def test_online_voices_show_beside_five_device_voices(page):
    page.evaluate("""window.manyVoices = [...Array(12).keys()].map((n) => (
        {name: (n < 5 ? "Device " : "Cloud ") + n, lang: "en-US", localService: n < 5, default: n === 0, voiceURI: "v" + n}))""")
    tap(page, "Colours, text size and voice")
    rows = page.locator(".choice", has_text="Cloud")
    expect(rows).to_have_count(0)
    tap(page, "Online voices: off")
    expect(rows).to_have_count(5)
    tap(page, "Show all 7 online voices")
    expect(rows).to_have_count(7)
    rows.last.click()
    assert page.evaluate("window.spoken.at(-1)[1]") == "v11"
    page.evaluate("window.manyVoices = window.manyVoices.slice(0, 5)")
    tap(page, "Online voices: on")
    tap(page, "Online voices: off")
    expect(page.locator("#stage")).to_contain_text("This browser has no online voices")


def test_book_place_and_clearing(page):
    tap(page, "Book")
    page.locator("#note").fill("Call my sister. I live by the park.")
    tap(page, "Read my note")
    expect(page.locator("#stage")).to_contain_text("Added 2 to your book.")
    tap(page, "Remove I live by the park.")
    tap(page, "Done")
    tap(page, "Place: not set")
    tap(page, "Home")
    tap(page, "Done")
    page.evaluate("""() => {
      window.fields = {};
      const append = FormData.prototype.append;
      FormData.prototype.append = function (k, v, ...rest) { window.fields[k] = v; return append.call(this, k, v, ...rest); };
    }""")
    upload(page, "medicine")
    heading(page, WHICH)
    assert page.evaluate("[fields.phrasebook, fields.context, fields.corrections]") == ['["Call my sister."]', "Home", "[]"]
    tap(page, "Start over")
    tap(page, "Book · 1")
    tap(page, "Use Call my sister.")
    heading(page, CHECK)
    assert spoken(page) == []
    tap(page, "Start over")
    tap(page, "Book · 1")
    tap(page, "Clear saved data")
    tap(page, "Tap again to clear everything")
    assert page.evaluate("localStorage.getItem('meant')") is None


READY = "Let's get you ready to speak."


def test_open_meant_goes_through_setup_to_recording(page, server):
    page.add_init_script("if (!sessionStorage.fresh) { sessionStorage.fresh = 1; localStorage.meant = '{}'; }")
    page.goto(server)
    page.get_by_role("link", name="Open Meant").first.click()
    heading(page, READY)
    assert page.evaluate("document.documentElement.dataset.look") == "daylight"
    assert page.get_by_role("button", name="Skip, I've done this before").count() == 0
    assert page.evaluate(CONTRAST) == {"low": [], "small": []}
    tap(page, "Get started")
    heading(page, "Colours that are easy on you.")
    expect(page.locator(".choice[aria-pressed=true]")).to_contain_text("Daylight")
    tap(page, "Back")
    heading(page, READY)
    tap(page, "Get started")
    page.locator(".choice", has_text="Dusk").click()
    assert page.evaluate("document.documentElement.dataset.look") == "dusk"
    tap(page, "Next: your voice")
    page.locator(".choice", has_text="Test").click()
    assert spoken(page) == ["Hello. This is how I sound."]
    tap(page, "Next: your phrasebook")
    heading(page, "Tell it about you, in your own words.")
    tap(page, "Start speaking")
    heading(page, IDLE)
    # Next time it opens at the same page, with the choices kept and a way past setup.
    page.reload()
    heading(page, READY)
    assert page.evaluate("document.documentElement.dataset.look") == "dusk"
    tap(page, "Skip, I've done this before")
    heading(page, IDLE)


def test_colours_saved_by_the_old_version_become_light(page):
    page.evaluate("localStorage.meant = JSON.stringify({setupDone: true, look: 'dusk'})")
    page.reload()
    assert page.evaluate("document.documentElement.dataset.look") == "daylight"


@pytest.fixture
def clips(tmp_path, monkeypatch):
    for name in samples.NAMES[:3]:
        folder = tmp_path / name.split("/")[0]
        folder.mkdir(exist_ok=True)
        (tmp_path / f"{name}.txt").write_text(f"Prompt {name}")
        (tmp_path / f"{name}.wav").write_bytes(b"RIFF")
    monkeypatch.setattr(samples, "CLIPS", tmp_path)


def test_clips_page(clips, page):
    tap(page, "Hear real clips")
    heading(page, "Hear it work on real speech.")
    expect(page.locator(".clip")).to_have_count(3)
    clip = page.locator(".clip").nth(1)
    clip.get_by_role("button", name="Run Meant").click()
    expect(clip.locator(".ask")).to_have_text(WHICH)
    clip.locator(".pick").first.click()
    assert spoken(page) == []
    clip.locator(".hot").click()
    expect(page.locator(".good")).to_have_text("✓ Spoken")  # nothing is learned from a clip
    tap(page, "Back to the clips")
    expect(page.locator(".clip").nth(1).locator(".hot")).to_be_visible()
    assert page.evaluate("JSON.parse(localStorage.meant).learned || []") == []


def test_clips_page_without_the_dataset(page, monkeypatch, tmp_path):
    monkeypatch.setattr(samples, "CLIPS", tmp_path)
    tap(page, "Hear real clips")
    expect(page.locator("#stage")).to_contain_text("The TORGO clips are not on this computer")


CONTRAST = """() => {
  const rgb = v => (v.match(/[\\d.]+/g) || []).map(Number);
  const lum = c => { const [r, g, b] = c.slice(0, 3).map(x => (x /= 255) <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4); return .2126 * r + .7152 * g + .0722 * b; };
  const low = [];
  for (const el of document.querySelectorAll("h1, h1 em, h2, p, label, summary, .btn, .pill, .big, .tag, .gap, .soft, strong, .chips button")) {
    if (!el.offsetHeight || el.id === "live") continue;
    let at = el, bg;
    while (at) { bg = rgb(getComputedStyle(at).backgroundColor); if (bg.length === 3 || bg[3] === 1) break; at = at.parentElement; }
    const [a, b] = [lum(rgb(getComputedStyle(el).color)), lum(bg)].sort((x, y) => y - x);
    const ratio = (a + .05) / (b + .05);
    if (ratio < 4.5) low.push([el.textContent.slice(0, 30), ratio.toFixed(2)]);
  }
  const small = [...document.querySelectorAll("button, summary, input:not([hidden])")].filter(e => e.offsetHeight && e.offsetHeight < 64).map(e => e.textContent);
  return {low, small};
}"""


@pytest.mark.parametrize("look", ["dusk", "contrast", "daylight"])
def test_text_contrast_and_target_size(page, look):
    page.evaluate("l => { localStorage.meant = JSON.stringify({setupDone: true, colours: l, context: 'Home', book: [{kind: 'phrases', text: 'Hi'}]}) }", look)
    page.reload()
    past_welcome(page)
    assert page.evaluate("document.documentElement.dataset.look") == look
    clean = {"low": [], "small": []}
    assert page.evaluate(CONTRAST) == clean
    upload(page, "medicine")
    heading(page, WHICH)
    assert page.evaluate(CONTRAST) == clean
    page.keyboard.press("1")
    heading(page, CHECK)
    assert page.evaluate(CONTRAST) == clean
    tap(page, "Start over")
    for name in ("Book · 1", "Colours, text size and voice", "Place: Home"):
        tap(page, name)
        assert page.evaluate(CONTRAST) == clean
        tap(page, "Done")


def test_larger_text_still_fits(page):
    tap(page, "Colours, text size and voice")
    tap(page, "Larger text: off")
    tap(page, "Done")
    upload(page, "medicine")
    heading(page, WHICH)


@pytest.mark.parametrize("width", [375, 768, 1280])
def test_homepage(page, server, width):
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(server)
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    page.get_by_role("link", name="Hear real clips").click()
    heading(page, "Hear it work on real speech.")
    page.goto(server)
    page.get_by_role("link", name="Open Meant").first.click()
    heading(page, READY)
    page.set_viewport_size({"width": 375, "height": 760})
