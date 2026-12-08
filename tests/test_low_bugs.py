#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_low_bugs.py — 2026-12-09 하(Low) 버그 회귀 검증

확인하는 것
  B-4  복습 > 단어 진행 표시의 분모가 줄지 않는다
       · 6개 한 판: '1 / 6 → 2 / 6 → … → 6 / 6 → 완료' 로만 간다(1 / 5, 1 / 4 … 없음)
       · '모름'으로 다시 넣은 단어가 남아 있으면 '다시 N개'로 알려 주고 분모는 그대로 6
       · 완료 화면은 실제로 본 단어 수(6)를 말한다(재출제를 더해 7개라고 하지 않음)
       · 좁은 화면(360·390)에서 가로 넘침 없음 · 콘솔 오류 0
  B-5  (Phase 2에서 고친 g4-1) 대화형 문제 회귀 없음 — 프롬프트·완성 문장 일치, 이중 공백 0
  C-1  팩 부제의 출처 표기 = 실제 카드 구성(채널)과 일치
  C-2  경미 콘텐츠: pack-biz-8 '이번 주 안으로', pack-ai-42 '생명을 불어넣습니다'

Usage:
  python3 tests/test_low_bugs.py [--shots DIR]
"""
import argparse, functools, http.server, json, os, re, socket, sys, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIBS = "/workspace/work/_browser_libs/usr/lib/x86_64-linux-gnu"
if os.path.isdir(LIBS):
    os.environ["LD_LIBRARY_PATH"] = LIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

FAILS = []
CHECKS = 0
APP = "/index.html"
DAY = 24 * 3600 * 1000
N_WORDS = 6


def fail(m):
    global CHECKS
    CHECKS += 1
    FAILS.append(m)
    print("FAIL ", m)


def ok(m):
    global CHECKS
    CHECKS += 1
    print("ok   ", m)


def check(cond, good, bad):
    if cond:
        ok(good)
    else:
        fail(bad)


# ---------------------------------------------------------------- 정적 검사
def js_array(src, name):
    i = src.index("var %s = [" % name)
    j = src.index("\n  ];", i)
    return src[i + len("var %s = " % name):j + 5]


def objects(arr):
    parts = re.split(r"\n    \{", arr)[1:]
    return ["{" + p.rsplit("\n    }", 1)[0] for p in parts]


def field(obj, name):
    m = re.search(r'(?:^|[\s,{])%s: "((?:[^"\\]|\\.)*)"' % name, obj)
    if not m:
        return None
    return m.group(1).replace('\\"', '"').replace("\\n", "\n")


def options_and_answer(obj):
    m = re.search(r"options: \[(.*?)\], answer: (\d+)", obj, re.S)
    if not m:
        return None, None
    opts = [v.replace('\\"', '"') for v in re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(1))]
    return opts, int(m.group(2))


# 팩별 실제 카드 구성(채널: 카드 수) — audit-cadence/youtube.json(oEmbed 실제 채널)에서 뽑은 값
PACK_CHANNELS = {
    "biz": {"Oxford Online English": 78, "TED": 17, "English with Lucy": 5},
    "energy": {"DW Planet A": 100},
    "celeb": {"Vogue": 93, "GQ": 4, "WIRED": 3},
    "talk": {"Harvard Business Review": 30, "Oxford Online English": 26, "TED": 20,
             "Easy English": 16, "Learn English with Bob the Canadian": 8},
    "de": {"Easy German": 100},
    "travel-mom": {"Oxford Online English": 85, "Learn English with Bob the Canadian": 10,
                   "BBC Learning English": 5},
    "ai": {"TED": 90, "Harvard Business Review": 10},
}
# 부제에 줄여 쓴 이름
CHANNEL_ALIASES = {
    "Learn English with Bob the Canadian": ["Learn English with Bob the Canadian", "Bob the Canadian"],
    "Vogue": ["Vogue 73 Questions", "Vogue"],
    "Harvard Business Review": ["Harvard Business Review", "HBR"],
}


def named_channel(seg, channels):
    for ch in channels:
        for alias in CHANNEL_ALIASES.get(ch, [ch]):
            if seg.strip() == alias:
                return ch
    return None


def static_checks(html):
    # ---------- B-5: g4-1 ----------
    gs = objects(js_array(html, "STARTER_GRAMMAR"))
    g41 = [q for q in gs if field(q, "id") == "g4-1"]
    check(len(g41) == 1, "[B-5] g4-1 이 한 문제 있다", "g4-1 을 찾지 못했다")
    if g41:
        q = g41[0]
        prompt = field(q, "prompt") or ""
        full = field(q, "full") or ""
        opts, ans = options_and_answer(q)
        check("  " not in prompt, "[B-5] g4-1 프롬프트 이중 공백 없음", "이중 공백이 남아 있다: %r" % prompt)
        check(prompt.startswith("A:") and "B:" in prompt, "[B-5] g4-1 은 A/B 대화 프롬프트", prompt)
        check(opts and ans is not None and prompt.replace("____", opts[ans]) == full,
              "[B-5] g4-1 완성 문장 = 프롬프트에 정답을 채운 문장",
              "prompt+answer ≠ full: %r vs %r" % (prompt.replace("____", (opts or ["?"])[ans or 0]), full))
        check(full.startswith("A:") and "B:" in full, "[B-5] g4-1 완성 문장에 A·B 발화가 모두 있다", full)

    # ---------- C-1: 팩 부제 = 실제 채널 구성 ----------
    packs = objects(js_array(html, "CURATED_PACKS"))
    check(len(packs) == 7, "[C-1] 팩 7개를 읽었다", "팩 개수가 %d" % len(packs))
    for p in packs:
        pid = field(p, "id")
        sub = field(p, "sub") or ""
        channels = PACK_CHANNELS.get(pid)
        if not channels:
            fail("[C-1] %s: 실제 채널 구성 기준이 없다" % pid)
            continue
        parts = [s.strip() for s in sub.split("·")]
        check(parts and "100문장" in parts[-1], "[C-1] %s: 부제가 '… 100문장'으로 끝난다 — %s" % (pid, sub),
              "[C-1] %s: 부제 형식이 다르다 — %s" % (pid, sub))
        # 앞에서부터 채널 이름이 이어지는 부분만 '출처'로 보고, 주제 묶음(회의·협상·피드백 …)이 나오면 멈춘다
        named = []
        for s in parts[:-1]:
            piece = s.split("외")[0].strip()
            ch = named_channel(piece, channels)
            if not ch:
                break
            named.append(ch)
        check(named, "[C-1] %s: 부제가 출처 이름으로 시작한다 — %s" % (pid, sub),
              "[C-1] %s: 부제 앞부분이 출처가 아니다 — %s" % (pid, sub))
        # 이 팩에 없는 다른 채널 이름을 적지 않았는가
        here = set()
        for ch in channels:
            here.update(CHANNEL_ALIASES.get(ch, [ch]))
        wrong = []
        for ch in PACK_CHANNELS:
            for alias in CHANNEL_ALIASES.get(ch, [ch]):
                if alias not in here and alias in sub:
                    wrong.append(alias)
        check(not wrong, "[C-1] %s: 실제 구성에 없는 출처를 적지 않았다" % pid,
              "[C-1] %s: 실제 구성에 없는 출처 — %s" % (pid, wrong))
        # 카드 20장 이상인 큰 출처는 반드시 이름을 적는다
        big = [ch for ch, n in channels.items() if n >= 20]
        missing_big = [ch for ch in big if ch not in named]
        check(not missing_big, "[C-1] %s: 큰 출처를 모두 적었다 (%s)" % (pid, ", ".join(sorted(named))),
              "[C-1] %s: 부제에 빠진 큰 출처 — %s" % (pid, missing_big))
        missing_any = [ch for ch in channels if ch not in named]
        if missing_any:
            check("외" in sub, "[C-1] %s: 적지 않은 출처가 있어 '외'로 표시 (%s)" % (pid, ", ".join(missing_any)),
                  "[C-1] %s: %s 를 적지 않았는데 '외'도 없다 — %s" % (pid, missing_any, sub))
        else:
            ok("[C-1] %s: 출처 3~5곳을 모두 이름으로 적었다 — %s" % (pid, sub))

    # ---------- C-2: 경미 콘텐츠 ----------
    def card_block(cid, span=900):
        i = html.index('id: "%s"' % cid)
        return html[i:i + span]

    biz8 = card_block("pack-biz-8")
    check("이번 주 안으로" in biz8, "[C-2] pack-biz-8: 'by the end of the week' → '이번 주 안으로'", biz8[:220])
    check("이번 주말까지" not in biz8, "[C-2] pack-biz-8: '이번 주말까지'(주말로 오해) 없음", "")

    ai42 = card_block("pack-ai-42")
    check("생명을 불어넣습니다" in ai42, "[C-2] pack-ai-42: 'bring things to life' → '생명을 불어넣습니다'", ai42[:220])
    check("것들을 살아 있게" not in ai42, "[C-2] pack-ai-42: 어색한 '것들을 살아 있게' 없음", "")

    # ---------- B-4: 진행 표시 코드가 고정 분모를 쓴다 ----------
    check("rws.total = rws.queue.length" in html, "[B-4] 한 판 시작 때 분모(rws.total)를 고정한다",
          "rws.total 고정 코드가 없다")
    check(re.search(r"rws\.idx \+ 1\) \+ \" / \" \+ rws\.queue\.length", html) is None,
          "[B-4] 대기열 길이를 분모로 쓰던 코드가 사라졌다", "예전 진행 표시 코드가 남아 있다")


# ---------------------------------------------------------------- 브라우저 검사
class Server:
    def __init__(self):
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
        handler.log_message = lambda *a, **k: None
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        self.port = sock.getsockname()[1]
        sock.close()
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", self.port), handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    @property
    def base(self):
        return "http://127.0.0.1:%d" % self.port

    def stop(self):
        self.httpd.shutdown()


FAKE_SYNTH = """
(function () {
  var VOICES = %s;
  var fake = {
    paused:false, pending:false, speaking:false,
    getVoices: function(){ return VOICES; },
    speak: function(u){ if(u && u.onend) setTimeout(function(){try{u.onend();}catch(e){}},0); },
    cancel:function(){}, pause:function(){}, resume:function(){}, onvoiceschanged:null,
    addEventListener:function(){}, removeEventListener:function(){}, dispatchEvent:function(){return true;}
  };
  try { Object.defineProperty(window, "speechSynthesis", { configurable: true, get: function(){ return fake; } }); } catch (e) {}
  function U(text){ this.text=text; this.voice=null; this.lang=""; this.rate=1; this.pitch=1; this.volume=1; this.onend=null; this.onerror=null; this.onstart=null; }
  try { Object.defineProperty(window, "SpeechSynthesisUtterance", { configurable: true, writable: true, value: U }); } catch (e) {}
})();
"""
VOICES = [
    {"name": "Samantha", "lang": "en-US", "localService": True, "default": True},
    {"name": "Daniel", "lang": "en-GB", "localService": True, "default": False},
]


def word(wid, text, meaning, created, due):
    return {
        "id": wid, "deck": "biz", "lang": "en", "word": text, "meaning": meaning,
        "example": "", "exampleKo": "", "level": "B1", "tags": ["비즈니스"],
        "reps": 2, "interval": 3, "ef": 2.5, "lapses": 0,
        "due": due, "createdAt": created, "lastReviewed": due - DAY,
        "mastered": False, "custom": False,
    }


def build_store():
    t0 = int(time.time() * 1000) - 30 * DAY
    words = []
    for i in range(N_WORDS):
        words.append(word("word-low-%d" % (i + 1), "word%d" % (i + 1), "뜻%d" % (i + 1),
                          t0 + i * 1000, t0 + 3 * DAY))
    return {
        "cards": [], "settings": {"speed": 1, "gap": 1.5, "loop": True},
        "dailyLog": {}, "words": words, "wordLog": {},
        "wordsSeeded": True, "wordsSeedVersion": 5,
        "grammar": [], "grammarLog": {}, "grammarSeeded": True,
        "reviewDay": None, "hints": {}, "milestones": {}, "lastBackupAt": 0,
    }


def watch(page, tag):
    def on_console(m):
        if m.type != "error":
            return
        t = m.text
        if "Failed to load resource" in t or "ERR_CONNECTION" in t:
            return
        fail("[%s] console.error: %s" % (tag, t))

    page.on("console", on_console)
    page.on("pageerror", lambda e: fail("[%s] pageerror: %s" % (tag, e)))


def new_page(browser, store, w, h):
    ctx = browser.new_context(viewport={"width": w, "height": h}, is_mobile=True,
                              has_touch=True, locale="ko-KR", device_scale_factor=1)
    ctx.add_init_script(FAKE_SYNTH % json.dumps(VOICES))
    ctx.add_init_script("(function(){try{if(!localStorage.getItem('shadowAnki.v1'))"
                        "localStorage.setItem('shadowAnki.v1', %s)}catch(e){}})()"
                        % json.dumps(json.dumps(store, ensure_ascii=False)))
    page = ctx.new_page()
    watch(page, "%dx%d" % (w, h))
    return ctx, page


def open_review_words(page, base):
    page.goto(base + APP, wait_until="domcontentloaded")
    page.wait_for_timeout(800)
    page.eval_on_selector('.tab[data-tab="review"]', "e=>e.click()")
    page.wait_for_timeout(500)


def progress(page):
    el = page.query_selector("#rwMount .vw-progress span")
    return " ".join(el.inner_text().split()) if el else ""


def grade(page, which):
    page.eval_on_selector('#rwMount [data-rwgrade="%s"]' % which,
                          "e=>e.scrollIntoView({block:'center',behavior:'instant'})")
    page.wait_for_timeout(60)
    page.click('#rwMount [data-rwgrade="%s"]' % which)
    page.wait_for_timeout(220)


def no_overflow(page, tag, where):
    sw = page.evaluate("document.documentElement.scrollWidth")
    iw = page.evaluate("window.innerWidth")
    check(sw <= iw + 1, "[%s] 가로 넘침 없음 · %s (%d ≤ %d)" % (tag, where, sw, iw),
          "[%s] 가로 넘침 · %s: %d > %d" % (tag, where, sw, iw))


def run_b4(browser, base, shots):
    # 1) 정답(앎)만 고르는 한 판 — 분모 6 고정
    store = build_store()
    ctx, page = new_page(browser, store, 390, 844)
    open_review_words(page, base)

    first = progress(page)
    check(first == "1 / %d" % N_WORDS, "[B-4] 첫 카드 진행 표시 '1 / %d'" % N_WORDS, "첫 표시가 %r" % first)

    seq = []
    for i in range(N_WORDS):
        grade(page, "good")
        seq.append(progress(page))
    want = ["%d / %d" % (i + 2, N_WORDS) for i in range(N_WORDS - 1)]
    check(seq[:-1] == want, "[B-4] 진행: 1/6 → 2/6 → … → 6/6 (분모 고정) — %s" % seq,
          "[B-4] 진행 표시가 어긋난다: %s (기대 %s)" % (seq, want + ["완료"]))
    check(not any(re.match(r"^\d+ / [1-5]$", s) for s in seq if s),
          "[B-4] 분모가 줄어드는 표시(1/5, 1/4 …)가 없다", "줄어드는 분모: %s" % seq)

    title = page.inner_text("#rwMount .rv-done-title") if page.query_selector("#rwMount .rv-done-title") else ""
    check("단어 %d개 복습 완료" % N_WORDS in title, "[B-4] 완료 화면: '단어 %d개 복습 완료'" % N_WORDS,
          "완료 문구가 %r" % title)
    no_overflow(page, "390", "복습>단어 완료")
    if shots:
        page.screenshot(path=os.path.join(shots, "low-b4-words-progress.png"))
    ctx.close()

    # 2) 첫 단어를 '모름'으로 — 분모는 그대로, '다시 N개' 표시
    store2 = build_store()
    ctx, page = new_page(browser, store2, 390, 844)
    open_review_words(page, base)
    grade(page, "hard")
    pr = progress(page)
    check(pr.startswith("2 / %d" % N_WORDS), "[B-4] '모름' 뒤에도 분모 6 고정 — %r" % pr, "'모름' 뒤 표시 %r" % pr)
    check("다시 1개" in pr, "[B-4] '모름' 재출제를 '다시 1개'로 알려 준다 — %r" % pr, "'다시 N개' 표시 없음: %r" % pr)
    if shots:
        page.screenshot(path=os.path.join(shots, "low-b4-words-redo.png"))

    seen = [pr]
    done = False
    for _ in range(N_WORDS + 4):
        if page.query_selector("#rwMount .rv-done-card"):
            done = True
            break
        grade(page, "good")
        if progress(page):
            seen.append(progress(page))
    if not done:
        done = bool(page.query_selector("#rwMount .rv-done-card"))
    check(done, "[B-4] 재출제를 한 번 더 본 뒤 한 판이 끝난다", "한 판이 끝나지 않는다: %s" % seen)
    title = page.inner_text("#rwMount .rv-done-title") if page.query_selector("#rwMount .rv-done-title") else ""
    check("단어 %d개 복습 완료" % N_WORDS in title,
          "[B-4] 재출제가 있어도 완료 문구는 실제 단어 수(%d개)" % N_WORDS, "완료 문구가 %r" % title)
    check(all(s.split(" / ")[1].split()[0] == str(N_WORDS) for s in seen if " / " in s),
          "[B-4] 재출제 중에도 분모는 6 — %s" % seen, "분모가 바뀐다: %s" % seen)
    ctx.close()

    # 3) 좁은 화면 360 — 카드·진행 표시 넘침 없음
    store3 = build_store()
    ctx, page = new_page(browser, store3, 360, 780)
    open_review_words(page, base)
    no_overflow(page, "360", "복습>단어 카드")
    grade(page, "hard")
    no_overflow(page, "360", "복습>단어 '모름' 뒤")
    ctx.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="")
    args = ap.parse_args()
    shots = os.path.abspath(args.shots) if args.shots else ""
    if shots:
        os.makedirs(shots, exist_ok=True)

    html = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
    static_checks(html)

    srv = Server()
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            run_b4(browser, srv.base, shots)
            browser.close()
    finally:
        srv.stop()

    print("\n%d checks · %d failed" % (CHECKS, len(FAILS)))
    print("ALL PASS" if not FAILS else "%d FAIL" % len(FAILS))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
