#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_content_counts.py — 2026-12-07 콘텐츠 확장(문법 350 · 단어 950) 검증

확인하는 것
  1  index.html 정적 검사: 문법 350문제(32유닛), 단어 950개(토익 핵심 510)
  2  문법 문제 id·prompt 중복 0, 보기 4개·정답 1개·오답 해설 3개
  3  단어 id·word(대소문자 무시) 중복 0, 필수 필드(뜻·예문·예문 뜻·태그) 채움
  4  새 토익 단어 200개는 batch 5이고 id가 word-toeic990-311~510
  5  앱에서 문법 머리말 '유닛 32 · 문제 350', 단어 묶음 '전체 950 · 🎯 토익 핵심 510'
  6  360×640 · 390×844 가로 넘침 0, 유닛 카드 33개(전체+32)
  7  390×844 스크린샷 2장(문법 350 · 토익 510)
  8  콘솔 오류 0

Usage:
  python3 tests/test_content_counts.py [--shots DIR]
"""
import argparse, functools, http.server, os, re, socket, sys, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIBS = "/workspace/work/_browser_libs/usr/lib/x86_64-linux-gnu"
if os.path.isdir(LIBS):
    os.environ["LD_LIBRARY_PATH"] = LIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

from playwright.sync_api import sync_playwright

FAILS = []
CHECKS = 0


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


def js_array(src, name):
    i = src.index("var %s = [" % name)
    j = src.index("\n  ];", i)
    return src[i + len("var %s = " % name):j + 5]


def objects(arr):
    """JS 배열 텍스트를 객체 단위로 자른다(한 줄 유닛 정의도 포함)."""
    parts = re.split(r"\n    \{", arr)[1:]
    out = []
    for p in parts:
        p = p.rsplit("\n    }", 1)[0]
        out.append("{" + p)
    return out


def field(obj, name):
    m = re.search(r'(?:^|[\s,{])%s: "((?:[^"\\]|\\.)*)"' % name, obj)
    if not m:
        return None
    return m.group(1).replace('\\"', '"').replace("\\\\", "\\")


def static_checks():
    html = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()

    units = objects(js_array(html, "GRAMMAR_UNITS"))
    gs = objects(js_array(html, "STARTER_GRAMMAR"))
    ws = objects(js_array(html, "STARTER_WORDS"))

    check(len(units) == 32, "유닛 32개", "유닛이 32개가 아니다: %d" % len(units))
    check(len(gs) == 350, "문법 350문제", "문법 문제가 350개가 아니다: %d" % len(gs))
    check(len(ws) == 950, "단어 950개", "단어가 950개가 아니다: %d" % len(ws))

    unit_ids = set(field(u, "id") for u in units)
    gids = [field(q, "id") for q in gs]
    prompts = [re.sub(r"\s+", " ", (field(q, "prompt") or "").strip().lower()) for q in gs]
    dup_ids = sorted(set(i for i in gids if gids.count(i) > 1))
    dup_prompts = sorted(set(p for p in prompts if prompts.count(p) > 1))
    check(not dup_ids, "문법 id 중복 0", "문법 id 중복: %s" % dup_ids[:5])
    check(not dup_prompts, "문법 prompt 중복 0", "문법 prompt 중복: %s" % dup_prompts[:3])

    bad_units = [field(q, "id") for q in gs if field(q, "unit") not in unit_ids]
    check(not bad_units, "모든 문제의 유닛이 존재", "없는 유닛을 가리키는 문제: %s" % bad_units[:5])

    bad_shape = []
    bad_wrong = []
    for q in gs:
        qid = field(q, "id")
        prompt = field(q, "prompt") or ""
        opts = re.search(r"options: \[(.*?)\], answer: (\d+)", q, re.S)
        if not opts or "____" not in prompt:
            bad_shape.append(qid)
            continue
        n = len(re.findall(r'"(?:[^"\\]|\\.)*"', opts.group(1)))
        if n != 4:
            bad_shape.append(qid)
        wm = re.search(r"wrongKo: \{(.*?)\}", q, re.S)
        keys = set(int(k) for k in re.findall(r"(\d+):", wm.group(1))) if wm else set()
        ans = int(opts.group(2))
        if keys != {0, 1, 2, 3} - {ans}:
            bad_wrong.append((qid, ans, sorted(keys)))
    check(not bad_shape, "모든 문제: 빈칸 + 보기 4개", "형식이 어긋난 문제: %s" % bad_shape[:5])
    check(not bad_wrong, "모든 문제: 오답 보기 3개 해설", "오답 해설이 빠진 문제: %s" % bad_wrong[:5])

    wids = [field(w, "id") for w in ws]
    words = [field(w, "word") for w in ws]
    dup_wids = sorted(set(i for i in wids if wids.count(i) > 1))
    lw = [w.lower() for w in words]
    dup_words = sorted(set(w for w in lw if lw.count(w) > 1))
    check(not dup_wids, "단어 id 중복 0", "단어 id 중복: %s" % dup_wids[:5])
    check(not dup_words, "단어 중복 0(대소문자 무시)", "중복 단어: %s" % dup_words[:5])

    decks = {}
    for w in ws:
        d = field(w, "deck")
        decks[d] = decks.get(d, 0) + 1
    check(decks.get("toeic990") == 510, "토익 핵심 510개", "토익 핵심 개수가 510이 아니다: %s" % decks.get("toeic990"))
    check(decks.get("de") == 364, "독일어 364개 유지", "독일어 개수가 바뀌었다: %s" % decks.get("de"))

    missing = []
    for w in ws:
        if field(w, "deck") != "toeic990":
            continue
        if not all(field(w, f) for f in ("meaning", "example", "exampleKo")):
            missing.append(field(w, "word"))
        if "tags: [" not in w or "tags: []" in w:
            missing.append(field(w, "word"))
    check(not missing, "토익 단어 필수 필드 채움", "필드가 빈 단어: %s" % missing[:5])

    new = [w for w in ws if (field(w, "id") or "").startswith("word-toeic990-")]
    batch5 = [w for w in new if re.search(r"batch: 5", w)]
    check(len(batch5) == 200, "새 단어 200개 batch 5", "batch 5 단어가 200개가 아니다: %d" % len(batch5))
    ids5 = set(field(w, "id") for w in batch5)
    expect = set("word-toeic990-%d" % n for n in range(311, 511))
    check(ids5 == expect, "새 단어 id 311~510", "새 단어 id가 311~510이 아니다: %s" % sorted(ids5)[:5])

    return html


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


def click(page, sel):
    page.eval_on_selector(sel, "e=>e.scrollIntoView({block:'center',behavior:'instant'})")
    page.wait_for_timeout(60)
    page.click(sel)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="/workspace/downloads")
    args = ap.parse_args()
    shots = os.path.abspath(args.shots)
    os.makedirs(shots, exist_ok=True)

    static_checks()

    srv = Server()
    base = srv.base

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for (w, h) in [(360, 640), (390, 844)]:
            tag = "%dx%d" % (w, h)
            ctx = browser.new_context(viewport={"width": w, "height": h}, is_mobile=True,
                                      has_touch=True, locale="ko-KR", device_scale_factor=2)
            page = ctx.new_page()
            watch(page, tag)
            page.goto(base + "/index.html", wait_until="domcontentloaded")
            page.wait_for_timeout(1200)

            click(page, '.tab[data-tab="grammar"]')
            page.wait_for_timeout(700)
            meta = page.text_content("#grListMeta") or ""
            total = page.text_content("#grTotal") or ""
            check("유닛 32" in meta and "문제 350" in meta,
                  "[%s] 문법 머리말 '유닛 32 · 문제 350'" % tag,
                  "[%s] 문법 머리말이 다르다: %r" % (tag, meta))
            check(total.strip() == "350", "[%s] 학습한 문제 / 350" % tag,
                  "[%s] grTotal이 350이 아니다: %r" % (tag, total))
            tiles = page.eval_on_selector_all("#grUnits .gr-unit", "els=>els.length")
            check(tiles == 33, "[%s] 유닛 타일 33개(전체+32)" % tag,
                  "[%s] 유닛 타일 수가 다르다: %d" % (tag, tiles))
            sw = page.evaluate("document.documentElement.scrollWidth")
            iw = page.evaluate("window.innerWidth")
            check(sw <= iw + 1, "[%s] 문법 탭 가로 넘침 0 (%d ≤ %d)" % (tag, sw, iw),
                  "[%s] 문법 탭 가로 넘침: %d > %d" % (tag, sw, iw))

            click(page, '.tab[data-tab="words"]')
            page.wait_for_timeout(700)
            pills = page.eval_on_selector_all("#vwDecks .vw-deck", "els=>els.map(e=>e.textContent.trim())")
            joined = " | ".join(pills)
            check("전체 950" in joined, "[%s] 단어 묶음 '전체 950'" % tag,
                  "[%s] '전체 950'이 없다: %s" % (tag, joined))
            check("토익 핵심 510" in joined, "[%s] 단어 묶음 '🎯 토익 핵심 510'" % tag,
                  "[%s] '토익 핵심 510'이 없다: %s" % (tag, joined))
            sw = page.evaluate("document.documentElement.scrollWidth")
            iw = page.evaluate("window.innerWidth")
            check(sw <= iw + 1, "[%s] 단어장 가로 넘침 0 (%d ≤ %d)" % (tag, sw, iw),
                  "[%s] 단어장 가로 넘침: %d > %d" % (tag, sw, iw))
            ctx.close()

        # ---------- 390×844 스크린샷 2장 ----------
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                  has_touch=True, locale="ko-KR", device_scale_factor=2)
        page = ctx.new_page()
        page.goto(base + "/index.html", wait_until="domcontentloaded")
        page.wait_for_timeout(1300)
        click(page, '.tab[data-tab="grammar"]')
        page.wait_for_timeout(900)
        page.evaluate("window.scrollTo(0,0)")
        page.wait_for_timeout(300)
        p1 = os.path.join(shots, "cadence-grammar-350-390x844.png")
        page.screenshot(path=p1)
        ok("스크린샷 %s" % p1)

        click(page, '.tab[data-tab="words"]')
        page.wait_for_timeout(900)
        page.evaluate("window.scrollTo(0,0)")
        page.wait_for_timeout(300)
        p2 = os.path.join(shots, "cadence-toeic-510-390x844.png")
        page.screenshot(path=p2)
        ok("스크린샷 %s" % p2)
        ctx.close()
        browser.close()

    srv.stop()

    print()
    if FAILS:
        print("%d FAIL / %d checks" % (len(FAILS), CHECKS))
        sys.exit(1)
    print("ALL PASS (%d checks)" % CHECKS)


if __name__ == "__main__":
    main()
