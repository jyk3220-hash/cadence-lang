#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_grammar_session_flow.py — 2026-12-09 중(Medium) 버그 3건 회귀 검증 (Playwright)

확인하는 것
  B-1  유닛 한 판은 마지막 문제 다음에 1번으로 돌아가지 않고 완료 요약 화면을 보여 준다
       · 유닛 미리보기의 '이 유닛 N문제 풀기' 경로와 유닛 타일 경로 둘 다
       · 오답을 골라도 분모(문제 수)가 늘지 않는다(2 / 6 이 되지 않는다)
       · 완료 요약의 정답 수·정답률·틀린 문제 수가 실제로 고른 결과와 같다
       · '틀린 문제만 다시 풀기'는 틀린 개수만큼, '다음 유닛'은 다음 유닛으로,
         '이 유닛 처음부터'는 같은 문제 수로 다시 시작한다
  B-2  문법 머리말 '학습한 문제 N' 과 유닛 미리보기의 '푼 문제 N' 이 오답 뒤에도 같은 값을 가리킨다
  B-3  기기 음성 안내는 토스트가 아니라 카드 안 인라인(.app-note)으로 뜨고,
       보기(정답 선택지)를 가리지 않으며, 닫을 수 있고, 보기 입력을 막지 않는다
  전역 390×844 콘솔 오류 0 · pageerror 0

Usage:
  python3 tests/test_grammar_session_flow.py [--shots DIR]
"""
import argparse, functools, http.server, json, os, re, socket, sys, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIBS = "/workspace/work/_browser_libs/usr/lib/x86_64-linux-gnu"
if os.path.isdir(LIBS):
    os.environ["LD_LIBRARY_PATH"] = LIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

from playwright.sync_api import sync_playwright

FAILS = []
CHECKS = 0
UNIT = "u27"          # 5문항 유닛(가주어·진주어·가목적어)
NEXT_UNIT_N = "28"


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
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    @property
    def base(self):
        return "http://127.0.0.1:%d" % self.port

    def stop(self):
        self.httpd.shutdown()


# en-US 음성이 없는 기기: 미국식 버튼/자동 발음이 '전용 음성 없음' 안내를 띄우는 조건
FAKE_SYNTH = """
(function () {
  var VOICES = %s;
  window.__spoken = [];
  var fake = {
    paused:false, pending:false, speaking:false,
    getVoices: function(){ return VOICES; },
    speak: function(u){ window.__spoken.push({text:String(u.text||"")}); if(u.onend) setTimeout(function(){try{u.onend();}catch(e){}},0); },
    cancel:function(){}, pause:function(){}, resume:function(){}, onvoiceschanged:null,
    addEventListener:function(){}, removeEventListener:function(){}, dispatchEvent:function(){return true;}
  };
  try { Object.defineProperty(window, "speechSynthesis", { configurable: true, get: function(){ return fake; } }); } catch (e) {}
  function U(text){ this.text=text; this.voice=null; this.lang=""; this.rate=1; this.pitch=1; this.volume=1; this.onend=null; this.onerror=null; this.onstart=null; }
  try { Object.defineProperty(window, "SpeechSynthesisUtterance", { configurable: true, writable: true, value: U }); } catch (e) {}
})();
"""

EN_GB_ONLY = [
    {"name": "Daniel", "lang": "en-GB", "localService": True, "default": False},
    {"name": "Kate (Enhanced)", "lang": "en-GB", "localService": True, "default": False},
]


def new_page(browser, voices=None, w=390, h=844):
    ctx = browser.new_context(viewport={"width": w, "height": h}, is_mobile=True,
                              has_touch=True, locale="ko-KR", device_scale_factor=1)
    if voices is not None:
        ctx.add_init_script(FAKE_SYNTH % json.dumps(voices))
    page = ctx.new_page()
    watch(page, "%dx%d" % (w, h))
    page.goto(SRV.base + "/index.html", wait_until="domcontentloaded")
    page.wait_for_timeout(800)
    return ctx, page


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


def open_grammar(page):
    page.evaluate("()=>document.querySelector('.tab[data-tab=\"grammar\"]').click()")
    page.wait_for_timeout(350)


def open_picker(page):
    if not page.eval_on_selector("#grUnitPicker", "e=>e.open"):
        page.click("#grUnitPicker summary")
        page.wait_for_timeout(200)


def open_unit_list(page):
    open_picker(page)
    if page.query_selector('[data-listtoggle="grUnitListBody"]'):
        expanded = page.eval_on_selector('[data-listtoggle="grUnitListBody"]', "e=>e.getAttribute('aria-expanded')")
        if expanded != "true":
            page.click('[data-listtoggle="grUnitListBody"]')
            page.wait_for_timeout(200)


def progress(page):
    el = page.query_selector("#grMount .vw-progress")
    if not el:
        return None
    return " | ".join(" ".join(line.split()) for line in el.inner_text().splitlines() if line.strip())


def card_unit(page):
    p = progress(page)
    return p.split("|")[1].strip() if p and "|" in p else ""


def answer(page, pick=0, wait=140):
    page.click('#grMount .gr-opt[data-gpick="%d"]' % pick)
    page.wait_for_timeout(wait)
    res = page.inner_text("#grMount .gr-result") if page.query_selector("#grMount .gr-result") else ""
    return "⭕" in res


def next_q(page):
    page.click('#grMount [data-gnav="1"]')
    page.wait_for_timeout(220)


def done_card(page):
    return page.query_selector("#grMount .gr-done-card")


def summary(page):
    el = page.query_selector("#grMount .rv-done-sub")
    return el.inner_text() if el else ""


def parse_summary(txt):
    m = re.search(r"(\d+)문제 중 정답 (\d+)개 · 정답률 (\d+)%", txt)
    wrong = re.search(r"틀린 문제 (\d+)개", txt)
    skipped = re.search(r"안 푼 문제 (\d+)개", txt)
    if not m:
        return None
    return {
        "total": int(m.group(1)), "ok": int(m.group(2)), "pct": int(m.group(3)),
        "wrong": int(wrong.group(1)) if wrong else 0,
        "skipped": int(skipped.group(1)) if skipped else 0,
    }


def run_pass(page, picks=None):
    """지금 카드의 한 판을 끝까지 푼다. picks=고를 보기 번호(없으면 0). (진행 목록, 정답 수, 오답 수) 반환"""
    seen, right, wrong = [], 0, 0
    for i in range(60):
        if done_card(page):
            break
        p = progress(page)
        if not p:
            break
        seen.append(p)
        if answer(page, picks[i] if picks and i < len(picks) else 0):
            right += 1
        else:
            wrong += 1
        next_q(page)
    return seen, right, wrong


def start_unit_view(page, uid):
    open_picker(page)
    page.click('[data-gunit="%s"]' % uid)
    page.wait_for_timeout(250)
    open_unit_list(page)
    page.click('#grUnitList [data-gopen="%s"]' % uid)
    page.wait_for_timeout(350)


def local_grammar(page):
    raw = page.evaluate("()=>localStorage.getItem('shadowAnki.v1')")
    if not raw:
        return {}
    st = json.loads(raw)
    return {q["id"]: q for q in st.get("grammar", [])}


# ------------------------------------------------------------------ B-1
def test_unit_preview_pass(page):
    open_grammar(page)
    start_unit_view(page, UNIT)
    label = page.inner_text("#grUnitStart").strip()
    check(label.endswith("문제 풀기") and "5" in label, "[B-1] 유닛 미리보기 시작 버튼 문구", label)
    page.click("#grUnitStart")
    page.wait_for_timeout(400)

    seen = []
    right, wrong = 0, 0
    for i in range(12):
        if done_card(page):
            break
        seen.append(progress(page))
        if answer(page, i % 4):
            right += 1
        else:
            wrong += 1
        next_q(page)

    nums = []
    for s in seen:
        m = re.match(r"(\d+) / (\d+)", s or "")
        nums.append((int(m.group(1)), int(m.group(2))) if m else None)
    check(len(nums) == 5 and all(n == (i + 1, 5) for i, n in enumerate(nums)),
          "[B-1] 5문제 진행 1/5 → 5/5 · 분모 고정", str(seen))
    check(not any((n and n[1] != 5) for n in nums), "[B-1] 오답을 골라도 문제 수가 늘지 않는다", str(seen))
    check(bool(done_card(page)), "[B-1] 마지막 문제 뒤 완료 요약 화면", progress(page) or "(카드 없음)")
    check("1 / 5" not in (progress(page) or ""), "[B-1] 5/5 뒤에 1/5 로 되돌아가지 않는다", str(progress(page)))

    s = parse_summary(summary(page))
    check(s is not None, "[B-1] 완료 요약에 'N문제 중 정답 N개 · 정답률 N%'", summary(page))
    if s:
        check(s["total"] == 5, "[B-1] 요약 총 문제 수 5", str(s))
        check(s["ok"] == right and s["pct"] == round(right / 5 * 100),
              "[B-1] 요약 정답·정답률이 실제 결과와 같다", "%s (실제 정답 %d)" % (s, right))
        check(s["wrong"] == wrong, "[B-1] 요약 틀린 문제 수가 실제와 같다", "%s (실제 오답 %d)" % (s, wrong))
        rows = page.eval_on_selector_all("#grMount .gr-done-item", "els=>els.length")
        check(rows == wrong, "[B-1] 틀린 문제 목록 줄 수 = 틀린 개수", "%d줄 / 오답 %d" % (rows, wrong))

    btns = [t.strip() for t in page.eval_on_selector_all("#grMount button", "els=>els.map(e=>e.textContent)")]
    if wrong:
        check(any(t.startswith("틀린 문제만 다시 풀기") for t in btns), "[B-1] '틀린 문제만 다시 풀기' 버튼", str(btns))
    check(any("다음 유닛" in t for t in btns), "[B-1] '다음 유닛' 버튼", str(btns))
    check(any("처음부터" in t for t in btns) and any("문법 목록으로" in t for t in btns),
          "[B-1] '이 유닛 처음부터' · '문법 목록으로' 버튼", str(btns))
    return right, wrong


def test_tile_pass(browser, shots):
    ctx, page = new_page(browser)
    open_grammar(page)
    open_picker(page)
    page.click('[data-gunit="%s"]' % UNIT)
    page.wait_for_timeout(250)
    seen, right, wrong = run_pass(page, picks=[1, 2, 3, 0, 1])
    check(bool(done_card(page)), "[B-2a] 유닛 타일로 푼 한 판도 완료 요약으로 끝난다", str(seen[-2:]))
    check(all(s.split(" / ")[1].split()[0] == "5" for s in seen), "[B-2a] 타일 경로도 분모 5 고정", str(seen))
    page.screenshot(path=os.path.join(shots, "grammar-pass-done-m390.png"), full_page=False)
    ctx.close()


def test_completion_buttons(browser):
    ctx, page = new_page(browser)
    open_grammar(page)
    start_unit_view(page, UNIT)
    page.click("#grUnitStart")
    page.wait_for_timeout(350)
    # 일부러 1번 보기만 계속 골라 오답을 섞는다
    seen, right, wrong = run_pass(page, picks=[0, 0, 0, 0, 0])
    if not wrong:
        ok("[B-1] 이 판은 모두 정답 — 다시 풀기 버튼 검사는 건너뜀")
    else:
        page.click('#grMount [data-gretry="1"]')
        page.wait_for_timeout(350)
        p = progress(page)
        m = re.match(r"1 / (\d+)", p or "")
        check(m is not None and int(m.group(1)) == wrong,
              "[B-1] '틀린 문제만 다시 풀기'는 틀린 개수만 다시 시작", "%s (틀린 %d)" % (p, wrong))
        seen2, right2, wrong2 = run_pass(page, picks=[0])
        check(bool(done_card(page)), "[B-1] 다시 푼 판도 완료 요약으로 끝난다", str(seen2))

    # 다음 유닛
    nxt = page.query_selector('#grMount [data-gnextunit]')
    if nxt:
        page.click('#grMount [data-gnextunit]')
        page.wait_for_timeout(400)
        check(NEXT_UNIT_N in card_unit(page), "[B-1] '다음 유닛'이 28번 유닛으로 넘어간다", card_unit(page))
        check(not done_card(page), "[B-1] 다음 유닛은 새 판으로 시작한다", card_unit(page))
        seen3, _, _ = run_pass(page, picks=[0])
        if done_card(page):
            rst = page.query_selector('#grMount [data-grestart]')
            if rst:
                page.click('#grMount [data-grestart]')
                page.wait_for_timeout(350)
                p = progress(page)
                m = re.match(r"1 / (\d+)", p or "")
                check(m is not None and int(m.group(1)) == len(seen3),
                      "[B-1] '처음부터'는 같은 문제 수로 다시 시작", "%s (직전 %d문제)" % (p, len(seen3)))
                run_pass(page, picks=[0])
                # 문법 목록으로
                if done_card(page):
                    page.click('#grMount [data-gcloseunit]')
                    page.wait_for_timeout(400)
                    check(not done_card(page), "[B-1] '문법 목록으로'는 완료 화면을 닫는다", "")
                    check(page.query_selector("#grMount .gr-card, #grMount .gr-empty") is not None,
                          "[B-1] '문법 목록으로' 뒤 일반 카드가 보인다", "")
                else:
                    fail("[B-1] '처음부터' 판이 완료 화면으로 끝나지 않았다")
    ctx.close()


# ------------------------------------------------------------------ B-2
def test_counter_match(browser):
    ctx, page = new_page(browser)
    open_grammar(page)
    open_picker(page)
    page.click('[data-gunit="%s"]' % UNIT)
    page.wait_for_timeout(250)

    wrong_made = False
    for i in range(8):
        correct = answer(page, i % 4)
        if not correct:
            wrong_made = True
            break
        page.click('#grMount [data-gnav="0"]')   # 이 문제 다시 풀기 → 보기가 새로 섞인다
        page.wait_for_timeout(200)
    check(wrong_made, "[B-2] 오답을 하나 만들었다", "8번 안에 오답을 못 만듦")

    head = int(page.inner_text("#grDue"))
    total = int(page.inner_text("#grTotal"))
    check(head == 1 and total == 5, "[B-2] 머리말 '학습한 문제 1 / 5'", "%d / %d" % (head, total))

    open_unit_list(page)
    page.click('#grUnitList [data-gopen="%s"]' % UNIT)
    page.wait_for_timeout(350)
    stat = page.inner_text("#grUnitStat")
    m = re.search(r"푼 문제 (\d+)/(\d+) · 틀린 문제 (\d+)", stat)
    check(m is not None and int(m.group(1)) == head,
          "[B-2] 미리보기 '푼 문제'와 머리말 '학습한 문제'가 같다(오답도 푼 문제)", stat)
    check(m is not None and int(m.group(3)) >= 1, "[B-2] '틀린 문제 1' 이상이 함께 보인다", stat)

    g = local_grammar(page)
    q = g.get("g27-1") or {}
    check(q.get("reps") == 0 and (q.get("lastReviewed") or 0) > 0,
          "[B-2] 오답은 reps 0 · lastReviewed 기록(학습으로 집계되는 근거)", json.dumps({k: q.get(k) for k in ("reps", "lastReviewed")}))
    ctx.close()


# ------------------------------------------------------------------ B-3
def test_voice_notice_inline(browser, shots):
    ctx, page = new_page(browser, voices=EN_GB_ONLY)
    open_grammar(page)
    page.click('#grMount .gr-opt[data-gpick="0"]')
    page.wait_for_timeout(1600)      # 음성 목록 대기(1.2s) 뒤 안내가 뜬다

    note = page.query_selector("#grMount .gr-card .app-note")
    check(note is not None, "[B-3] 기기 음성 안내가 카드 안 인라인(.app-note)으로 뜬다",
          "안내 없음")
    toast = page.eval_on_selector("#toast", "e=>e.classList.contains('show') && e.textContent")
    check(not toast, "[B-3] 같은 안내가 토스트로 뜨지 않는다", str(toast))
    if note:
        nb = note.bounding_box()
        boxes = page.eval_on_selector_all(
            "#grMount .gr-opt",
            "els=>els.map(e=>{const r=e.getBoundingClientRect();return {t:r.top,b:r.bottom};})")
        overlap = [b for b in boxes if nb and not (nb["y"] + nb["height"] <= b["t"] or nb["y"] >= b["b"])]
        check(not overlap, "[B-3] 안내가 보기 A~D를 덮지 않는다",
              "note %.0f~%.0f / 보기 %s" % (nb["y"], nb["y"] + nb["height"], boxes))
        check(nb is None or nb["y"] + nb["height"] <= (boxes[0]["t"] if boxes else 1e9) + 1,
              "[B-3] 안내는 보기 위(카드 위쪽)에 있다", "")
        page.screenshot(path=os.path.join(shots, "gr-voice-note-m390.png"), full_page=False)
        # 닫기
        page.click("#grMount .app-note .an-x")
        page.wait_for_timeout(200)
        check(page.query_selector("#grMount .app-note") is None, "[B-3] 안내를 닫을 수 있다", "")
        # 보기 입력이 그대로 동작한다(안내가 터치를 가로채지 않는다)
        page.click('#grMount [data-gnav="0"]')
        page.wait_for_timeout(250)
        page.click('#grMount .gr-opt[data-gpick="2"]')
        page.wait_for_timeout(200)
        check(page.query_selector("#grMount .gr-explain:not([hidden])") is not None,
              "[B-3] 안내가 떠 있던 카드에서도 보기를 고를 수 있다", "")
    ctx.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="/workspace/downloads")
    args = ap.parse_args()
    shots = os.path.abspath(args.shots)
    os.makedirs(shots, exist_ok=True)

    global SRV
    SRV = Server()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()

        ctx, page = new_page(browser)
        right, wrong = test_unit_preview_pass(page)
        sw = page.evaluate("()=>Math.max(document.documentElement.scrollWidth, document.body.scrollWidth)")
        iw = page.evaluate("()=>window.innerWidth")
        check(sw <= iw + 1, "[over] 가로 넘침 0", "%d > %d" % (sw, iw))
        page.screenshot(path=os.path.join(shots, "grammar-unit-done-m390.png"), full_page=False)
        ctx.close()

        test_tile_pass(browser, shots)
        test_completion_buttons(browser)
        test_counter_match(browser)
        test_voice_notice_inline(browser, shots)
        browser.close()

    SRV.stop()
    print("\n%d checks · %d failed" % (CHECKS, len(FAILS)))
    print("ALL PASS" if not FAILS else "%d FAIL" % len(FAILS))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
