#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_voice_pick.py — Cadence Lang 발음 음성 고르기(vwPickVoice) 우선순위 (Playwright)

확인하는 것
  1  맥 목록: Premium이 Siri·Enhanced·기본 음성·장난 음성보다 먼저 뽑힌다 (미국식·영국식 각각)
  2  Premium이 없으면 Siri → Enhanced → Google → 기기 내장 → 장난 음성 순서로 내려간다
  3  장난·옛 음성(Eddy, Flo, Bells, Zarvox …)만 있으면 그중에서라도 하나를 고른다(읽기가 막히지 않음)
  4  안드로이드/Chrome 목록: Google Deutsch·Google US English·Google UK English가 일반 de-DE·장난 음성보다 먼저
  5  en-US는 미국식, en-GB는 영국식 음성을 각각 고른다(서로 섞이지 않는다)
  6  en-GB 음성이 없을 때 다른 영어 음성으로 대신 읽지 않는다 — 기본 음성 + '전용 음성 없음' 안내
  7  de-DE 음성이 없으면 de-AT 같은 같은 언어권 음성으로 읽고 그 사실을 안내한다
  8  실제 단어장 카드의 발음 버튼을 눌러도 같은 음성이 utterance에 실린다 + 콘솔 오류 0

Usage:
  python3 tests/test_voice_pick.py [--shots DIR]
"""
import argparse, functools, http.server, json, os, re, socket, sys, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIBS = "/workspace/work/_browser_libs/usr/lib/x86_64-linux-gnu"
if os.path.isdir(LIBS):
    os.environ["LD_LIBRARY_PATH"] = LIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

from playwright.sync_api import sync_playwright

FAILS = []
APP = "/index.html"
BEGIN = "// >>> voice-rank (test hook) >>>"
END = "// <<< voice-rank (test hook) <<<"


def fail(m):
    FAILS.append(m)
    print("FAIL ", m)


def ok(m):
    print("ok   ", m)


# ---------------------------------------------------------------- 음성 목록(th)
def V(name, lang, local=True):
    return {"name": name, "lang": lang, "localService": local, "default": False}


# 맥(Safari·Chrome)의 흔한 목록 — Premium·Siri·Enhanced·기본·장난이 한꺼번에
MAC_ALL = [
    V("Eddy (English (US))", "en-US"),
    V("Flo (English (US))", "en-US"),
    V("Grandma (English (US))", "en-US"),
    V("Albert", "en-US"),
    V("Samantha", "en-US"),
    V("Alex", "en-US"),
    V("Samantha (Enhanced)", "en-US"),
    V("Siri", "en-US"),
    V("Ava (Premium)", "en-US"),
    V("Daniel", "en-GB"),
    V("Kate (Enhanced)", "en-GB"),
    V("Oliver (English (UK))", "en-GB"),
    V("Serena (Premium)", "en-GB"),
    V("Zarvox", "en-GB"),
    V("Anna", "de-DE"),
    V("Anna (Enhanced)", "de-DE"),
    V("Anna (Premium)", "de-DE"),
    V("Petra", "de-DE"),
    V("Google Deutsch", "de-DE", local=False),
    V("Bells", "de-DE"),
]

MAC_NO_PREMIUM = [V("Samantha", "en-US"), V("Samantha (Enhanced)", "en-US"),
                  V("Siri", "en-US"), V("Eddy (English (US))", "en-US")]

MAC_ENHANCED = [V("Samantha", "en-US"), V("Samantha (Enhanced)", "en-US"),
                V("Eddy (English (US))", "en-US"), V("Zarvox", "en-US")]

MAC_STANDARD = [V("Eddy (English (US))", "en-US"), V("Flo (English (US))", "en-US"),
                V("Samantha", "en-US"), V("Alex", "en-US")]

MAC_JUNK_ONLY = [V("Eddy (English (US))", "en-US"), V("Bells", "en-US"), V("Zarvox", "en-US")]

# 안드로이드 크롬: Google 음성(localService=false) + 기기 기본 음성 + 장난 음성
ANDROID_ALL = [
    V("English (United States)", "en-US"),
    V("Google US English", "en-US", local=False),
    V("Google UK English Female", "en-GB", local=False),
    V("Google UK English Male", "en-GB", local=False),
    V("Whisper", "en-US"),
    V("Google Deutsch", "de-DE", local=False),
    V("de-DE", "de-DE"),
    V("Samsung Deutsch", "de-DE"),
]

ONLY_US = [V("Samantha", "en-US"), V("Alex", "en-US"), V("Google US English", "en-US", local=False)]
ONLY_DE_AT = [V("Google Deutsch (Österreich)", "de-AT", local=False), V("Martin", "de-AT")]
EN_AU_ONLY = [V("Karen", "en-AU"), V("Google UK English Female", "en-GB", local=False)]


# ---------------------------------------------------------------- 페이지 준비
class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a, **k):
        pass


class Server:
    def __init__(self):
        handler = functools.partial(QuietHandler, directory=ROOT)
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        self.port = sock.getsockname()[1]
        sock.close()
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", self.port), handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base(self):
        return "http://127.0.0.1:%d" % self.port

    def stop(self):
        self.httpd.shutdown()


def watch_console(page, tag):
    def on_console(m):
        if m.type != "error":
            return
        txt = m.text
        if "Failed to load resource" in txt or "ERR_CONNECTION" in txt:
            return      # 썸네일·폰트·유튜브(테스트 환경은 오프라인)
        fail(f"[{tag}] console.error: {txt}")

    page.on("console", on_console)
    page.on("pageerror", lambda e: fail(f"[{tag}] pageerror: {e}"))


def js_str(s):
    return json.dumps(s, ensure_ascii=False)


def store(words):
    t0 = int(time.time() * 1000) - 100 * 24 * 3600 * 1000
    out = []
    for i, (wid, deck, lang, text, meaning) in enumerate(words):
        out.append({
            "id": wid, "deck": deck, "lang": lang, "word": text, "meaning": meaning,
            "example": "", "exampleKo": "", "level": "", "tags": [],
            "reps": 0, "interval": 0, "ef": 2.5, "lapses": 0, "due": 0,
            "createdAt": t0 + (i + 1) * 1000, "lastReviewed": 0,
            "mastered": False, "custom": deck == "custom",
        })
    return {
        "cards": [], "settings": {"speed": 1, "gap": 1.5, "loop": True},
        "dailyLog": {}, "words": out, "wordLog": {},
        "wordsSeeded": True, "wordsSeedVersion": 5,
        "grammar": [], "grammarLog": {}, "grammarSeeded": True,
        "reviewDay": None, "hints": {}, "milestones": {}, "lastBackupAt": 0,
    }


FAKE_SYNTH = """
(function () {
  var VOICES = %s;
  window.__spoken = [];
  var fake = {
    paused: false, pending: false, speaking: false,
    getVoices: function () { return VOICES; },
    speak: function (u) {
      window.__spoken.push({ text: String(u.text || ""), voice: (u.voice && u.voice.name) || null, lang: u.lang || "" });
      if (u.onend) setTimeout(function () { try { u.onend(); } catch (e) {} }, 0);
    },
    cancel: function () {}, pause: function () {}, resume: function () {},
    onvoiceschanged: null,
    addEventListener: function () {}, removeEventListener: function () {},
    dispatchEvent: function () { return true; }
  };
  try { Object.defineProperty(window, "speechSynthesis", { configurable: true, get: function () { return fake; } }); } catch (e) {}
  function U(text) {
    this.text = text; this.voice = null; this.lang = ""; this.rate = 1;
    this.pitch = 1; this.volume = 1; this.onend = null; this.onerror = null; this.onstart = null;
  }
  try { Object.defineProperty(window, "SpeechSynthesisUtterance", { configurable: true, writable: true, value: U }); } catch (e) {}
})();
"""


def new_ctx(browser, voices, st):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                              has_touch=True, locale="ko-KR", device_scale_factor=1)
    ctx.add_init_script(FAKE_SYNTH % js_str(voices))
    ctx.add_init_script(
        "(function(){try{if(!localStorage.getItem('shadowAnki.v1'))"
        "localStorage.setItem('shadowAnki.v1', %s)}catch(e){}})()" % js_str(js_str(st)))
    return ctx


def open_words(page, base):
    page.goto(base + APP, wait_until="domcontentloaded")
    page.wait_for_timeout(800)
    page.click('.tab[data-tab="words"]')
    page.wait_for_timeout(450)


def spoken(page):
    return page.evaluate("window.__spoken")


def toast_text(page):
    return page.evaluate("()=>{const t=document.getElementById('toast');return t&&t.classList.contains('show')?t.textContent:''}")


def notice_text(page):
    """기기 음성 안내는 토스트 대신 카드 안(.app-note)에 남는다 — 보기 버튼을 가리지 않게(2026-12-09 B-3)."""
    return page.evaluate("()=>{const n=document.querySelector('.app-note .an-t');return n?n.textContent:''}")


def voice_notice(page):
    return notice_text(page) or toast_text(page)


def say(page, lang):
    sel = '#vwSayFront button[data-say="word"][data-lang="%s"]' % lang
    page.eval_on_selector(sel, "el=>el.scrollIntoView({block:'center',behavior:'instant'})")
    page.wait_for_timeout(60)
    page.click(sel)
    page.wait_for_timeout(120)


# ---------------------------------------------------------------- 순위 검사(단위)
def load_rank_source():
    html = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
    i = html.find(BEGIN)
    j = html.find(END)
    if i < 0 or j < 0 or j <= i:
        fail("index.html에서 voice-rank 표시를 찾지 못했다 (%s … %s)" % (BEGIN, END))
        return None
    return html[i + len(BEGIN):j].strip()


def pick(page, src, voices, tag):
    return page.evaluate("""([src, voices, tag]) => {
      const factory = new Function("vwVoices", src + "; return vwPickVoice;");
      const f = factory(function () { return voices; });
      const r = f(tag);
      return { name: r.voice ? r.voice.name : null, exact: r.exact };
    }""", [src, voices, tag])


def expect(p, got, name, tag="", note=""):
    label = "[%s] %s%s" % (tag or "unit", name, (" · " + note) if note else "")
    if got["name"] != name:
        fail("%s → %r (기대 %r)" % (label, got["name"], name))
    else:
        ok("%s → %s" % (label, got["name"]))


def expect_exact(p, got, want, tag="", name=""):
    label = "[%s] exact=%s" % (tag or "unit", want)
    if bool(got["exact"]) != want:
        fail("%s (voice %r)" % (label, got["name"]))
    else:
        ok("%s (%s)" % (label, got["name"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="/workspace/downloads")
    args = ap.parse_args()
    shots = os.path.abspath(args.shots)
    os.makedirs(shots, exist_ok=True)

    src = load_rank_source()
    if not src:
        print("\n%d checks · %d failed" % (len(FAILS), len(FAILS)))
        sys.exit(1)

    srv = Server()
    base = srv.base

    with sync_playwright() as pw:
        browser = pw.chromium.launch()

        # ============ 1. 순위: 맥 음성 목록 ============
        page = browser.new_page()
        page.goto("about:blank")
        tag = "mac"
        expect(page, pick(page, src, MAC_ALL, "en-US"), "Ava (Premium)", tag, "Premium > Siri/Enhanced/Samantha")
        expect(page, pick(page, src, MAC_ALL, "en-GB"), "Serena (Premium)", tag, "영국식 Premium")
        expect(page, pick(page, src, MAC_ALL, "de-DE"), "Anna (Premium)", tag, "Google Deutsch보다 Premium")
        expect_exact(page, pick(page, src, MAC_ALL, "de-DE"), True, tag)
        expect(page, pick(page, src, MAC_NO_PREMIUM, "en-US"), "Siri", tag, "Premium 없음 → Siri")
        expect(page, pick(page, src, MAC_ENHANCED, "en-US"), "Samantha (Enhanced)", tag, "Siri 없음 → Enhanced")
        expect(page, pick(page, src, MAC_STANDARD, "en-US"), "Samantha", tag, "Enhanced 없음 → 기본 음성(장난 음성 아님)")
        expect(page, pick(page, src, MAC_JUNK_ONLY, "en-US"), "Eddy (English (US))", tag, "장난 음성만 있으면 그래도 하나")
        got = pick(page, src, [V("Anna", "de-DE"), V("Anna (Enhanced)", "de-DE"), V("Google Deutsch", "de-DE", local=False)], "de-DE")
        expect(page, got, "Anna (Enhanced)", tag, "Enhanced > Google")
        page.close()

        # ============ 2. 순위: 안드로이드/크롬 음성 목록 ============
        page = browser.new_page()
        page.goto("about:blank")
        tag = "android"
        expect(page, pick(page, src, ANDROID_ALL, "de-DE"), "Google Deutsch", tag, "일반 de-DE·Samsung보다 Google")
        expect(page, pick(page, src, ANDROID_ALL, "en-US"), "Google US English", tag)
        expect(page, pick(page, src, ANDROID_ALL, "en-GB"), "Google UK English Female", tag)
        expect(page, pick(page, src, ANDROID_ALL, "de-AT"), "Google Deutsch", tag, "de-AT 요청 → 같은 언어권 de-DE 음성")
        page.close()

        # ============ 3. 미국식/영국식이 섞이지 않는다 ============
        page = browser.new_page()
        page.goto("about:blank")
        tag = "accent"
        got = pick(page, src, ONLY_US, "en-GB")
        expect(page, got, None, tag, "en-GB 음성 없음 → 다른 영어 음성으로 대신 읽지 않음")
        expect_exact(page, got, False, tag)
        got = pick(page, src, EN_AU_ONLY, "en-US")
        expect(page, got, None, tag, "en-US 음성 없음 · en-AU로 대신 읽지 않음")
        expect(page, pick(page, src, EN_AU_ONLY, "en-GB"), "Google UK English Female", tag)
        page.close()

        # ============ 4. 독일어: 같은 언어권(near) 대체 ============
        page = browser.new_page()
        page.goto("about:blank")
        tag = "near"
        got = pick(page, src, ONLY_DE_AT, "de-DE")
        expect(page, got, "Google Deutsch (Österreich)", tag, "de-AT로 읽되 exact=false")
        expect_exact(page, got, False, tag)
        got = pick(page, src, [V("English (United States)", "en-US"), V("Google US English", "en", local=False)], "en-US")
        expect(page, got, "English (United States)", tag, "lang이 en인 Google보다 lang이 en-US인 음성 먼저")
        expect_exact(page, got, True, tag)
        page.close()

        # ============ 5. 실제 화면: 맥 목록으로 카드 발음 ============
        tag = "ui-mac"
        ctx = new_ctx(browser, MAC_ALL, store([("word-pick-en", "biz", "en", "alignment", "정렬, 합의")]))
        page = ctx.new_page()
        watch_console(page, tag)
        open_words(page, base)
        if page.inner_text("#vwWord").strip() != "alignment":
            fail("[%s] 카드가 alignment가 아니다: %r" % (tag, page.inner_text("#vwWord")))
        page.evaluate("window.__spoken.length = 0")
        say(page, "en-US")
        s = spoken(page)
        if not s or s[-1]["voice"] != "Ava (Premium)" or s[-1]["lang"] != "en-US":
            fail("[%s] 미국식 버튼 → %r (기대 Ava (Premium) / en-US)" % (tag, s[-1] if s else None))
        else:
            ok("[%s] 미국식 버튼 → %s · %s" % (tag, s[-1]["voice"], s[-1]["lang"]))
        say(page, "en-GB")
        s = spoken(page)
        if not s or s[-1]["voice"] != "Serena (Premium)" or s[-1]["lang"] != "en-GB":
            fail("[%s] 영국식 버튼 → %r (기대 Serena (Premium) / en-GB)" % (tag, s[-1] if s else None))
        else:
            ok("[%s] 영국식 버튼 → %s · %s" % (tag, s[-1]["voice"], s[-1]["lang"]))
        if page.evaluate("()=>{const d=document.getElementById('toast');return !!(d&&d.classList.contains('show')&&d.textContent)}") or notice_text(page):
            fail("[%s] 음성이 다 있는데 경고 안내가 떴다: %r" % (tag, toast_text(page) or notice_text(page)))
        else:
            ok("[%s] 경고 안내 없음" % tag)
        sw = page.evaluate("document.documentElement.scrollWidth")
        iw = page.evaluate("window.innerWidth")
        (ok if sw <= iw + 1 else fail)("[%s] 가로 넘침 없음 (%d ≤ %d)" % (tag, sw, iw))
        page.screenshot(path=os.path.join(shots, "voice-pick-mac.png"), full_page=False)
        ctx.close()

        # ============ 6. 실제 화면: 안드로이드 목록으로 독일어 카드 발음 ============
        tag = "ui-android"
        ctx = new_ctx(browser, ANDROID_ALL, store([("word-pick-de", "conv-de", "de", "der Termin", "약속, 일정")]))
        page = ctx.new_page()
        watch_console(page, tag)
        open_words(page, base)
        if page.inner_text("#vwWord").strip() != "der Termin":
            fail("[%s] 카드가 der Termin이 아니다: %r" % (tag, page.inner_text("#vwWord")))
        page.evaluate("window.__spoken.length = 0")
        say(page, "de-DE")
        s = spoken(page)
        if not s or s[-1]["voice"] != "Google Deutsch" or s[-1]["lang"] != "de-DE":
            fail("[%s] 독일어 버튼 → %r (기대 Google Deutsch / de-DE)" % (tag, s[-1] if s else None))
        else:
            ok("[%s] 독일어 버튼 → %s · %s" % (tag, s[-1]["voice"], s[-1]["lang"]))
        ctx.close()

        # ============ 7. 실제 화면: en-GB 음성이 없을 때 ============
        tag = "ui-no-gb"
        ctx = new_ctx(browser, ONLY_US, store([("word-pick-us", "biz", "en", "alignment", "정렬, 합의")]))
        page = ctx.new_page()
        watch_console(page, tag)
        open_words(page, base)
        page.evaluate("window.__spoken.length = 0")
        say(page, "en-GB")
        s = spoken(page)
        if not s or s[-1]["lang"] != "en-GB" or s[-1]["voice"] is not None:
            fail("[%s] en-GB 음성 없음 → 기본 음성으로 읽어야 한다: %r" % (tag, s[-1] if s else None))
        else:
            ok("[%s] en-GB 전용 음성 없음 → 기본 음성(en-GB)으로 읽음" % tag)
        t = voice_notice(page)
        if "영국식(en-GB) 전용 음성이 없어요" not in t:
            fail("[%s] 전용 음성 없음 안내가 없다: %r" % (tag, t))
        else:
            ok("[%s] '전용 음성 없음' 안내 표시" % tag)
        ctx.close()

        # ============ 8. 실제 화면: de-AT로 대신 읽을 때 ============
        tag = "ui-near-de"
        ctx = new_ctx(browser, ONLY_DE_AT, store([("word-pick-de2", "conv-de", "de", "der Termin", "약속, 일정")]))
        page = ctx.new_page()
        watch_console(page, tag)
        open_words(page, base)
        page.evaluate("window.__spoken.length = 0")
        say(page, "de-DE")
        s = spoken(page)
        if not s or s[-1]["voice"] != "Google Deutsch (Österreich)" or s[-1]["lang"] != "de-AT":
            fail("[%s] de-DE 없음 → de-AT 음성으로 읽어야 한다: %r" % (tag, s[-1] if s else None))
        else:
            ok("[%s] de-DE 없음 → %s · %s" % (tag, s[-1]["voice"], s[-1]["lang"]))
        t = voice_notice(page)
        if "독일어 음성이 없어 de-AT 음성으로 읽어요" not in t:
            fail("[%s] 대체 음성 안내가 없다: %r" % (tag, t))
        else:
            ok("[%s] 'de-AT 음성으로 읽어요' 안내 표시" % tag)
        ctx.close()

        browser.close()

    srv.stop()
    print("\n%s" % ("ALL PASS" if not FAILS else "%d FAIL" % len(FAILS)))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
