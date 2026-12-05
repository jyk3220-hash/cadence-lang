#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_vocab_resume.py — Cadence Lang 단어장: 새 단어 우선 큐 + '이어서 하기'(Playwright)

확인하는 것
  1  단어장 카드는 '아직 안 본 새 단어'부터 — 첫 카드는 가장 먼저 만든 새 단어, 표시는 '1 / 6'
  2  ❌ 모름으로 평가한 단어는 새 단어 큐에서 빠지고, 다음 새 단어로 이어진다(맨 앞으로 되돌아오지 않음)
  3  → 로 큐를 끝까지 넘겨도 이미 평가한 단어가 다시 나오지 않는다
  4  머리말 '학습 완료 N / M'의 M은 묶음 전체 단어 수 그대로(학습한 단어가 빠져도 줄지 않음)
  5  아래 목록에는 복습 중·외운 단어도 남고 '새 단어/외움' 배지가 붙는다
  6  → 로 넘긴 자리와 묶음이 저장되어 새로고침 후에도 그 자리에서 이어진다
  7  묶음을 바꿨다가 '전체'로 돌아와도 묶음별로 보던 자리를 기억한다
  8  검색은 이미 학습한 단어까지 찾는다(검색 중에는 묶음 전체가 대상)
  9  묶음의 새 단어를 다 보면 '이 묶음의 새 단어를 다 봤어요!' 안내가 뜬다
  10 360·390·1280 화면에서 가로 넘침 없음, 콘솔 오류 0

Usage:
  python3 tests/test_vocab_resume.py [--shots DIR]
"""
import argparse, functools, http.server, json, os, socket, sys, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIBS = "/workspace/work/_browser_libs/usr/lib/x86_64-linux-gnu"
if os.path.isdir(LIBS):
    os.environ["LD_LIBRARY_PATH"] = LIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

from playwright.sync_api import sync_playwright

FAILS = []
APP = "/index.html"
DAY = 24 * 3600 * 1000


def fail(m):
    FAILS.append(m)
    print("FAIL ", m)


def ok(m):
    print("ok   ", m)


def word(wid, deck, text, meaning, created, reps=0, due=0, mastered=False, lang="en"):
    return {
        "id": wid, "deck": deck, "lang": lang, "word": text, "meaning": meaning,
        "example": "", "exampleKo": "", "level": "", "tags": [],
        "reps": reps, "interval": 1 if reps else 0, "ef": 2.5, "lapses": 0,
        "due": due, "createdAt": created, "lastReviewed": due - DAY if reps else 0,
        "mastered": mastered, "custom": deck == "custom",
    }


T0 = None   # 실행 시각 기준으로 채운다(카드 기한이 항상 '앞으로'가 되게)
STORE = None


def build_store():
    global T0, WORDS, STORE
    T0 = int(time.time() * 1000) - 100 * DAY
    WORDS = [
        word("word-biz-retro", "biz", "retrofit", "개조하다", T0 + 500, reps=1, due=T0 + 120 * DAY),
        word("word-biz-a", "biz", "alignment", "정렬, 합의", T0 + 1000),
        word("word-biz-b", "biz", "bandwidth", "처리 여력", T0 + 2000),
        word("word-biz-c", "biz", "cadence", "주기, 리듬", T0 + 3000),
        word("word-biz-d", "biz", "deliverable", "산출물", T0 + 4000),
        word("word-energy-a", "energy", "catalyst", "촉매", T0 + 5000),
        word("word-energy-b", "energy", "enthalpy", "엔탈피", T0 + 6000),
        # custom 묶음: 새 단어 없이 둘 다 이미 학습
        word("word-custom-1", "custom", "soak up", "흡수하다", T0 + 7000, reps=2, due=T0 + 130 * DAY),
        word("word-custom-2", "custom", "wind down", "서서히 마무리하다", T0 + 8000, reps=2, due=T0 + 130 * DAY),
    ]
    STORE = {
        "cards": [], "settings": {"speed": 1, "gap": 1.5, "loop": True},
        "dailyLog": {}, "words": WORDS, "wordLog": {},
        "wordsSeeded": True, "wordsSeedVersion": 4,
        "grammar": [], "grammarLog": {}, "grammarSeeded": True,
        "reviewDay": None, "hints": {}, "milestones": {}, "lastBackupAt": 0,
    }
    return STORE

ALL_NEW = 6          # 전체 묶음의 새 단어(a,b,c,d,catalyst,enthalpy)
ALL_TOTAL = 9        # 전체 묶음 단어 수(복습 중 retrofit + 내 단어 2 포함)
ALL_DONE = 3         # 이미 학습한 단어 수
BIZ_ALL = 5          # biz 묶음 전체(a,b,c,d,retrofit)


class Server:
    def __init__(self):
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
        handler.log_message = lambda *a, **k: None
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
        if "Failed to load resource" in txt:      # 썸네일·유튜브(테스트 환경은 오프라인)
            return
        if "ERR_CONNECTION" in txt:
            return
        fail(f"[{tag}] console.error: {txt}")
    page.on("console", on_console)
    page.on("pageerror", lambda e: fail(f"[{tag}] pageerror: {e}"))


def no_overflow(page, tag, where):
    sw = page.evaluate("document.documentElement.scrollWidth")
    iw = page.evaluate("window.innerWidth")
    if sw > iw + 1:
        fail(f"[{tag}] 가로 넘침 at {where}: {sw} > {iw}")
    else:
        ok(f"[{tag}] 가로 넘침 없음 · {where} ({sw} ≤ {iw})")


def click(page, sel):
    page.eval_on_selector(sel, "el=>el.scrollIntoView({block:'center',behavior:'instant'})")
    page.wait_for_timeout(60)
    page.click(sel)


def local(page, key):
    return page.evaluate("k=>{try{return JSON.parse(localStorage.getItem(k)||'null')}catch(e){return null}}", key)


def js_str(s):
    return json.dumps(s, ensure_ascii=False)


def new_ctx(browser, w, h, mobile=True):
    ctx = browser.new_context(viewport={"width": w, "height": h}, is_mobile=mobile,
                              has_touch=mobile, locale="ko-KR", device_scale_factor=1)
    payload = js_str(json.dumps(STORE, ensure_ascii=False))
    ctx.add_init_script("(function(){try{if(!localStorage.getItem('shadowAnki.v1'))"
                        "localStorage.setItem('shadowAnki.v1', %s)}catch(e){}})()" % payload)
    return ctx


def card(page):
    """지금 카드 앞면 단어와 위치 표시"""
    return (page.inner_text("#vwWord").strip(), page.inner_text("#vwPos").strip())


def open_words(page, base):
    page.goto(base + APP, wait_until="domcontentloaded")
    page.wait_for_timeout(900)
    click(page, '.tab[data-tab="words"]')
    page.wait_for_timeout(500)


def main():
    build_store()
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="/workspace/downloads")
    args = ap.parse_args()
    shots = os.path.abspath(args.shots)
    os.makedirs(shots, exist_ok=True)

    srv = Server()
    base = srv.base

    with sync_playwright() as pw:
        browser = pw.chromium.launch()

        # ================= 1. 새 단어 우선 큐 · '모름' 뒤에도 앞으로 돌아오지 않는다 =================
        tag = "grade"
        ctx = new_ctx(browser, 390, 844)
        page = ctx.new_page()
        watch_console(page, tag)
        open_words(page, base)

        w, pos = card(page)
        if w != "alignment" or pos != "1 / 6":
            fail(f"[{tag}] 첫 카드가 가장 먼저 만든 새 단어가 아니다: {w!r} {pos!r}")
        else:
            ok("첫 카드 = 가장 먼저 만든 새 단어(alignment), 1 / 6")

        if page.inner_text("#vwDue").strip() != str(ALL_DONE) or page.inner_text("#vwTotal").strip() != str(ALL_TOTAL):
            fail(f"[{tag}] 머리말 진도: {page.inner_text('#vwDue')} / {page.inner_text('#vwTotal')}")
        else:
            ok(f"머리말 '학습 완료 {ALL_DONE} / {ALL_TOTAL}' (전체 묶음, 복습 중 단어 포함)")

        # 목록에는 학습한 단어도 남고 배지가 붙는다
        rows = page.eval_on_selector_all("#vwList .vw-item", "els=>els.map(e=>e.getAttribute('data-wrow'))")
        if "word-biz-retro" not in rows:
            fail(f"[{tag}] 목록에 복습 중 단어가 없다: {rows}")
        else:
            ok(f"목록에 복습 중 단어 유지 ({len(rows)}개)")
        retro_bdg = page.eval_on_selector(
            '#vwList [data-wrow="word-biz-retro"] .bdg', "e=>e?e.textContent.trim():''")
        if "외움" in retro_bdg or "후" not in retro_bdg:
            fail(f"[{tag}] 학습한 단어 배지가 복습 기한이 아니다: {retro_bdg!r}")
        else:
            ok(f"학습한 단어 배지 '{retro_bdg}'")
        fresh_bdg = page.eval_on_selector('#vwList [data-wrow="word-biz-a"] .bdg', "e=>e?e.textContent.trim():''")
        if fresh_bdg != "새 단어":
            fail(f"[{tag}] 새 단어 배지가 아니다: {fresh_bdg!r}")
        else:
            ok("새 단어 배지 '새 단어'")

        # ❌ 모름
        click(page, '[data-wgrade="hard"]')
        page.wait_for_timeout(500)
        w2, pos2 = card(page)
        if w2 == "alignment":
            fail(f"[{tag}] '모름' 평가 뒤에도 같은 단어가 맨 앞에 남아 있다: {w2!r} {pos2!r}")
        elif w2 != "bandwidth" or pos2 != "1 / 5":
            fail(f"[{tag}] '모름' 뒤 다음 새 단어로 이어지지 않는다: {w2!r} {pos2!r}")
        else:
            ok("❌ 모름 → 평가한 단어는 큐에서 빠지고 다음 새 단어(bandwidth)로, 1 / 5")

        # 머리말 M 은 그대로(9), 학습 완료는 4
        if page.inner_text("#vwDue").strip() != str(ALL_DONE + 1) or page.inner_text("#vwTotal").strip() != str(ALL_TOTAL):
            fail(f"[{tag}] 평가 뒤 머리말: {page.inner_text('#vwDue')} / {page.inner_text('#vwTotal')}")
        else:
            ok(f"평가 뒤에도 '학습 완료 {ALL_DONE + 1} / {ALL_TOTAL}' — 전체 수가 줄지 않는다")

        # 취소 스낵바가 사라진 뒤, → 로 큐를 끝까지 넘기며 평가한 단어가 다시 나오지 않는지
        page.wait_for_timeout(4300)
        seen = []
        for _ in range(5):
            click(page, "#vwNextBtn")
            page.wait_for_timeout(160)
            seen.append(card(page)[0])
        if "alignment" in seen:
            fail(f"[{tag}] 이미 평가한 단어가 큐에 다시 나온다: {seen}")
        elif len(set(seen)) != 5:
            fail(f"[{tag}] 남은 새 단어 5개를 다 넘기지 못했다: {seen}")
        else:
            ok(f"→ 로 넘긴 카드 5개 모두 새 단어: {', '.join(seen)}")
        ctx.close()

        # ================= 2. 자리·묶음 기억 (이어서 하기) =================
        tag = "pos"
        ctx = new_ctx(browser, 390, 844)
        page = ctx.new_page()
        watch_console(page, tag)
        open_words(page, base)

        click(page, "#vwNextBtn"); page.wait_for_timeout(200)
        click(page, "#vwNextBtn"); page.wait_for_timeout(200)
        w, pos = card(page)
        if w != "cadence" or pos != "3 / 6":
            fail(f"[{tag}] → 두 번 뒤 자리: {w!r} {pos!r}")
        else:
            ok("→ 두 번 → 세 번째 새 단어(cadence), 3 / 6")

        click(page, '[data-wdeck="energy"]'); page.wait_for_timeout(400)
        w, pos = card(page)
        if w != "catalyst" or pos != "1 / 2":
            fail(f"[{tag}] 묶음 전환 뒤: {w!r} {pos!r}")
        else:
            ok("에너지 묶음으로 전환 → 첫 새 단어(catalyst), 1 / 2")
        click(page, "#vwNextBtn"); page.wait_for_timeout(200)
        w, pos = card(page)
        if w != "enthalpy" or pos != "2 / 2":
            fail(f"[{tag}] 에너지 묶음 → 이동: {w!r} {pos!r}")
        else:
            ok("→ → enthalpy, 2 / 2")

        saved = local(page, "cadence-vocab-pos-v1") or {}
        if saved.get("deck") != "energy" or (saved.get("byDeck") or {}).get("energy") != "word-energy-b":
            fail(f"[{tag}] cadence-vocab-pos-v1 저장값: {saved}")
        else:
            ok("cadence-vocab-pos-v1 = { deck: energy, byDeck.energy: word-energy-b }")
        if (saved.get("byDeck") or {}).get("all") != "word-biz-c":
            fail(f"[{tag}] '전체' 묶음 자리가 저장되지 않았다: {(saved.get('byDeck') or {}).get('all')}")
        else:
            ok("'전체' 묶음 자리(word-biz-c)도 함께 저장")

        # 새로고침 → 단어장을 열면 묶음과 자리를 그대로 이어서
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(1000)
        click(page, '.tab[data-tab="words"]')
        page.wait_for_timeout(500)
        w, pos = card(page)
        active = page.eval_on_selector('[data-wdeck="energy"]', "e=>e.classList.contains('on')")
        if w != "enthalpy" or pos != "2 / 2":
            fail(f"[{tag}] 새로고침 뒤 다른 카드에서 시작: {w!r} {pos!r}")
        elif not active:
            fail(f"[{tag}] 새로고침 뒤 묶음 칩이 '에너지'가 아니다")
        else:
            ok("새로고침 → 단어장: 에너지 묶음 · enthalpy 2 / 2 에서 이어서")

        click(page, '[data-wdeck="all"]'); page.wait_for_timeout(400)
        w, pos = card(page)
        if w != "cadence" or pos != "3 / 6":
            fail(f"[{tag}] '전체'로 돌아왔을 때 자리: {w!r} {pos!r}")
        else:
            ok("'전체'로 돌아오면 보던 자리(cadence 3 / 6)로 복귀")
        page.screenshot(path=os.path.join(shots, "cadence-vocab-resume-390x844.png"))
        ok("스크린샷 cadence-vocab-resume-390x844.png")
        ctx.close()

        # ================= 3. 검색은 학습한 단어까지 · 새 단어가 없을 때 안내 =================
        tag = "search"
        ctx = new_ctx(browser, 390, 844)
        page = ctx.new_page()
        watch_console(page, tag)
        open_words(page, base)
        click(page, '[data-listtoggle="vwListBody"]')   # 목록·검색 펼치기
        page.wait_for_timeout(300)

        click(page, '[data-wdeck="biz"]'); page.wait_for_timeout(400)
        w, pos = card(page)
        if w != "alignment" or pos != "1 / 4":
            fail(f"[{tag}] biz 묶음 첫 카드: {w!r} {pos!r}")
        else:
            ok("biz 묶음: 새 단어 4개만 큐에 (1 / 4)")
        if page.inner_text("#vwDue").strip() != "1" or page.inner_text("#vwTotal").strip() != str(BIZ_ALL):
            fail(f"[{tag}] biz 머리말: {page.inner_text('#vwDue')} / {page.inner_text('#vwTotal')}")
        else:
            ok("biz 머리말 '학습 완료 1 / 5'")

        page.fill("#vwSearch", "retro")
        page.wait_for_timeout(500)
        w, pos = card(page)
        if w != "retrofit" or pos != "1 / 1":
            fail(f"[{tag}] 검색으로 학습한 단어를 찾지 못했다: {w!r} {pos!r}")
        else:
            ok("검색 'retro' → 이미 학습한 retrofit도 찾는다 (1 / 1)")

        page.fill("#vwSearch", "")
        page.wait_for_timeout(400)

        click(page, '[data-wdeck="custom"]'); page.wait_for_timeout(400)
        w, pos = card(page)
        sub = page.inner_text("#vwMeta")
        if "새 단어를 다 봤어요" not in w:
            fail(f"[{tag}] 새 단어가 없을 때 안내가 없다: {w!r} {pos!r} / {sub!r}")
        elif "복습 탭" not in sub:
            fail(f"[{tag}] 안내 문구에 복습 탭 안내가 없다: {sub!r}")
        else:
            ok(f"새 단어가 없으면 안내: {w!r} · {sub!r}")
        if page.inner_text("#vwDue").strip() != "2" or page.inner_text("#vwTotal").strip() != "2":
            fail(f"[{tag}] custom 머리말: {page.inner_text('#vwDue')} / {page.inner_text('#vwTotal')}")
        else:
            ok("custom 머리말 '학습 완료 2 / 2' · 큐 0개")
        if page.is_visible("#vwRatings") or page.is_visible("#vwListenBtn") or page.is_visible("#vwHintText"):
            fail(f"[{tag}] 빈 묶음인데 평가·발음·카드 안내가 남아 있다")
        else:
            ok("빈 묶음: 평가·발음·카드 조작 안내 숨김")
        page.screenshot(path=os.path.join(shots, "cadence-vocab-empty-390x844.png"))
        click(page, '[data-wdeck="energy"]'); page.wait_for_timeout(400)
        if not page.is_visible("#vwRatings") or not page.is_visible("#vwHintText"):
            fail(f"[{tag}] 카드가 있는 묶음으로 오니 평가·안내가 돌아오지 않았다")
        else:
            ok("다른 묶음으로 오니 평가·안내가 그대로 돌아온다")
        ctx.close()

        # ================= 4. 화면 크기 · 콘솔 오류 =================
        for (wd, ht, mobile) in [(360, 640, True), (390, 844, True), (1280, 800, False)]:
            tag = f"{wd}x{ht}"
            ctx = new_ctx(browser, wd, ht, mobile=mobile)
            page = ctx.new_page()
            watch_console(page, tag)
            open_words(page, base)
            w, pos = card(page)
            if w != "alignment":
                fail(f"[{tag}] 단어장 첫 카드: {w!r}")
            no_overflow(page, tag, "words 1/6")
            click(page, '[data-wdeck="custom"]'); page.wait_for_timeout(400)
            no_overflow(page, tag, "words 빈 묶음")
            click(page, '[data-wdeck="all"]'); page.wait_for_timeout(300)
            no_overflow(page, tag, "words 목록 6")
            ctx.close()

        # ================= 5. 실제 750단어 묶음(기본 설치) =================
        tag = "seed"
        ctx = browser.new_context(viewport={"width": 360, "height": 640}, is_mobile=True,
                                  has_touch=True, locale="ko-KR", device_scale_factor=1)
        page = ctx.new_page()
        watch_console(page, tag)
        open_words(page, base)
        total = int(page.inner_text("#vwTotal").strip())
        pos_txt = page.inner_text("#vwPos").strip()
        den = int(pos_txt.split("/")[-1].strip())
        if total < 700:
            fail(f"[{tag}] 기본 단어 수가 {total}")
        elif den != total or pos_txt.split("/")[0].strip() != "1":
            fail(f"[{tag}] 기본 설치는 새 단어 전부가 큐여야 하는데: {pos_txt!r} / 전체 {total}")
        else:
            ok(f"기본 설치({total}단어): 처음엔 전부 새 단어 — {pos_txt}")
        page.screenshot(path=os.path.join(shots, "cadence-vocab-seed-360x640.png"))
        first = card(page)[0]
        click(page, '[data-wgrade="good"]')
        page.wait_for_timeout(500)
        w2, pos2 = card(page)
        den2 = int(pos2.split("/")[-1].strip())
        if w2 == first or den2 != total - 1 or page.inner_text("#vwDue").strip() != "1":
            fail(f"[{tag}] 기본 묶음에서 평가 뒤: {first!r}→{w2!r} {pos2!r} 완료 {page.inner_text('#vwDue')}")
        else:
            ok(f"기본 묶음: '{first}' 평가 → 다음 새 단어, {pos2}")
        no_overflow(page, tag, "words 750")
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(900)
        click(page, '.tab[data-tab="words"]')
        page.wait_for_timeout(400)
        w3, pos3 = card(page)
        if w3 != w2:
            fail(f"[{tag}] 새로고침 뒤 자리: {pos3!r} {w3!r} (기대 {w2!r})")
        else:
            ok(f"새로고침 뒤에도 같은 자리에서 이어서: {pos3} {w3}")
        ctx.close()

        browser.close()
    srv.stop()

    print()
    if FAILS:
        print(f"{len(FAILS)} FAIL")
        sys.exit(1)
    print("ALL PASS")


if __name__ == "__main__":
    main()
