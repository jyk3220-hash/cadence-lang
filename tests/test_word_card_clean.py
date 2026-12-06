#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_word_card_clean.py — Cadence Lang 단어장 카드 앞면 정리(#태그·상태 배지 제거) (Playwright)

사용자 요청
  #13526 "Cadence 앱 단어에 #인사 #재무 이런건 빼줬으면 좋겠어"
  #13543 "새 단어 배지(카드에서 #태그 옆에 붙던 상태 표시)도 빼줘. 큐 순서와 머리말 카운터는 그대로"

확인하는 것
  1  단어장 카드 앞면에 '#'로 시작하는 태그 칩이 없다
  2  카드 앞면에 학습 상태 배지(새 단어·지금 복습·다음 복습·외움 완료)가 없다
  3  카드에는 난이도 레벨만 남는다(B1 등)
  4  큐는 그대로 '아직 안 본 새 단어'부터 — 첫 카드 '1 / 3'
  5  머리말 '학습한 단어 N / M' 카운터는 그대로
  6  레벨이 없는 단어 카드는 메타 줄 자체가 비어 있다(빈 줄이 남지 않음)
  7  상태 정보는 목록 배지에 그대로 남는다(새 단어/외움)
  8  태그 데이터는 살아 있어 검색에 쓰인다 — '재무' 검색 → 해당 단어
  9  복습 탭 단어 카드 앞면에도 '#' 태그·상태 배지가 없다
  10 360·390·1280 화면에서 가로 넘침 없음, 콘솔 오류 0

Usage:
  python3 tests/test_word_card_clean.py [--shots DIR]
"""
import argparse, functools, http.server, json, os, socket, sys, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIBS = "/workspace/work/_browser_libs/usr/lib/x86_64-linux-gnu"
if os.path.isdir(LIBS):
    os.environ["LD_LIBRARY_PATH"] = LIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

from playwright.sync_api import sync_playwright

FAILS = []
CHECKS = 0
APP = "/index.html"
DAY = 24 * 3600 * 1000

STATUS_WORDS = ("새 단어", "지금 복습", "다음 복습", "외움 완료")


def fail(m):
    global CHECKS
    CHECKS += 1
    FAILS.append(m)
    print("FAIL ", m)


def ok(m):
    global CHECKS
    CHECKS += 1
    print("ok   ", m)


def word(wid, deck, text, meaning, level, tags, created, reps=0, due=0, mastered=False, lang="en"):
    return {
        "id": wid, "deck": deck, "lang": lang, "word": text, "meaning": meaning,
        "example": "", "exampleKo": "", "level": level, "tags": tags,
        "reps": reps, "interval": 1 if reps else 0, "ef": 2.5, "lapses": 0,
        "due": due, "createdAt": created, "lastReviewed": due - DAY if reps else 0,
        "mastered": mastered, "custom": deck == "custom",
    }


STORE = {}


def build_store():
    global STORE
    now = int(time.time() * 1000)
    t0 = now - 100 * DAY
    words = [
        word("w-agenda", "biz", "agenda", "안건, 의제", "B1", ["회의"], t0 + 500),
        word("w-remu", "biz", "remuneration", "보수, 급여", "C1", ["인사"], t0 + 1000),
        word("w-curtail", "biz", "curtail", "축소하다, 삭감하다", "C1", ["재무"], t0 + 2000),
        word("w-retro", "biz", "retrofit", "개조하다", "", ["재무"], t0 + 3000,
             reps=2, due=now - 2 * DAY),                       # 복습 대상(복습 탭에 뜬다)
        word("w-catalyst", "energy", "catalyst", "촉매", "", ["인사"], t0 + 4000),
        word("w-custom", "custom", "soak up", "흡수하다", "", ["인사"], t0 + 5000,
             reps=2, due=now + 120 * DAY, mastered=True),
    ]
    STORE = {
        "cards": [], "settings": {"speed": 1, "gap": 1.5, "loop": True},
        "dailyLog": {}, "words": words, "wordLog": {},
        "wordsSeeded": True, "wordsSeedVersion": 5,
        "grammar": [], "grammarLog": {}, "grammarSeeded": True,
        "reviewDay": None, "hints": {}, "milestones": {}, "lastBackupAt": 0,
    }


NEW_QUEUE = 4      # 아직 안 본 새 단어: agenda, remuneration, curtail, catalyst
STUDIED = 2        # retro(복습 대상) + custom(외움)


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


def watch(page, tag):
    def on_console(m):
        if m.type != "error":
            return
        t = m.text
        if "Failed to load resource" in t or "ERR_CONNECTION" in t:
            return
        fail(f"[{tag}] console.error: {t}")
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
    page.eval_on_selector(sel, "e=>e.scrollIntoView({block:'center',behavior:'instant'})")
    page.wait_for_timeout(60)
    page.click(sel)


def new_ctx(browser, w, h, mobile=True):
    ctx = browser.new_context(viewport={"width": w, "height": h}, is_mobile=mobile,
                              has_touch=mobile, locale="ko-KR", device_scale_factor=1)
    payload = json.dumps(json.dumps(STORE, ensure_ascii=False), ensure_ascii=False)
    ctx.add_init_script("(function(){try{localStorage.setItem('shadowAnki.v1', %s)}catch(e){}})()"
                        % payload)
    return ctx


def open_words(page, base):
    page.goto(base + APP, wait_until="domcontentloaded")
    page.wait_for_timeout(900)
    click(page, '.tab[data-tab="words"]')
    page.wait_for_timeout(500)


def front_text(page):
    """지금 카드 앞면 전체 글자(단어+메타+힌트)"""
    return page.inner_text("#vwFront").strip()


def main():
    build_store()
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="/workspace/downloads")
    args = ap.parse_args()
    os.makedirs(os.path.abspath(args.shots), exist_ok=True)

    srv = Server()
    base = srv.base

    with sync_playwright() as pw:
        browser = pw.chromium.launch()

        # ============ 1~5 · 카드 앞면: 태그·상태 배지 없음, 레벨만, 큐·카운터 그대로 ============
        tag = "clean"
        ctx = new_ctx(browser, 390, 844)
        page = ctx.new_page()
        watch(page, tag)
        open_words(page, base)

        txt = front_text(page)
        meta = page.inner_text("#vwMeta").strip()
        wd = page.inner_text("#vwWord").strip()
        if "#" in txt:
            fail(f"[{tag}] 카드 앞면에 '#' 태그가 남아 있다: {txt!r}")
        else:
            ok("카드 앞면에 '#' 태그 없음")
        if wd != "agenda" or page.inner_text("#vwPos").strip() != f"1 / {NEW_QUEUE}":
            fail(f"[{tag}] 첫 카드가 안 본 새 단어가 아니다: {wd!r} {page.inner_text('#vwPos')!r}")
        else:
            ok(f"큐 순서 그대로: 첫 카드 = 가장 먼저 만든 새 단어(agenda), 1 / {NEW_QUEUE}")

        found = [s for s in STATUS_WORDS if s in txt]
        if found:
            fail(f"[{tag}] 카드 앞면에 상태 배지가 남아 있다: {found} / {txt!r}")
        else:
            ok("카드 앞면에 '새 단어·지금 복습·다음 복습·외움 완료' 없음")
        if meta != "B1":
            fail(f"[{tag}] 카드 메타가 난이도만이 아니다: {meta!r}")
        else:
            ok("카드 메타 = 난이도만 ('B1')")

        due_n, total_n = page.inner_text("#vwDue").strip(), page.inner_text("#vwTotal").strip()
        if due_n != str(STUDIED) or total_n != str(STUDIED + NEW_QUEUE):
            fail(f"[{tag}] 머리말 카운터: {due_n} / {total_n} (기대 {STUDIED} / {STUDIED + NEW_QUEUE})")
        else:
            ok(f"머리말 '학습한 단어 {due_n} / {total_n}' 그대로")

        # ============ 7~8 · 목록 배지는 유지 · 태그는 검색에 살아 있다 ============
        click(page, '[data-listtoggle="vwListBody"]')
        page.wait_for_timeout(350)
        fresh_bdg = page.eval_on_selector(
            '#vwList [data-wrow="w-agenda"] .bdg', "e=>e?e.textContent.trim():''")
        if fresh_bdg != "새 단어":
            fail(f"[{tag}] 목록에서 상태 정보가 사라졌다: {fresh_bdg!r}")
        else:
            ok("목록 배지는 그대로 — 새 단어 상태는 목록에서 확인")
        list_txt = page.inner_text("#vwList")
        if "#" in list_txt:
            fail(f"[{tag}] 목록에 '#' 태그가 남아 있다: {list_txt!r}")
        else:
            ok("단어 목록에도 '#' 태그 없음")

        page.fill("#vwSearch", "재무")
        page.wait_for_timeout(400)
        rows = page.eval_on_selector_all("#vwList .vw-item", "els=>els.map(e=>e.getAttribute('data-wrow'))")
        if sorted(rows) != ["w-curtail", "w-retro"]:
            fail(f"[{tag}] 태그 검색이 깨졌다(재무): {rows}")
        else:
            ok(f"태그 데이터 유지 — '재무' 검색 → {', '.join(rows)}")
        page.fill("#vwSearch", "")
        page.wait_for_timeout(300)

        # ============ 6 · 레벨 없는 단어: 메타 줄이 비어 있다 ============
        click(page, '[data-wdeck="energy"]')
        page.wait_for_timeout(450)
        wd6 = page.inner_text("#vwWord").strip()
        meta6 = page.inner_text("#vwMeta").strip()
        if wd6 != "catalyst":
            fail(f"[{tag}] 에너지 묶음 첫 카드가 바뀌었다: {wd6!r}")
        elif meta6:
            fail(f"[{tag}] 레벨 없는 단어 카드에 메타가 남아 있다: {meta6!r}")
        else:
            ok("레벨 없는 단어(catalyst) 카드: 메타 줄 비어 있음")

        # ============ 9 · 복습 탭 단어 카드 앞면 ============
        click(page, '.tab[data-tab="review"]')
        page.wait_for_timeout(450)
        click(page, '[data-rvsub="words"]')
        page.wait_for_timeout(500)
        rfront = page.inner_text("#rwMount").strip()
        if "retrofit" not in rfront:
            fail(f"[{tag}] 복습 단어 카드가 응답하지 않는다: {rfront[:80]!r}")
        else:
            bad = [s for s in STATUS_WORDS if s in rfront]
            if "#" in rfront or bad:
                fail(f"[{tag}] 복습 단어 카드에 태그/상태 배지가 남아 있다: #={'#' in rfront} {bad} / {rfront!r}")
            else:
                ok("복습 탭 단어 카드 앞면에도 '#' 태그·상태 배지 없음")

        ctx.close()

        # ============ 10 · 여러 화면 폭 ============
        for (w, h) in [(390, 844), (360, 640), (1280, 800)]:
            tg = f"{w}x{h}"
            c = new_ctx(browser, w, h, mobile=(w < 800))
            pg = c.new_page()
            watch(pg, tg)
            open_words(pg, base)
            no_overflow(pg, tg, "단어장 카드")
            if w == 390:
                pg.screenshot(path=os.path.join(os.path.abspath(args.shots), "cadence-no-tags-390x844.png"))
            pg.evaluate("window.scrollTo(0, 0)")
            c.close()

        browser.close()
    srv.stop()

    print()
    if FAILS:
        print(f"{len(FAILS)} FAIL / {CHECKS} checks")
        sys.exit(1)
    print(f"ALL PASS ({CHECKS} checks)")


if __name__ == "__main__":
    main()
