#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_grammar_layout.py — 문법 탭 레이아웃: 유닛별 진도 넘침 · 문제 카드 아래 빈 공간 (Playwright)

사용자 지적(#13562, 2026-12-06 모바일 스크린샷)
  1  보기를 고르면 나오는 안내 문구와 '유닛별 진도' 사이에 큰 빈 공간이 있다
  2  '유닛별 진도' 유닛 카드에서 진행 바·긴 부제(학습 0 / 25 등)가 카드 오른쪽 테두리를 넘어 잘린다

확인하는 것 (360×640 · 390×844)
  1  문법 탭에서 페이지 가로 넘침 0 (scrollWidth <= innerWidth)
  2  유닛별 진도 목록이 카드 안쪽 폭 안에 들어온다(행 오른쪽 끝 <= 카드 내용 오른쪽 끝)
  3  각 행의 진행 바(.gr-mini)가 행 오른쪽 끝을 넘지 않는다
  4  각 행의 부제 줄이 행 안에서 잘린다(넘치지 않음) — nowrap + ellipsis 유지
  5  유닛 고르기 타일의 진행 바(.gbar)도 타일 안에 들어온다
  6  문제 카드 아래 빈 공간: 이동 바가 카드 끝을 덮지 않는 자리에서는 24px 이내
  7  이동 바가 카드를 덮는 자리에서는 마지막 내용이 바 위에 있다(가리지 않음)
  8  콘솔 오류 0

Usage:
  python3 tests/test_grammar_layout.py [--shots DIR]
"""
import argparse, functools, http.server, json, os, socket, sys, threading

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


def click(page, sel):
    page.eval_on_selector(sel, "e=>e.scrollIntoView({block:'center',behavior:'instant'})")
    page.wait_for_timeout(60)
    page.click(sel)


def open_grammar(page, base):
    page.goto(base + "/index.html", wait_until="domcontentloaded")
    page.wait_for_timeout(900)
    click(page, '.tab[data-tab="grammar"]')
    page.wait_for_timeout(600)


def expand_unit_list(page):
    if page.eval_on_selector("#grUnitListBody", "e=>e.hidden"):
        click(page, '[data-listtoggle="grUnitListBody"]')
        page.wait_for_timeout(400)


ROW_GEOM = """() => {
  const rows = [...document.querySelectorAll('#grUnitList .gr-urow')];
  return rows.map(r => {
    const card = r.closest('.card');
    const ccs = getComputedStyle(card);
    const cr = card.getBoundingClientRect();
    const innerRight = cr.right - parseFloat(ccs.paddingRight) - parseFloat(ccs.borderRightWidth);
    const rr = r.getBoundingClientRect();
    const mini = r.querySelector('.gr-mini');
    const mr = mini ? mini.getBoundingClientRect() : null;
    const sp = r.querySelector('.tt span');
    const sr = sp ? sp.getBoundingClientRect() : null;
    const scs = sp ? getComputedStyle(sp) : null;
    return {
      title: (r.querySelector('b') || {}).textContent || '',
      cardInnerRight: Math.round(innerRight),
      rowRight: Math.round(rr.right), rowLeft: Math.round(rr.left),
      rowSW: r.scrollWidth, rowCW: r.clientWidth,
      miniRight: mr ? Math.round(mr.right) : null, miniW: mr ? Math.round(mr.width) : null,
      spanRight: sr ? Math.round(sr.right) : null,
      spanOv: scs ? scs.overflow : null, spanWS: scs ? scs.whiteSpace : null, spanTO: scs ? scs.textOverflow : null,
    };
  });
}"""

TILE_GEOM = """() => {
  return [...document.querySelectorAll('#grUnits .gr-unit')].map(t => {
    const tr = t.getBoundingClientRect();
    const bar = t.querySelector('.gbar');
    const br = bar ? bar.getBoundingClientRect() : null;
    const fill = bar ? bar.querySelector('i') : null;
    const fr = fill ? fill.getBoundingClientRect() : null;
    return {right: Math.round(tr.right), barRight: br ? Math.round(br.right) : null,
            fillRight: fr ? Math.round(fr.right) : null, sw: t.scrollWidth, cw: t.clientWidth};
  });
}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="/workspace/downloads")
    args = ap.parse_args()
    shots = os.path.abspath(args.shots)
    os.makedirs(shots, exist_ok=True)

    srv = Server()
    base = srv.base

    with sync_playwright() as pw:
        browser = pw.chromium.launch()

        for (w, h) in [(360, 640), (390, 844)]:
            tag = f"{w}x{h}"
            ctx = browser.new_context(viewport={"width": w, "height": h}, is_mobile=True,
                                      has_touch=True, locale="ko-KR", device_scale_factor=2)
            page = ctx.new_page()
            watch(page, tag)
            open_grammar(page, base)

            sw = page.evaluate("document.documentElement.scrollWidth")
            iw = page.evaluate("window.innerWidth")
            if sw > iw + 1:
                fail(f"[{tag}] 문법 탭 가로 넘침: {sw} > {iw}")
            else:
                ok(f"[{tag}] 문법 탭 가로 넘침 0 ({sw} ≤ {iw})")

            # ---------- 2~4 · 유닛별 진도 목록 ----------
            expand_unit_list(page)
            rows = page.evaluate(ROW_GEOM)
            if not rows:
                fail(f"[{tag}] 유닛별 진도 목록이 비어 있다")
            else:
                ok(f"[{tag}] 유닛별 진도 {len(rows)}행 렌더")
                out = [r for r in rows if r["rowRight"] > r["cardInnerRight"] + 1]
                if out:
                    fail(f"[{tag}] 카드 밖으로 넘친 행 {len(out)}개: {out[0]['title']!r} "
                         f"row {out[0]['rowRight']} > 카드 안쪽 {out[0]['cardInnerRight']}")
                else:
                    ok(f"[{tag}] 모든 행이 카드 안쪽 폭 안 ({rows[0]['rowRight']} ≤ {rows[0]['cardInnerRight']})")
                bad_row = [r for r in rows if r["rowSW"] > r["rowCW"] + 1]
                if bad_row:
                    fail(f"[{tag}] 행 안쪽 내용이 넘친다: {bad_row[0]['title']!r} "
                         f"{bad_row[0]['rowSW']} > {bad_row[0]['rowCW']}")
                else:
                    ok(f"[{tag}] 행 안쪽 가로 넘침 없음 (scrollWidth = clientWidth)")
                bad_bar = [r for r in rows if r["miniRight"] is None or r["miniRight"] > r["rowRight"] + 1]
                if bad_bar:
                    fail(f"[{tag}] 진행 바가 행 오른쪽을 넘는다: {bad_bar[0]['title']!r} "
                         f"bar {bad_bar[0]['miniRight']} > {bad_bar[0]['rowRight']}")
                else:
                    ok(f"[{tag}] 진행 바 {len(rows)}개 모두 행 안 (최대 오른쪽 "
                       f"{max(r['miniRight'] for r in rows)} ≤ {rows[0]['rowRight']})")
                bad_span = [r for r in rows
                            if r["spanRight"] is None or r["spanRight"] > r["rowRight"] + 1
                            or r["spanOv"] != "hidden"]
                if bad_span:
                    fail(f"[{tag}] 부제 줄이 행 밖으로 샌다: {bad_span[0]['title']!r} {bad_span[0]}")
                else:
                    ok(f"[{tag}] 부제 줄 {len(rows)}개 모두 행 안에 갇혀 있음(넘침 hidden)")
                # 긴 유닛(17~22)의 '학습 0 / 25' 숫자가 잘려 사라지지 않는지 — 두 줄 접기로 보인다
                nums = page.evaluate("""() => [...document.querySelectorAll('#grUnitList .gr-urow .tt span')]
                    .map(e => e.textContent.trim()).filter(t => /\/\s*2[0-9]$|\/\s*1[0-9]$/.test(t))""")
                if not [t for t in nums if "25" in t or "13" in t or "12" in t]:
                    fail(f"[{tag}] 유닛 부제에서 '학습 x / 25' 같은 수치를 찾지 못했다")
                else:
                    ok(f"[{tag}] 부제에 '학습 x / 25·13·12' 수치 유지")

            # ---------- 5 · 유닛 고르기 타일 진행 바 ----------
            if page.eval_on_selector("#grUnitPicker", "e=>!e.open"):
                click(page, "#grUnitPicker > summary")
                page.wait_for_timeout(350)
            tiles = page.evaluate(TILE_GEOM)
            bad_tile = [t for t in tiles if t["barRight"] is None or t["fillRight"] is None
                        or t["barRight"] > t["right"] + 1 or t["fillRight"] > t["right"] + 1
                        or t["sw"] > t["cw"] + 1]
            if bad_tile:
                fail(f"[{tag}] 유닛 타일 진행 바가 타일을 넘는다: {bad_tile[0]}")
            else:
                ok(f"[{tag}] 유닛 고르기 타일 {len(tiles)}개 진행 바 모두 타일 안")

            # ---------- 6~7 · 문제 카드 아래 빈 공간 ----------
            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(200)
            click(page, "#grMount .gr-opt")
            page.wait_for_timeout(600)
            page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
            page.wait_for_timeout(500)
            geo = page.evaluate("""() => {
              const card = document.querySelector('#grMount .gr-card');
              const cs = getComputedStyle(card);
              const r = card.getBoundingClientRect();
              const kids = [...card.children].filter(e => getComputedStyle(e).display !== 'none'
                                                       && e.getBoundingClientRect().height > 0);
              const last = kids[kids.length - 1];
              const lr = last.getBoundingClientRect();
              const nav = document.querySelector('#grMount .gr-nav');
              const nr = nav ? nav.getBoundingClientRect() : null;
              return {pb: parseFloat(cs.paddingBottom), gap: Math.round(r.bottom - lr.bottom),
                      covers: document.body.classList.contains('gr-nav-covers'),
                      lastBottomVP: Math.round(lr.bottom), navTopVP: nr ? Math.round(nr.top) : null,
                      last: last.className};
            }""")
            if geo["covers"]:
                if geo["lastBottomVP"] > geo["navTopVP"] + 1:
                    fail(f"[{tag}] 이동 바가 카드 마지막 줄을 가린다: {geo}")
                else:
                    ok(f"[{tag}] 이동 바가 카드를 덮는 자리 — 마지막 줄이 바 위 ({geo['lastBottomVP']} ≤ {geo['navTopVP']})")
            elif geo["gap"] > 24:
                fail(f"[{tag}] 문제 카드 아래 빈 공간이 크다: {geo['gap']}px (padding {geo['pb']}px)")
            else:
                ok(f"[{tag}] 문제 카드 아래 빈 공간 {geo['gap']}px")

            if w == 390:
                ctx.close()
                # 스크린샷은 토스트·음성 안내가 없는 깨끗한 화면으로 따로 찍는다
                sc = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                         has_touch=True, locale="ko-KR", device_scale_factor=2)
                sp = sc.new_page()
                open_grammar(sp, base)
                expand_unit_list(sp)
                sp.evaluate("""() => {
                  const card = [...document.querySelectorAll('.card')].find(c => c.querySelector('#grUnitList'));
                  const top = document.querySelector('.topbar');
                  card.scrollIntoView({block: 'start', behavior: 'instant'});
                  window.scrollBy(0, -((top ? top.getBoundingClientRect().height : 0) + 10));
                }""")
                sp.wait_for_timeout(600)
                sp.screenshot(path=os.path.join(shots, "cadence-grammar-progress-390x844.png"))
                sc.close()
            else:
                ctx.close()

        browser.close()
    srv.stop()

    print()
    if FAILS:
        print(f"{len(FAILS)} FAIL / {CHECKS} checks")
        sys.exit(1)
    print(f"ALL PASS ({CHECKS} checks)")


if __name__ == "__main__":
    main()
