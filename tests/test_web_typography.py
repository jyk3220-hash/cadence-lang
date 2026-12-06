#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_web_typography.py — Cadence Lang 데스크톱 웹 글씨 크기·가독성 검증 (Playwright)

확인하는 것
  D-1  1280×800 본문·버튼·탭·보기 글씨가 데스크톱 기준(본문 16px, 버튼 15px, 탭 16px) 이상
  D-2  1280×800 화면에 보이는 모든 글자가 12.5px 이상 (아주 작은 글씨 없음)
  D-3  단어 예문·해석, 문법 해설, 쉐도잉 해석이 15.5~17px (모바일 19~20px와 균형)
  D-4  단어 표제어·문법 문제 문장은 예전 크기 그대로 (사용자 요청: "충분한데")
  D-5  1280×800 주요 텍스트 줄간격 1.5~1.7
  D-6  1280×800 모든 탭·상태에서 가로 넘침 0 · 콘솔 오류 0
  M-1  390×844 / 360×640 은 글씨 크기·줄간격이 기준값(tests/mobile_typography_baseline.json)과
       완전히 동일 — 모바일은 이번 변경에서 손대지 않았다
  M-2  모바일 가로 넘침 0 · 콘솔 오류 0

Usage:
  python3 tests/test_web_typography.py [--shots DIR]
  python3 tests/test_web_typography.py --write-baseline   # 모바일 기준값을 다시 기록(원본 파일로 실행)
"""
import argparse, functools, http.server, json, os, socket, sys, threading
from datetime import datetime, timedelta, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.environ.get("CADENCE_APP_ROOT") or BASE_DIR   # 기준값 기록 때 원본 파일을 가리킬 수 있게
LIBS = "/workspace/work/_browser_libs/usr/lib/x86_64-linux-gnu"
if os.path.isdir(LIBS):
    os.environ["LD_LIBRARY_PATH"] = LIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

from playwright.sync_api import sync_playwright

FAILS = []
CHECKS = [0]
KST = timezone(timedelta(hours=9))
TODAY = datetime.now(KST).strftime("%Y-%m-%d")
BASELINE = os.path.join(BASE_DIR, "tests", "mobile_typography_baseline.json")

CARD = {
    "id": "c-ux-1", "videoId": "iG9CE55wbtY", "start": 12.5, "end": 18.2,
    "sentence": "Could you walk me through the numbers one more time?",
    "meaning": "숫자를 하나씩 다시 한 번 설명해 주시겠어요?",
    "lang": "en", "title": "Meeting English", "tags": ["meeting"],
    "reps": 3, "interval": 6, "ef": 2.5, "lapses": 0, "due": 1700000000000,
    "createdAt": 1700000000000, "lastReviewed": 1700000000000,
    "sample": False, "mastered": False,
}


def store():
    return {
        "cards": [CARD],
        "settings": {"speed": 1, "gap": 1.5, "loop": True},
        "dailyLog": {},
        "words": [], "wordLog": {}, "wordsSeeded": False, "wordsSeedVersion": 0,
        "grammar": [], "grammarLog": {}, "grammarSeeded": False,
        "reviewDay": None, "hints": {}, "milestones": {}, "lastBackupAt": 0,
    }


def fail(m):
    FAILS.append(m)
    print("FAIL ", m)


def check(cond, msg, detail=""):
    m = msg if not detail else "%s · %s" % (msg, detail)
    if cond:
        CHECKS[0] += 1
        print("ok   ", m)
    else:
        fail(m)
    return bool(cond)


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


def watch(page, tag):
    def on_console(m):
        if m.type != "error":
            return
        t = m.text
        if "Failed to load resource" in t or "ERR_CONNECTION" in t:
            return          # 오프라인 환경의 썸네일·유튜브·폰트
        fail(f"[{tag}] console.error: {t}")

    page.on("console", on_console)
    page.on("pageerror", lambda e: fail(f"[{tag}] pageerror: {e}"))


def open_app(browser, base, w, h, mobile, tag):
    ctx = browser.new_context(viewport={"width": w, "height": h}, is_mobile=mobile,
                              has_touch=mobile, locale="ko-KR", device_scale_factor=1)
    # 보기 순서·정답 위치가 매번 달라지면 '고른 보기 해설' 유무가 흔들린다 → 난수를 고정한다
    ctx.add_init_script("Math.random=(function(){var i=0;"
                        "var v=[0.42,0.17,0.83,0.61,0.29,0.95,0.08,0.73];"
                        "return function(){return v[(i++)%v.length]}})()")
    page = ctx.new_page()
    watch(page, tag)
    page.goto(base + "/index.html", wait_until="domcontentloaded")
    # 저장소는 문서가 뜬 뒤에 넣고 다시 읽힌다(초기 스크립트 주입 없이 확실하게)
    page.evaluate("s=>{try{localStorage.setItem('shadowAnki.v1', s)}catch(e){}}",
                  json.dumps(store(), ensure_ascii=False))
    page.reload(wait_until="domcontentloaded")
    page.wait_for_timeout(1000)
    return ctx, page


def no_overflow(page, tag, where):
    m = page.evaluate("()=>({doc:document.documentElement.scrollWidth, body:document.body.scrollWidth,"
                      " iw:window.innerWidth, maxRight:Math.max(...[...document.querySelectorAll('main *')]"
                      ".map(e=>e.getBoundingClientRect().right).concat([0]))})")
    sw = max(m["doc"], m["body"])
    check(sw <= m["iw"] + 1, f"[{tag}] 가로 넘침 0 ({where})",
          f"doc {m['doc']} · body {m['body']} ≤ {m['iw']}")


def fs(page, sel):
    return page.evaluate("s=>{const e=document.querySelector(s); if(!e) return null;"
                         "const c=getComputedStyle(e); return parseFloat(c.fontSize)}", sel)


def lh(page, sel):
    return page.evaluate("s=>{const e=document.querySelector(s); if(!e) return null;"
                         "const c=getComputedStyle(e); const v=parseFloat(c.lineHeight);"
                         "return isFinite(v)?Math.round(v/parseFloat(c.fontSize)*100)/100:null}", sel)


def has(page, sel):
    return page.evaluate("s=>!!document.querySelector(s)", sel)


def scan_small(page):
    return page.evaluate("""()=>{
      const bad=[]; const seen=new Set();
      for(const e of document.querySelectorAll('body *')){
        if(e.closest('[hidden]')) continue;
        const cs=getComputedStyle(e);
        if(cs.display==='none'||cs.visibility==='hidden'||cs.opacity==='0') continue;
        const r=e.getBoundingClientRect();
        if(r.width===0&&r.height===0) continue;
        const own=[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim().length>0);
        if(!own) continue;
        const f=parseFloat(cs.fontSize);
        if(f>=12.5) continue;
        const key=e.tagName+'|'+(typeof e.className==='string'?e.className:'')+'|'+Math.round(f*10);
        if(seen.has(key)) continue; seen.add(key);
        bad.push({tag:e.tagName, cls:(typeof e.className==='string'?e.className:''), fs:f,
                  txt:e.textContent.trim().slice(0,32).replace(/\\s+/g,' ')});
      }
      return bad;
    }""")


# 모바일이 그대로인지 비교할 (상태 → 선택자) 목록
SIG_SELECTORS = {
    "packs": [".tab", ".brand-title", ".pack-hero h2", ".pack-hero p", ".pack-name", ".pack-sub",
              ".pack-desc", ".pack-meta", ".pack-card .btn"],
    "pack-stage": [".pack-head .pack-title", ".pack-count", ".seg-note", ".sentence-card .s-line",
                   ".sentence-card .s-meaning", ".oneshot .rate b", ".oneshot .rate small",
                   ".pack-ctl .btn", "#packTags .chip", ".save-badge", "#packHint"],
    "words-front": [".vw-title", ".vw-sub", ".vw-pill", ".vw-deck", ".vw-progress", ".vw-word",
                    ".vw-meta", ".vw-saybtn", ".vw-hint", ".kbd-hint"],
    "words-back": [".vw-meaning", ".vw-ex", ".vw-exko", ".vw-saybtn"],
    "words-add": [".f", ".input", ".vw-formbtns .btn"],
    "grammar": [".gr-qmeta", ".gr-sentence", ".gr-opt", ".gr-opt .k", ".gr-note", ".vw-deck", ".gr-unit .s"],
    "grammar-answered": [".gr-result", ".gr-why", ".gr-rule", ".gr-full", ".gr-kr", ".gr-pick",
                         ".gr-explain .vw-saybtn", ".gr-nav .btn"],
    "review-start": [".rv-subbtn", ".rv-subbtn b", ".rv-langbtn", ".rs-num", ".rs-label", ".rs-hint",
                     ".goal-pill"],
    "review-card": ["#reviewSentence", "#reviewMeaning", ".peek-hint", "#ratings .rate b",
                    "#ratings .rate small", ".kbd-hint", ".review-tools .btn", ".review-seg"],
    "review-revealed": ["#ratings .rate b", "#ratings .rate small", "#reviewSentence", "#reviewMeaning"],
    "library": [".sl-title", ".sl-today", ".sl-num", ".sl-date", ".sl-tab", ".stat b", ".stat span",
                ".row-sentence", ".row-meaning", ".row-video", ".row-meta .seg", ".tagchip", ".footer"],
    "library-sync": [".sync-title", ".sync-stat", ".sync-desc", ".sync-field label", ".sync-note",
                     "#syncConnect", ".backup-box > summary", ".backup-text b", ".backup-text span"],
}


def signature(page, states):
    out = {}
    for state, sels in SIG_SELECTORS.items():
        if state not in states:
            continue
        vals = {}
        for sel in sels:
            vals[sel] = page.evaluate("""s=>{const e=document.querySelector(s); if(!e) return null;
                const c=getComputedStyle(e); const l=parseFloat(c.lineHeight);
                return [Math.round(parseFloat(c.fontSize)*10)/10,
                        isFinite(l)?Math.round(l/parseFloat(c.fontSize)*100)/100:null]}""", sel)
        out[state] = vals
    return out


def tab(page, name):
    page.evaluate("t=>document.querySelector('.tab[data-tab=\"'+t+'\"]').click()", name)
    page.wait_for_timeout(500)


def go_pack(page):
    page.click(".pack-card")
    page.wait_for_timeout(800)


def reach_review_card(page):
    """복습>문장>복습 시작까지. 카드가 없으면 False."""
    tab(page, "review")
    page.evaluate("document.querySelector('[data-rvsub=\"sentences\"]').click()")
    page.wait_for_timeout(500)
    show = page.evaluate("()=>{const b=document.getElementById('reviewStartBtn');"
                         "return !b.hidden && !b.disabled}")
    if not show:
        return False
    page.click("#reviewStartBtn")
    page.wait_for_timeout(900)
    return page.evaluate("()=>!document.getElementById('reviewStage').hidden")


def desktop_pass(browser, base, shots):
    tag = "1280x800"
    ctx, page = open_app(browser, base, 1280, 800, False, tag)

    # ---------- D-1 기본 ----------
    body_fs = fs(page, "body")
    check(body_fs is not None and body_fs >= 16, f"[{tag}] D-1 본문 16px 이상", "%gpx" % (body_fs or 0))
    check(fs(page, ".tab") >= 16, f"[{tag}] D-1 상단 탭 16px 이상", "%gpx" % fs(page, ".tab"))
    check(fs(page, ".btn") >= 15.5, f"[{tag}] D-1 버튼 15.5px 이상", "%gpx" % fs(page, ".btn"))
    check(fs(page, ".hint") >= 14, f"[{tag}] D-1 안내 문구 14px 이상", "%gpx" % fs(page, ".hint"))
    check(fs(page, ".pack-desc") >= 14.5, f"[{tag}] D-1 팩 설명 14.5px 이상", "%gpx" % fs(page, ".pack-desc"))
    check(fs(page, ".pack-name") >= 17, f"[{tag}] D-1 팩 이름 17px 이상", "%gpx" % fs(page, ".pack-name"))

    # ---------- D-5 줄간격 ----------
    for sel, name in [("body", "본문"), (".hint", "안내"), (".pack-desc", "팩 설명")]:
        r = lh(page, sel)
        check(r is not None and 1.5 <= r <= 1.7, f"[{tag}] D-5 {name} 줄간격 1.5~1.7", str(r))

    # ---------- D-2 아주 작은 글씨 없음 ----------
    bad = scan_small(page)
    check(not bad, f"[{tag}] D-2 12.5px 미만 글씨 없음 (쉐도잉 홈)", "; ".join(
        "%s.%s %.1fpx '%s'" % (b["tag"], b["cls"], b["fs"], b["txt"]) for b in bad[:4]))
    no_overflow(page, tag, "packs-home")
    page.screenshot(path=os.path.join(shots, "cadence-web-desktop-1280x800.png"))

    # ---------- 쉐도잉: 원문은 그대로, 해석은 16px ----------
    go_pack(page)
    s_line = fs(page, ".sentence-card .s-line")
    s_mean = fs(page, ".sentence-card .s-meaning")
    check(s_line is not None and s_line <= 21, f"[{tag}] D-4 쉐도잉 원문은 예전 크기(≤21px)", "%gpx" % (s_line or 0))
    check(s_mean is not None and s_mean >= 15.5, f"[{tag}] D-3 쉐도잉 해석 15.5px 이상", "%gpx" % (s_mean or 0))
    check(not scan_small(page), f"[{tag}] D-2 12.5px 미만 글씨 없음 (팩 화면)")
    no_overflow(page, tag, "pack-stage")
    page.evaluate("document.querySelector('.sentence-card').scrollIntoView({block:'center'})")
    page.wait_for_timeout(300)
    page.screenshot(path=os.path.join(shots, "cadence-web-shadowing-1280x800.png"))

    # ---------- 단어: 표제어 그대로, 뜻·예문·해석 확대 ----------
    tab(page, "words")
    word_fs = fs(page, ".vw-word")
    check(word_fs is not None and word_fs <= 36, f"[{tag}] D-4 단어 표제어는 예전 크기(≤36px)", "%gpx" % (word_fs or 0))
    check(not scan_small(page), f"[{tag}] D-2 12.5px 미만 글씨 없음 (단어장 앞면)")
    page.click("#vwFlip")
    page.wait_for_timeout(500)
    mean_fs, ex_fs, exko_fs = fs(page, ".vw-meaning"), fs(page, ".vw-ex"), fs(page, ".vw-exko")
    check(mean_fs is not None and mean_fs >= 17.5, f"[{tag}] D-3 단어 뜻 17.5px 이상", "%gpx" % (mean_fs or 0))
    check(ex_fs is not None and 16 <= ex_fs <= 17.5, f"[{tag}] D-3 단어 예문 16~17.5px", "%gpx" % (ex_fs or 0))
    check(exko_fs is not None and 15.5 <= exko_fs <= 17.5, f"[{tag}] D-3 단어 해석 15.5~17.5px", "%gpx" % (exko_fs or 0))
    check(1.5 <= (lh(page, ".vw-ex") or 0) <= 1.7, f"[{tag}] D-5 예문 줄간격 1.5~1.7", str(lh(page, ".vw-ex")))
    check(not scan_small(page), f"[{tag}] D-2 12.5px 미만 글씨 없음 (단어장 뒷면)")
    no_overflow(page, tag, "words-back")
    page.evaluate("document.querySelector('.vw-flip').scrollIntoView({block:'center'})")
    page.wait_for_timeout(300)
    page.screenshot(path=os.path.join(shots, "cadence-web-vocab-example-1280x800.png"))

    # ---------- 문법: 문제 문장 그대로, 해설 확대 ----------
    tab(page, "grammar")
    g_sent = fs(page, ".gr-sentence")
    check(g_sent is not None and g_sent <= 21, f"[{tag}] D-4 문법 문제 문장은 예전 크기(≤21px)", "%gpx" % (g_sent or 0))
    check(fs(page, ".gr-opt") >= 16, f"[{tag}] D-1 문법 보기 16px 이상", "%gpx" % fs(page, ".gr-opt"))
    check(not scan_small(page), f"[{tag}] D-2 12.5px 미만 글씨 없음 (문법)")
    page.click("[data-gpick=\"0\"]")
    page.wait_for_timeout(600)
    why_fs, full_fs, kr_fs = fs(page, ".gr-why"), fs(page, ".gr-full"), fs(page, ".gr-kr")
    check(why_fs is not None and why_fs >= 15.5, f"[{tag}] D-3 문법 해설 15.5px 이상", "%gpx" % (why_fs or 0))
    check(full_fs is not None and 16 <= full_fs <= 17.5, f"[{tag}] D-3 문법 예문 16~17.5px", "%gpx" % (full_fs or 0))
    check(kr_fs is None or 15.5 <= kr_fs <= 17.5, f"[{tag}] D-3 문법 해석 15.5~17.5px", "%gpx" % (kr_fs or 0))
    check(1.5 <= (lh(page, ".gr-why") or 0) <= 1.7, f"[{tag}] D-5 해설 줄간격 1.5~1.7", str(lh(page, ".gr-why")))
    bad = scan_small(page)
    check(not bad, f"[{tag}] D-2 12.5px 미만 글씨 없음 (문법 해설)", "; ".join(
        "%s.%s %.1fpx" % (b["tag"], b["cls"], b["fs"]) for b in bad[:4]))
    no_overflow(page, tag, "grammar-answered")
    page.evaluate("document.querySelector('.gr-explain').scrollIntoView({block:'center'})")
    page.wait_for_timeout(300)
    page.screenshot(path=os.path.join(shots, "cadence-web-grammar-1280x800.png"))

    # ---------- 복습>문장 ----------
    if reach_review_card(page):
        sent_fs, mean_fs = fs(page, "#reviewSentence"), fs(page, "#reviewMeaning")
        check(sent_fs is not None and sent_fs <= 25, f"[{tag}] D-4 복습 문장은 예전 크기(≤25px)", "%gpx" % (sent_fs or 0))
        check(mean_fs is not None and mean_fs >= 16, f"[{tag}] D-3 복습 해석 16px 이상", "%gpx" % (mean_fs or 0))
        page.click("#revealBtn")
        page.wait_for_timeout(600)
        check(fs(page, "#ratings .rate b") >= 16, f"[{tag}] D-1 평가 버튼 16px 이상",
              "%gpx" % fs(page, "#ratings .rate b"))
        no_overflow(page, tag, "review-revealed")
        bad = scan_small(page)
        check(not bad, f"[{tag}] D-2 12.5px 미만 글씨 없음 (복습 카드)", "; ".join(
            "%s.%s %.1fpx" % (b["tag"], b["cls"], b["fs"]) for b in bad[:4]))
    else:
        fail(f"[{tag}] 복습 문장 카드를 열지 못했다(복습 시작 버튼이 비활성)")

    # ---------- 라이브러리 ----------
    tab(page, "library")
    check(fs(page, ".row-sentence") >= 16, f"[{tag}] D-1 목록 문장 16px 이상", "%gpx" % (fs(page, ".row-sentence") or 0))
    check(fs(page, ".row-meaning") >= 14, f"[{tag}] D-1 목록 뜻 14px 이상", "%gpx" % (fs(page, ".row-meaning") or 0))
    check(fs(page, ".stat span") >= 13, f"[{tag}] D-1 통계 라벨 13px 이상", "%gpx" % (fs(page, ".stat span") or 0))
    check(fs(page, ".footer") >= 13, f"[{tag}] D-1 푸터 13px 이상", "%gpx" % (fs(page, ".footer") or 0))
    page.click("#syncPanel > summary")
    page.wait_for_timeout(400)
    check(fs(page, ".sync-desc") >= 14.5, f"[{tag}] D-1 동기화 설명 14.5px 이상", "%gpx" % (fs(page, ".sync-desc") or 0))
    check(fs(page, ".sync-note") >= 13, f"[{tag}] D-1 동기화 안내 13px 이상", "%gpx" % (fs(page, ".sync-note") or 0))
    bad = scan_small(page)
    check(not bad, f"[{tag}] D-2 12.5px 미만 글씨 없음 (라이브러리)", "; ".join(
        "%s.%s %.1fpx" % (b["tag"], b["cls"], b["fs"]) for b in bad[:4]))
    no_overflow(page, tag, "library")
    ctx.close()


def mobile_signature(browser, base, w, h):
    tag = "%dx%d" % (w, h)
    ctx, page = open_app(browser, base, w, h, True, tag)
    states = ["packs"]
    sig = signature(page, states)
    no_overflow(page, tag, "packs-home")
    go_pack(page)
    states.append("pack-stage")
    sig.update(signature(page, ["pack-stage"]))
    no_overflow(page, tag, "pack-stage")
    tab(page, "words")
    sig.update(signature(page, ["words-front"]))
    page.click("#vwFlip")
    page.wait_for_timeout(400)
    sig.update(signature(page, ["words-back"]))
    page.click("#vwAddToggle")
    page.wait_for_timeout(300)
    sig.update(signature(page, ["words-add"]))
    no_overflow(page, tag, "words-back")
    tab(page, "grammar")
    sig.update(signature(page, ["grammar"]))
    page.click("[data-gpick=\"0\"]")
    page.wait_for_timeout(500)
    sig.update(signature(page, ["grammar-answered"]))
    no_overflow(page, tag, "grammar-answered")
    tab(page, "review")
    page.evaluate("document.querySelector('[data-rvsub=\"sentences\"]').click()")
    page.wait_for_timeout(400)
    sig.update(signature(page, ["review-start"]))
    if reach_review_card(page):
        sig.update(signature(page, ["review-card"]))
        page.click("#revealBtn")
        page.wait_for_timeout(500)
        sig.update(signature(page, ["review-revealed"]))
        no_overflow(page, tag, "review-revealed")
    tab(page, "library")
    sig.update(signature(page, ["library"]))
    page.click("#syncPanel > summary")
    page.wait_for_timeout(300)
    sig.update(signature(page, ["library-sync"]))
    no_overflow(page, tag, "library")
    return tag, sig, ctx


def compare_baseline(tag, sig, baseline):
    base = baseline.get(tag)
    if not base:
        fail(f"[{tag}] 모바일 기준값이 없다")
        return
    diffs = []
    missing_states = [s for s in base if s not in sig]
    for state, sels in base.items():
        got = sig.get(state, {})
        for sel, want in sels.items():
            have = got.get(sel)
            if have != want:
                diffs.append("%s %s: 기준 %s → 지금 %s" % (state, sel, want, have))
    check(not diffs and not missing_states,
          f"[{tag}] M-1 모바일 글씨 크기·줄간격이 변경 전과 완전히 동일",
          ("%d곳 다름 · " % len(diffs) + "; ".join(diffs[:4])) if diffs
          else (("빠진 상태 " + ",".join(missing_states)) if missing_states else
                "%d개 상태 · %d개 항목" % (len(base), sum(len(v) for v in base.values()))))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="/workspace/downloads")
    ap.add_argument("--write-baseline", action="store_true")
    args = ap.parse_args()
    shots = os.path.abspath(args.shots)
    os.makedirs(shots, exist_ok=True)

    srv = Server()
    base = srv.base
    written = {}
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            if args.write_baseline:
                for (w, h) in [(390, 844), (360, 640)]:
                    tag, sig, ctx = mobile_signature(browser, base, w, h)
                    written[tag] = sig
                    ctx.close()
                with open(BASELINE, "w", encoding="utf-8") as f:
                    json.dump(written, f, ensure_ascii=False, indent=1, sort_keys=True)
                print("baseline written:", BASELINE)
                browser.close()
                srv.stop()
                return
            baseline = {}
            if os.path.exists(BASELINE):
                with open(BASELINE, encoding="utf-8") as f:
                    baseline = json.load(f)
            desktop_pass(browser, base, shots)
            for (w, h) in [(390, 844), (360, 640)]:
                tag, sig, ctx = mobile_signature(browser, base, w, h)
                compare_baseline(tag, sig, baseline)
                if (w, h) == (390, 844):
                    ctx.close()
                    ctx2, page2 = open_app(browser, base, 390, 844, True, "mobile-shot")
                    no_overflow(page2, "390x844", "mobile-shot")
                    page2.screenshot(path=os.path.join(shots, "cadence-web-mobile-390x844.png"))
                    ctx2.close()
                else:
                    ctx.close()
            browser.close()
    finally:
        srv.stop()

    total = CHECKS[0] + len(FAILS)
    print("\n%d checks · %d passed · %d failed" % (total, CHECKS[0], len(FAILS)))
    print("ALL PASS" if not FAILS else "FAIL")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
