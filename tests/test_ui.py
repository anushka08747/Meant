"""The interface in a real browser. Skipped without Playwright and Chrome.

To run these: pip install playwright. They use the Chrome already installed.
"""

import json
import re
import threading
import time

import pytest

pytest.importorskip("playwright")
uvicorn = pytest.importorskip("uvicorn")
from playwright.sync_api import Error, expect, sync_playwright

from app import config

# Records what would be spoken, and ends each sentence shortly afterwards.
FAKE_SPEECH = """
window.spoken = [];
const local = {name: "Test", lang: "en-US", localService: true, default: true, voiceURI: "test"};
const online = {name: "Online", lang: "en-US", localService: false, default: false, voiceURI: "online"};
window.SpeechSynthesisUtterance = function (text) { this.text = text; };
Object.defineProperty(window, "speechSynthesis", {value: {
  getVoices: () => window.noLocalVoice ? [online] : [local, online],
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
                channel="chrome",
                args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
            )
        except Error:
            pytest.skip("Chrome is not installed")
        yield chrome
        chrome.close()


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


def test_choose_then_speak_then_save(page):
    upload(page, "medicine")
    heading(page, "One part wasn't clear")
    assert page.locator("#stage .options .btn").all_inner_texts() == ["medicine", "machine"]
    expect(page.locator(".speak")).to_be_disabled()
    expect(page.locator(".speak")).to_have_text("1 word left to check")
    assert page.locator("[aria-pressed=true]").count() == 0
    tap(page, "machine")
    heading(page, "Is this right?")
    assert spoken(page) == []
    tap(page, "Speak")
    heading(page, "Speaking")
    heading(page, "Done")
    assert page.evaluate("window.spoken") == [["I need my machine from the kitchen.", "test"]]
    tap(page, "Save this phrase")
    expect(page.get_by_role("button", name="Phrases (1)")).to_be_visible()


def test_keyboard_only(page):
    heading(page, "Tap the button and speak")
    page.keyboard.press("Space")
    heading(page, "Listening")
    page.wait_for_timeout(400)
    page.keyboard.press("Space")
    heading(page, "One part wasn't clear")
    page.keyboard.press("1")
    heading(page, "Is this right?")
    for _ in range(20):
        page.keyboard.press("Tab")
        if page.evaluate("document.activeElement.id") == "speak":
            break
    page.keyboard.press("Enter")
    heading(page, "Done")
    assert spoken(page) == ["I need my medicine from the kitchen."]


def test_something_else(page):
    upload(page, "medicine")
    tap(page, "Something else")
    expect(page.get_by_role("button", name="madison")).to_be_visible()
    page.get_by_label("Or type the word").fill("magazine")
    page.keyboard.press("Enter")
    expect(page.locator(".sentence")).to_contain_text("magazine")


def test_locked_words_can_be_changed_and_removed(page):
    upload(page, "all_agree")
    heading(page, "Is this right?")
    page.get_by_role("button", name="need. Change this word").click()
    page.locator("#edit").fill("<b>want</b> all")
    tap(page, "Save")
    assert page.locator(".sentence b").count() == 0  # shown as text, not as markup
    page.get_by_role("button", name="all. Change this word").click()
    tap(page, "Remove word")
    tap(page, "Speak")
    heading(page, "Done")
    assert spoken(page) == ["I <b>want</b> my medicine."]


def test_a_negation_is_asked_about(page):
    upload(page, "negation")
    heading(page, "One part wasn't clear")
    assert page.locator("#stage .options .btn").all_inner_texts() == ["not", "No word here"]


@pytest.mark.parametrize(
    "name, text", [("too_unclear", "I didn't catch enough of that"), ("no_speech", "I didn't hear any words")]
)
def test_repeat(page, name, text):
    upload(page, name)
    heading(page, text)
    expect(page.get_by_role("button", name="Try again")).to_be_visible()


def test_server_error_then_recovery(page):
    page.route("**/api/interpret", lambda r: r.fulfill(status=400, json={"error": "The audio clip is too long."}))
    upload(page, "medicine")
    heading(page, "That didn't work")
    expect(page.locator("#stage")).to_contain_text("The audio clip is too long.")
    page.unroute("**/api/interpret")
    upload(page, "all_agree")
    heading(page, "Is this right?")


def test_microphone_refused(page):
    page.evaluate("() => { navigator.mediaDevices.getUserMedia = async () => { throw new DOMException('', 'NotAllowedError'); }; }")
    page.locator("#record").click()
    heading(page, "That didn't work")
    expect(page.locator("#stage")).to_contain_text("can't use the microphone")


def test_cancelled_recording_is_not_sent(page):
    calls = []
    page.on("request", lambda r: calls.append(r.url) if "interpret" in r.url else None)
    page.locator("#record").click()
    heading(page, "Listening")
    tap(page, "Cancel")
    heading(page, "Tap the button and speak")
    page.wait_for_timeout(200)
    assert calls == []


def test_other_sentences_are_checked_before_speaking(page):
    page.route("**/api/health", lambda r: r.fulfill(json={"ok": True, "asr_ready": True, "gemini_configured": True}))
    sentences = [{"text": "I do want my medicine", "changes_critical": True}]
    sent = []

    def reply(route):
        sent.append(json.loads(route.request.post_data))
        route.fulfill(json={"sentences": sentences, "suggestions_available": True})

    page.route("**/api/sentences", reply)
    page.reload()
    expect(page.locator("#stage")).to_contain_text("Only text is sent to Google Gemini")
    upload(page, "all_agree")
    tap(page, "Show other sentences")
    option = page.get_by_role("button", name=re.compile("I do want my medicine"))
    expect(option).to_contain_text("Careful")
    option.click()
    heading(page, "Is this right?")
    assert spoken(page) == [] and sent[0]["sentence"] == "I need my medicine."
    tap(page, "Speak")
    heading(page, "Done")
    assert spoken(page) == ["I do want my medicine"]


def test_online_voices_need_permission(page):
    page.evaluate("window.noLocalVoice = true")
    upload(page, "all_agree")
    expect(page.locator("#speak")).to_be_disabled()
    expect(page.locator("#stage")).to_contain_text("No English voice was found on this device")
    tap(page, "Settings")
    tap(page, "Online voices: off")
    tap(page, "Done")
    expect(page.locator("#speak")).to_be_enabled()


def test_phrases_place_and_clearing(page):
    tap(page, "Phrases")
    page.locator("#phrase").fill("Call my sister")
    page.keyboard.press("Enter")
    tap(page, "Done")
    page.get_by_role("button", name="Place: not set").click()
    tap(page, "At home")
    tap(page, "Done")
    page.evaluate("""() => {
      window.fields = {};
      const append = FormData.prototype.append;
      FormData.prototype.append = function (k, v, ...rest) { window.fields[k] = v; return append.call(this, k, v, ...rest); };
    }""")
    upload(page, "medicine")
    heading(page, "One part wasn't clear")
    assert page.evaluate("[fields.phrasebook, fields.context]") == ['["Call my sister"]', "At home"]
    page.get_by_role("button", name="Phrases (1)").click()
    tap(page, "Call my sister")
    heading(page, "Is this right?")
    assert spoken(page) == []
    tap(page, "Settings")
    tap(page, "Clear saved data")
    tap(page, "Tap again to clear everything")
    assert page.evaluate("localStorage.getItem('meant')") is None


def test_first_visit_setup(page):
    page.evaluate("localStorage.clear()")
    page.goto(page.url)
    page.evaluate("localStorage.clear()")
    page.add_init_script("localStorage.meant = '{}'")
    page.reload()
    heading(page, "Which colours are easiest to see?")
    page.get_by_role("button", name=re.compile("^Night")).click()
    assert page.evaluate("document.documentElement.dataset.look") == "night"
    tap(page, "Next")
    tap(page, "Next")
    tap(page, "Start using Meant")
    heading(page, "Tap the button and speak")


@pytest.mark.parametrize("look", ["day", "night", "contrast"])
def test_text_contrast_and_target_size(page, look):
    page.evaluate("l => { document.documentElement.dataset.look = l }", look)
    page.add_style_tag(content="* { transition: none !important }")
    upload(page, "medicine")
    heading(page, "One part wasn't clear")
    result = page.evaluate("""() => {
      const rgb = v => (v.match(/[\\d.]+/g) || []).map(Number);
      const lum = c => { const [r, g, b] = c.slice(0, 3).map(x => (x /= 255) <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4); return .2126 * r + .7152 * g + .0722 * b; };
      const low = [];
      for (const el of document.querySelectorAll("h1, h2, p, summary, .btn, .sentence button, .tag, .brand")) {
        if (!el.offsetHeight || el.id === "live") continue;
        let at = el, bg;
        while (at) { bg = rgb(getComputedStyle(at).backgroundColor); if (bg.length === 3 || bg[3] === 1) break; at = at.parentElement; }
        const [a, b] = [lum(rgb(getComputedStyle(el).color)), lum(bg)].sort((x, y) => y - x);
        const ratio = (a + .05) / (b + .05);
        if (ratio < 4.5) low.push([el.textContent.slice(0, 30), ratio.toFixed(2)]);
      }
      const small = [...document.querySelectorAll("button, summary")].filter(e => e.offsetHeight && e.offsetHeight < 64).map(e => e.textContent);
      return {low, small};
    }""")
    assert result == {"low": [], "small": []}


def test_homepage(page, server):
    page.goto(server)
    tap(page, "medicine")
    expect(page.locator("#demo-gap")).to_have_text("medicine")
    page.get_by_role("link", name="Start speaking").click()
    heading(page, "Tap the button and speak")
