#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_ux_heuristics.py — Cadence Lang 휴리스틱 UX 개선(R-01~R-06 · M-01~M-06) 검증 (Playwright)

확인하는 것
  R-01  복습>문장: '정답 보기'가 하단 액션 존에 단독으로 고정되고, 가려지지 않는다(390·360)
        → 정답을 보면 같은 자리에 3개 평가 버튼이 나타난다
  R-02  문법: 유닛 목록은 접혀 있고(폰), 문제 카드가 화면에 보일 때만 하단 '다음 문제로' 바가 뜬다
  R-03  라이브러리: Gist 설정은 목록 아래 접힌 카드 — 목록이 첫 화면 근처에서 시작한다
  R-04  복습 필터(언어·서브탭)가 15px · 44px 이상
  R-05  보조 텍스트가 13px 이상, --muted-2 대비 상향(#8391a8)
  R-06  팩: 문장 카드가 화면에 60% 이상 보일 때만 평가 버튼이 켜진다
  M-01  팩 카드 압축 + 카드 본문을 눌러도 시작된다(문구와 동작 일치)
  M-02  유닛 타일 3열 · 번호 12px · 제목 2줄(잘리지 않음)
  M-03  복습>단어 빈 상태: 문구 중복 없이 카드 하나 + '단어장 열기'
  M-04  학습 기록 0이면 빈 차트 대신 안내 한 줄
  M-05  백업은 '기록 보관' 안의 보조 줄(접힘), 푸터 문구 정리
  M-06  용어: '오늘 복습할 문장 1개' · '학습한 단어/문제' · '외움 표시' · '다시 들어보기'
  전역  390×844 / 360×640 / 1280×800 가로 넘침 0 · 콘솔 오류 0 · 주요 타깃 44px 이상

Usage:
  python3 tests/test_ux_heuristics.py [--shots DIR]
"""
import argparse, functools, http.server, json, os, socket, sys, threading, time
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIBS = "/workspace/work/_browser_libs/usr/lib/x86_64-linux-gnu"
if os.path.isdir(LIBS):
    os.environ["LD_LIBRARY_PATH"] = LIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

from playwright.sync_api import sync_playwright

FAILS = []
CHECKS = [0]
KST = timezone(timedelta(hours=9))
TODAY = datetime.now(KST).strftime("%Y-%m-%d")


def fail(m):
    FAILS.append(m)
    print("FAIL ", m)


def ok(m):
    CHECKS[0] += 1
    print("ok   ", m)


def check(cond, msg, detail=""):
    if cond:
        ok(msg if not detail else "%s · %s" % (msg, detail))
    else:
        fail(msg if not detail else "%s · %s" % (msg, detail))
    return bool(cond)


CARD = {
    "id": "c-ux-1", "videoId": "iG9CE55wbtY", "start": 12.5, "end": 18.2,
    "sentence": "Could you walk me through the numbers one more time?",
    "meaning": "숫자를 하나씩 다시 한 번 설명해 주시겠어요?",
    "lang": "en", "title": "Meeting English", "tags": ["meeting"],
    "reps": 3, "interval": 6, "ef": 2.5, "lapses": 0, "due": 1700000000000,
    "createdAt": 1700000000000, "lastReviewed": 1700000000000,
    "sample": False, "mastered": False,
}


def store(cards=None, daily=None):
    return {
        "cards": cards if cards is not None else [CARD],
        "settings": {"speed": 1, "gap": 1.5, "loop": True},
        "dailyLog": daily or {},
        "words": [], "wordLog": {}, "wordsSeeded": True, "wordsSeedVersion": 4,
        "grammar": [], "grammarLog": {}, "grammarSeeded": True,
        "reviewDay": None, "hints": {}, "milestones": {}, "lastBackupAt": 0,
    }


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


def no_overflow(page, tag, where):
    # html·body 에 overflow-x: clip 이 걸려 있으면 scrollWidth 가 실제 넘침을 감춘다.
    # body.scrollWidth(내용 폭)까지 함께 본다.
    m = page.evaluate("()=>({doc:document.documentElement.scrollWidth, body:document.body.scrollWidth,"
                      " iw:window.innerWidth, maxRight:Math.max(...[...document.querySelectorAll('main *')]"
                      ".map(e=>e.getBoundingClientRect().right).concat([0]))})")
    sw = max(m["doc"], m["body"])
    check(sw <= m["iw"] + 1, f"[{tag}] 가로 넘침 0 ({where})",
          f"doc {m['doc']} · body {m['body']} ≤ {m['iw']} (최우측 %.0f)" % m["maxRight"])


def click(page, sel, **kw):
    page.eval_on_selector(sel, "el=>el.scrollIntoView({block:'center',behavior:'instant'})")
    page.wait_for_timeout(80)
    page.click(sel, **kw)


def box(page, sel):
    return page.eval_on_selector(
        sel, "e=>{const r=e.getBoundingClientRect();return {t:Math.round(r.top),b:Math.round(r.bottom),"
             "l:Math.round(r.left),r:Math.round(r.right),w:Math.round(r.width),h:Math.round(r.height),"
             "fs:parseFloat(getComputedStyle(e).fontSize),color:getComputedStyle(e).color,"
             "disp:getComputedStyle(e).display}}")


def new_page(browser, w, h, mobile, st):
    ctx = browser.new_context(viewport={"width": w, "height": h}, is_mobile=mobile,
                              has_touch=mobile, locale="ko-KR", device_scale_factor=1)
    payload = json.dumps(json.dumps(st, ensure_ascii=False))
    ctx.add_init_script("(function(){try{localStorage.setItem('shadowAnki.v1', %s)}catch(e){}})()" % payload)
    return ctx, ctx.new_page()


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

        for (w, h) in [(390, 844), (360, 640)]:
            tag = "%dx%d" % (w, h)
            ctx, page = new_page(browser, w, h, True, store())
            watch(page, tag)
            page.goto(base + "/index.html", wait_until="domcontentloaded")
            page.wait_for_timeout(900)

            # 모든 탭을 한 번씩 열어 실제 내용 폭이 화면을 넘지 않는지 본다
            for tabsel, tname in [("packs", "쉐도잉"), ("words", "단어장"), ("grammar", "문법"),
                                  ("review", "복습"), ("library", "라이브러리")]:
                page.evaluate("s=>document.querySelector(s).click()", '.tab[data-tab="%s"]' % tabsel)
                page.wait_for_timeout(400)
                no_overflow(page, tag, "%s 탭" % tname)

            # ---------------- R-04: 복습 필터 15px · 44px ----------------
            click(page, '.tab[data-tab="review"]')
            page.wait_for_timeout(400)
            click(page, '[data-rvsub="sentences"]')
            page.wait_for_timeout(350)
            lb = box(page, '[data-rvlang="all"]')
            sb = box(page, '[data-rvsub="words"]')
            badge = box(page, '[data-rvsub="words"] b')
            check(lb["h"] >= 44 and lb["fs"] >= 15, f"[{tag}] R-04 언어 필터 44px · 15px", "%.0fpx · %gpx" % (lb["h"], lb["fs"]))
            check(sb["h"] >= 44 and sb["fs"] >= 15, f"[{tag}] R-04 서브탭 44px · 15px", "%.0fpx · %gpx" % (sb["h"], sb["fs"]))
            check(badge["fs"] >= 12, f"[{tag}] R-04 서브탭 배지 12px 이상", "%gpx" % badge["fs"])
            top_h = box(page, ".rv-top")["h"]
            check(top_h <= 140, f"[{tag}] R-04 복습 상단은 2줄(140px 이내)", "%dpx" % top_h)

            # ---------------- M-06: '오늘 복습할 문장 N개' ----------------
            label = page.inner_text(".rs-label").strip()
            unit = page.inner_text(".rs-unit").strip()
            num = page.inner_text("#rsDue").strip()
            check(label == "오늘 복습할 문장", f"[{tag}] M-06 라벨 '오늘 복습할 문장'", label)
            check(unit == "개" and num == "1", f"[{tag}] M-06 숫자 뒤 '개'", "%s%s" % (num, unit))
            no_overflow(page, tag, "review-start")

            # ---------------- R-01: 정답 보기 단일 액션 존 ----------------
            page.click("#reviewStartBtn")
            page.wait_for_timeout(800)
            info = page.evaluate("""()=>{
              const b=document.getElementById('revealBtn'), bar=document.getElementById('ratings');
              const rb=b.getBoundingClientRect(), bb=bar.getBoundingClientRect();
              const cx=rb.left+rb.width/2, cy=rb.top+rb.height/2;
              const top=document.elementFromPoint(cx,cy);
              const ac=document.querySelector('#reviewStage .answer-card');
              return {t:Math.round(rb.top), b:Math.round(rb.bottom), w:Math.round(rb.width), h:Math.round(rb.height),
                      vh:innerHeight, barDisp:getComputedStyle(bar).display,
                      barTop:Math.round(bb.top), pb:getComputedStyle(ac).paddingBottom,
                      hit: top ? (top.id || top.className || top.tagName) : null};
            }""")
            check(info["disp"] if "disp" in info else True, "")
            check(info["barDisp"] == "none", f"[{tag}] R-01 정답 전 평가 바 숨김", info["barDisp"])
            check(info["t"] >= 0 and info["b"] <= info["vh"] + 1,
                  f"[{tag}] R-01 '정답 보기'가 화면 안에 있다", "y %d–%d / vh %d" % (info["t"], info["b"], info["vh"]))
            check(info["hit"] == "revealBtn", f"[{tag}] R-01 '정답 보기'를 가리는 것이 없다", str(info["hit"]))
            check(info["h"] >= 60 and info["w"] >= w - 2, f"[{tag}] R-01 전폭 62px 액션 존", "%d×%d" % (info["w"], info["h"]))
            check(info["pb"] == "92px", f"[{tag}] R-01 정답 전 카드 여백 92px", info["pb"])
            no_overflow(page, tag, "review-before-reveal")
            page.screenshot(path=os.path.join(shots, "cadence-ux-review-before-reveal-%s.png" % tag))

            # 정답 보기 → 같은 자리에 평가 버튼
            page.click("#revealBtn")
            page.wait_for_timeout(700)
            after = page.evaluate("""()=>{
              const bar=document.getElementById('ratings');
              const rb=bar.getBoundingClientRect();
              const ac=document.querySelector('#reviewStage .answer-card');
              const rates=[...document.querySelectorAll('#ratings .rate')];
              const sent=document.getElementById('reviewSentence').getBoundingClientRect();
              return {disp:getComputedStyle(bar).display, top:Math.round(rb.top), h:Math.round(rb.height),
                      pb:getComputedStyle(ac).paddingBottom,
                      disabled:rates.map(b=>b.disabled), opacity:rates.map(b=>getComputedStyle(b).opacity),
                      sentBottom:Math.round(sent.bottom), vh:innerHeight,
                      cls:document.getElementById('reviewStage').className};
            }""")
            check(after["cls"].find("revealed") >= 0, f"[{tag}] R-01 정답 뒤 revealed 상태", after["cls"])
            check(after["disp"] == "grid" and after["disabled"] == [False, False, False],
                  f"[{tag}] R-01 정답 뒤 3개 평가 버튼 활성", str(after["disabled"]))
            check(after["sentBottom"] <= after["top"] + 1,
                  f"[{tag}] R-01 정답 문장이 평가 바 위에 있다", "문장 %d ≤ 바 %d" % (after["sentBottom"], after["top"]))
            check(after["pb"] == "122px", f"[{tag}] R-01 정답 뒤 카드 여백 122px", after["pb"])
            no_overflow(page, tag, "review-revealed")
            page.screenshot(path=os.path.join(shots, "cadence-ux-review-revealed-%s.png" % tag))

            # ---------------- M-03: 복습>단어 빈 상태 ----------------
            click(page, '[data-rvsub="words"]')
            page.wait_for_timeout(500)
            note_hidden = page.eval_on_selector("#rvwNote", "e=>e.hidden")
            empty = page.query_selector(".rv-empty-card")
            check(bool(note_hidden), f"[{tag}] M-03 빈 상태 문구 중복 없음(바깥 note 숨김)", "hidden=%s" % note_hidden)
            check(bool(empty), f"[{tag}] M-03 빈 상태 카드 하나")
            if empty:
                txt = empty.inner_text()
                check("🎉" not in txt and "오늘 복습할 단어가 없어요" in txt,
                      f"[{tag}] M-03 이모지 없이 한 번만 안내")
                cta = box(page, '.rv-empty-card [data-gotab="words"]')
                check(cta["h"] >= 44, f"[{tag}] M-03 '단어장 열기' 44px 이상", "%dpx" % cta["h"])
                page.click('.rv-empty-card [data-gotab="words"]')
                page.wait_for_timeout(400)
                check(page.eval_on_selector('#tab-words', "e=>e.classList.contains('active')"),
                      f"[{tag}] M-03 '단어장 열기' → 단어장 탭")
            no_overflow(page, tag, "review-words-empty")

            # ---------------- M-06: '학습한 단어' ----------------
            pill = page.inner_text("#tab-words .vw-pill")
            check("학습한 단어" in pill, f"[{tag}] M-06 단어장 '학습한 단어'", pill.replace("\n", " "))

            # ---------------- R-02 / M-02: 문법 ----------------
            click(page, '.tab[data-tab="grammar"]')
            page.wait_for_timeout(700)
            gp = page.evaluate("""()=>{
              const p=document.getElementById('grUnitPicker');
              const sum=p.querySelector('summary');
              const sr=sum.getBoundingClientRect();
              const grid=document.getElementById('grUnits');
              const mount=document.getElementById('grMount');
              const mr=mount.getBoundingClientRect();
              const tiles=[...document.querySelectorAll('#grUnits .gr-unit')];
              const t0=tiles[1]?tiles[1].getBoundingClientRect():null;
              const n=tiles[1]?tiles[1].querySelector('.n'):null;
              const s=tiles[1]?tiles[1].querySelector('.s'):null;
              return {open:p.open, tags:p.tagName, sumH:Math.round(sr.height),
                      gridDisp:getComputedStyle(grid).display,
                      cols:getComputedStyle(grid).gridTemplateColumns.split(' ').length,
                      mountTop:Math.round(mr.top), mountH:Math.round(mr.height), vh:innerHeight,
                      tileH:t0?Math.round(t0.height):0, tileW:t0?Math.round(t0.width):0,
                      nFs:n?parseFloat(getComputedStyle(n).fontSize):0,
                      sFs:s?parseFloat(getComputedStyle(s).fontSize):0,
                      clamp:s?getComputedStyle(s).webkitLineClamp:'',
                      grNow:document.getElementById('grUnitNow').textContent,
                      inView:document.body.classList.contains('gr-q-inview'),
                      navDisp:getComputedStyle(document.querySelector('#grMount .gr-nav')||document.body).display,
                      navText:(document.querySelector('#grMount [data-gnav="1"]')||{}).textContent};
            }""")
            check(gp["tags"] == "DETAILS" and gp["open"] is False, f"[{tag}] R-02 유닛 목록은 접힌 details", "open=%s" % gp["open"])
            check(gp["gridDisp"] == "none", f"[{tag}] R-02 접힌 채로는 유닛 그리드 숨김", gp["gridDisp"])
            check(gp["sumH"] >= 44, f"[{tag}] R-02 '유닛 고르기' 요약 줄 44px 이상", "%dpx" % gp["sumH"])
            check(gp["mountTop"] < gp["vh"], f"[{tag}] R-02 문제 카드가 첫 화면에 들어온다",
                  "y %d < %d" % (gp["mountTop"], gp["vh"]))
            check(gp["inView"] and gp["navDisp"] != "none", f"[{tag}] R-02 문제가 보이면 하단 바 표시", gp["navDisp"])
            check((gp["navText"] or "").strip() == "다음 문제로", f"[{tag}] R-02 '다음 문제로' 문구", gp["navText"])
            check(gp["cols"] == 3, f"[{tag}] M-02 유닛 타일 3열", "%d열" % gp["cols"])
            no_overflow(page, tag, "grammar")

            # 문제 카드를 화면 밖으로 내리면 바가 사라진다
            page.evaluate("()=>{document.body.style.minHeight='3000px'; window.scrollTo(0, 1800);}")
            page.wait_for_timeout(450)
            gone = page.evaluate("""()=>{
              const m=document.getElementById('grMount').getBoundingClientRect();
              const nav=document.querySelector('#grMount .gr-nav');
              return {out:m.bottom<0||m.top>innerHeight, disp:getComputedStyle(nav).display,
                      cls:document.body.classList.contains('gr-q-inview')};
            }""")
            check(gone["out"], f"[{tag}] R-02 스크롤로 문제 카드가 화면 밖", str(gone))
            if gone["out"]:
                check(gone["disp"] == "none" and not gone["cls"],
                      f"[{tag}] R-02 문제가 안 보이면 하단 바도 없다", gone["disp"])
            page.evaluate("()=>{document.body.style.minHeight=''; window.scrollTo(0,0);}")
            page.wait_for_timeout(300)

            # 유닛 고르기: 펼치고 고르면 다시 접히며 문제로 이동
            page.click("#grUnitPicker > summary")
            page.wait_for_timeout(300)
            check(page.eval_on_selector("#grUnits", "e=>getComputedStyle(e).display!=='none'"),
                  f"[{tag}] R-02 요약 줄을 누르면 유닛 목록이 열린다")
            tiles = page.evaluate("""()=>{const ts=[...document.querySelectorAll('#grUnits .gr-unit')].filter(e=>e.getAttribute('data-gunit')!=='all');
              const t=ts[0].getBoundingClientRect(), n=ts[0].querySelector('.n'), s=ts[0].querySelector('.s');
              return {w:Math.round(t.width), h:Math.round(t.height),
                      nFs:parseFloat(getComputedStyle(n).fontSize), sFs:parseFloat(getComputedStyle(s).fontSize),
                      clamp:getComputedStyle(s).webkitLineClamp, clip:getComputedStyle(s).textOverflow};}""")
            check(tiles["h"] >= 44 and tiles["w"] >= 44, f"[{tag}] M-02 유닛 타일 44px 이상",
                  "%d×%d" % (tiles["w"], tiles["h"]))
            check(tiles["nFs"] >= 12 and tiles["sFs"] >= 15, f"[{tag}] M-02 번호 12px · 제목 15px",
                  "%g / %g" % (tiles["nFs"], tiles["sFs"]))
            check(str(tiles["clamp"]) == "2" and tiles["clip"] != "ellipsis",
                  f"[{tag}] M-02 제목 2줄 허용(말줄임 아님)", "line-clamp=%s · %s" % (tiles["clamp"], tiles["clip"]))
            first = page.eval_on_selector_all(
                "#grUnits .gr-unit", "els=>els.filter(e=>e.getAttribute('data-gunit')!=='all').map(e=>e.getAttribute('data-gunit'))")
            if first:
                page.click('#grUnits .gr-unit[data-gunit="%s"]' % first[0])
                page.wait_for_timeout(600)
                sel = page.evaluate("""()=>({open:document.getElementById('grUnitPicker').open,
                                             disp:getComputedStyle(document.getElementById('grUnits')).display,
                                             now:document.getElementById('grUnitNow').textContent,
                                             top:Math.round(document.getElementById('grMount').getBoundingClientRect().top)})""")
                check(not sel["open"] and sel["disp"] == "none", f"[{tag}] R-02 유닛을 고르면 목록이 다시 접힌다", str(sel))
                check(sel["now"] and "전체" not in sel["now"], f"[{tag}] R-02 요약 줄에 현재 유닛", sel["now"])
            no_overflow(page, tag, "grammar-unit")

            # ---------------- R-03 / M-05: 라이브러리 ----------------
            click(page, '.tab[data-tab="library"]')
            page.wait_for_timeout(600)
            lib = page.evaluate("""()=>{
              const p=document.getElementById('syncPanel'), b=document.getElementById('backupPanel');
              const pr=p.getBoundingClientRect(), br=b.getBoundingClientRect();
              const list=document.getElementById('libList').getBoundingClientRect();
              const row=document.querySelector('.cardrow');
              const rr=row?row.getBoundingClientRect():null;
              const stat=document.getElementById('syncStat').getBoundingClientRect();
              return {pTag:p.tagName, pOpen:p.open, pH:Math.round(pr.height), pTop:Math.round(pr.top+scrollY),
                      bTag:b?b.tagName:null, bOpen:b?b.open:null, bH:Math.round(br.height),
                      listTop:Math.round(list.top+scrollY), rowTop:rr?Math.round(rr.top+scrollY):null,
                      statH:Math.round(stat.height), statVis:stat.height>0,
                      listAbovePanel:(list.top+scrollY) < (pr.top+scrollY)};
            }""")
            check(lib["pTag"] == "DETAILS" and lib["pOpen"] is False,
                  f"[{tag}] R-03 동기화는 목록 아래 접힌 카드", "open=%s" % lib["pOpen"])
            check(lib["pH"] <= 120, f"[{tag}] R-03 접힌 설정 카드가 56px대", "%dpx" % lib["pH"])
            check(lib["statVis"] and lib["statH"] >= 20, f"[{tag}] R-03 접혀 있어도 상태 칩이 보인다", "%dpx" % lib["statH"])
            check(lib["listAbovePanel"], f"[{tag}] R-03 문장 목록이 설정보다 위", str(lib["listTop"]))
            if lib["rowTop"] is not None:
                check(lib["rowTop"] < 1200, f"[{tag}] R-03 첫 문장이 화면 가까이에서 시작", "y %d" % lib["rowTop"])
            check(lib["bTag"] == "DETAILS" and lib["bOpen"] is False,
                  f"[{tag}] M-05 백업도 접힌 보조 줄", "open=%s" % lib["bOpen"])
            check(page.is_hidden("#exportBtn"), f"[{tag}] M-05 접힌 백업은 버튼을 숨긴다")
            foot = page.inner_text(".footer")
            check("이어받기 코드" in foot and "백업 파일 저장 (JSON)" not in foot,
                  f"[{tag}] M-05 푸터는 한 줄로 정리", foot[:40])
            # 펼치면 기존 기능 그대로
            page.click("#syncPanel > summary")
            page.wait_for_timeout(350)
            opened = page.evaluate("""()=>{const p=document.getElementById('syncPanel');
              const r=p.getBoundingClientRect();
              return {open:p.open, h:Math.round(r.height),
                      tok:!!document.getElementById('syncToken').offsetParent,
                      btn:Math.round(document.getElementById('syncConnect').getBoundingClientRect().height)};}""")
            check(opened["open"] and opened["h"] > 400, f"[{tag}] R-03 펼치면 설정 전체가 나온다", "%dpx" % opened["h"])
            check(opened["tok"] and opened["btn"] >= 54, f"[{tag}] R-03 연결 입력·버튼 그대로 54px", str(opened))
            page.click("#syncPanel > summary")
            page.click("#backupPanel > summary")
            page.wait_for_timeout(300)
            check(page.is_visible("#exportBtn"), f"[{tag}] M-05 백업을 펼치면 저장 버튼")
            no_overflow(page, tag, "library")

            # ---------------- M-06 / R-05: 라이브러리 행 ----------------
            acts = page.eval_on_selector_all(".cardrow .row-actions button", "els=>els.map(e=>e.textContent.trim())")
            check("다시 들어보기" in acts and "외움 표시" in acts, f"[{tag}] M-06 행 버튼 '다시 들어보기'·'외움 표시'", str(acts))
            muted = page.evaluate("()=>getComputedStyle(document.documentElement).getPropertyValue('--muted-2').trim()")
            check(muted.lower() == "#8391a8", f"[{tag}] R-05 --muted-2 상향", muted)
            sn = box(page, ".sync-note")
            check(sn["fs"] >= 13, f"[{tag}] R-05 동기화 안내 13px", "%gpx" % sn["fs"])
            sf = box(page, ".sl-foot")
            check(sf["fs"] >= 13 and sf["color"] == "rgb(148, 161, 184)",
                  f"[{tag}] R-05 학습 기록 설명 13px · 6.85:1", "%gpx · %s" % (sf["fs"], sf["color"]))
            # M-04: 기록 0 → 빈 차트 대신 안내
            empty_chart = page.evaluate("""()=>{const c=document.getElementById('slChart');
              return {cls:c.className, h:Math.round(c.getBoundingClientRect().height),
                      txt:c.innerText.trim(), cols:c.querySelectorAll('.sl-col').length};}""")
            check(empty_chart["cols"] == 0 and "아직 학습 기록이 없어요" in empty_chart["txt"],
                  f"[{tag}] M-04 기록 0이면 빈 차트 대신 안내", empty_chart["txt"][:30])
            check(empty_chart["h"] <= 60, f"[{tag}] M-04 빈 차트는 44~60px", "%dpx" % empty_chart["h"])
            no_overflow(page, tag, "library-empty-chart")

            # ---------------- M-01 / R-06: 팩 ----------------
            click(page, '.tab[data-tab="packs"]')
            page.wait_for_timeout(500)
            pc = page.evaluate("""()=>{const c=document.querySelector('.pack-card');
              const r=c.getBoundingClientRect();
              return {h:Math.round(r.height), w:Math.round(r.width),
                      meta:c.querySelector('.pack-meta').innerText.trim(),
                      sub:getComputedStyle(c.querySelector('.pack-sub')).fontSize,
                      lines:(()=>{const d=c.querySelector('.pack-desc');return Math.round(d.getBoundingClientRect().height/parseFloat(getComputedStyle(d).lineHeight))})()};}""")
            no_overflow(page, tag, "packs-home")
            check(pc["h"] <= 235, f"[{tag}] M-01 팩 카드 높이 235px 이하", "%dpx (전 271)" % pc["h"])
            check("통째로 누르면 저장" not in pc["meta"], f"[{tag}] M-01 문구가 동작과 일치", pc["meta"])
            check(pc["lines"] <= 2, f"[{tag}] M-01 설명 2줄", "%d줄" % pc["lines"])
            check(float(pc["sub"].replace("px", "")) >= 13, "[%s] M-01 팩 부제 13px" % tag, pc["sub"])
            # 카드 본문(이름)을 눌러도 시작된다
            click(page, ".pack-card .pack-name")
            page.wait_for_timeout(600)
            check(page.eval_on_selector("#packStage", "e=>!e.hidden"), f"[{tag}] M-01 카드 본문을 눌러도 팩이 열린다")
            # 문장 카드를 화면 밖으로 완전히 내려 '보이지 않는' 상태를 만든다
            page.evaluate("()=>{document.body.style.minHeight='3000px'; window.scrollTo(0, 1800);}")
            page.wait_for_timeout(500)
            gate = page.evaluate("""()=>{
              const r=document.querySelector('#packStage .sentence-card').getBoundingClientRect();

              return {cls:document.body.classList.contains('pack-sentence-inview'),
                      hint:getComputedStyle(document.getElementById('packGateHint')).display,
                      hintTxt:document.getElementById('packGateHint').textContent.trim(),
                      op:getComputedStyle(document.querySelector('#packRatings .rate')).opacity,
                      pe:getComputedStyle(document.querySelector('#packRatings .rate')).pointerEvents,
                      aria:document.querySelector('#packRatings .rate').getAttribute('aria-disabled'),
                      vis:Math.round(Math.max(0,Math.min(r.bottom,innerHeight)-Math.max(r.top,0))),
                      h:Math.round(r.height), vh:innerHeight};
            }""")
            check(gate["pe"] == "none" and gate["op"] == "0.45", f"[{tag}] R-06 문장이 안 보이면 평가 잠금",
                  "pointer-events=%s · opacity=%s" % (gate["pe"], gate["op"]))
            check(gate["aria"] == "true", f"[{tag}] R-06 잠긴 버튼에 aria-disabled", str(gate["aria"]))
            check(gate["hint"] != "none" and "문장이 보이면 버튼이 켜져요" in gate["hintTxt"],
                  f"[{tag}] R-06 잠금 안내 문구", gate["hintTxt"])
            # 문장 카드를 화면 가운데로 → 켜진다
            page.eval_on_selector("#packStage .sentence-card", "e=>e.scrollIntoView({block:'center',behavior:'instant'})")
            page.wait_for_timeout(450)
            on = page.evaluate("""()=>{
              const r=document.querySelector('#packStage .sentence-card').getBoundingClientRect();
              return {cls:document.body.classList.contains('pack-sentence-inview'),
                      hint:getComputedStyle(document.getElementById('packGateHint')).display,
                      op:getComputedStyle(document.querySelector('#packRatings .rate')).opacity,
                      pe:getComputedStyle(document.querySelector('#packRatings .rate')).pointerEvents,
                      aria:document.querySelector('#packRatings .rate').getAttribute('aria-disabled'),
                      vis:Math.round(Math.max(0,Math.min(r.bottom,innerHeight)-Math.max(r.top,0))),
                      h:Math.round(r.height)};}""")
            check(on["cls"] and on["pe"] != "none" and on["aria"] == "false",
                  f"[{tag}] R-06 문장이 보이면 평가 버튼이 켜진다",
                  "보임 %d/%dpx · %s" % (on["vis"], on["h"], on["pe"]))
            check(on["hint"] == "none", f"[{tag}] R-06 켜지면 잠금 안내는 사라진다")
            page.evaluate("()=>{document.body.style.minHeight='';}")
            # 실제 평가가 동작한다(게이트가 기능을 막지 않는다)
            page.click("#packRatings .rate[data-grade='good']")
            page.wait_for_timeout(600)
            check(page.eval_on_selector("#packCount", "e=>e.textContent") .strip().startswith("2"),
                  f"[{tag}] R-06 게이트 뒤에도 평가→다음 문장", page.inner_text("#packCount"))
            no_overflow(page, tag, "pack-stage")
            page.screenshot(path=os.path.join(shots, "cadence-ux-pack-gate-%s.png" % tag))
            ctx.close()

        # ================= 1280×800: 데스크톱은 그대로 + 설정은 접힘 =================
        tag = "1280x800"
        ctx, page = new_page(browser, 1280, 800, False, store())
        watch(page, tag)
        page.goto(base + "/index.html", wait_until="domcontentloaded")
        page.wait_for_timeout(900)
        click(page, '.tab[data-tab="library"]')
        page.wait_for_timeout(500)
        no_overflow(page, tag, "library")
        d = page.evaluate("""()=>{const p=document.getElementById('syncPanel');
          const picker=document.getElementById('grUnitPicker');
          return {pOpen:p.open, pH:Math.round(p.getBoundingClientRect().height),
                  rowTop:Math.round((document.querySelector('.cardrow')||{getBoundingClientRect:()=>({top:0})}).getBoundingClientRect().top+scrollY)};}""")
        check(not d["pOpen"] and d["pH"] <= 120, f"[{tag}] R-03 데스크톱도 접힌 설정", "%dpx" % d["pH"])
        check(d["rowTop"] < 900, f"[{tag}] R-03 데스크톱 목록 위치", "y %d" % d["rowTop"])
        click(page, '.tab[data-tab="grammar"]')
        page.wait_for_timeout(500)
        g = page.evaluate("""()=>{const p=document.getElementById('grUnitPicker');
          return {open:p.open, gridDisp:getComputedStyle(document.getElementById('grUnits')).display,
                  summary:getComputedStyle(p.querySelector('summary')).display,
                  mountTop:Math.round(document.getElementById('grMount').getBoundingClientRect().top)};}""")
        check(g["open"] and g["gridDisp"] != "none" and g["summary"] == "none",
              f"[{tag}] R-02 데스크톱은 유닛 목록을 그대로 펼쳐 둔다", str(g))
        no_overflow(page, tag, "grammar")
        click(page, '.tab[data-tab="packs"]')
        page.wait_for_timeout(400)
        p = page.evaluate("""()=>{const c=document.querySelector('.pack-card');
          return {h:Math.round(c.getBoundingClientRect().height),
                  hint:getComputedStyle(document.getElementById('packGateHint')).display,
                  pe:getComputedStyle(document.querySelector('#packRatings .rate')).pointerEvents};}""")
        check(p["h"] > 240, f"[{tag}] M-01 데스크톱 카드 크기는 그대로", "%dpx" % p["h"])
        check(p["hint"] == "none", f"[{tag}] R-06 데스크톱에는 잠금 안내 없음", p["hint"])
        no_overflow(page, tag, "packs")
        ctx.close()

        # ================= M-04 / R-05: 기록이 있는 차트 =================
        tag = "390x844-data"
        ctx, page = new_page(browser, 390, 844, True, store(daily={TODAY: [CARD["id"]]}))
        watch(page, tag)
        page.goto(base + "/index.html", wait_until="domcontentloaded")
        page.wait_for_timeout(900)
        click(page, '.tab[data-tab="library"]')
        page.wait_for_timeout(500)
        ch = page.evaluate("""()=>{const c=document.getElementById('slChart');
          const n=c.querySelector('.sl-num'); const d=c.querySelector('.sl-date');
          return {cols:c.querySelectorAll('.sl-col').length, cls:c.className,
                  nFs:n?parseFloat(getComputedStyle(n).fontSize):0, nColor:n?getComputedStyle(n).color:'',
                  dFs:d?parseFloat(getComputedStyle(d).fontSize):0,
                  empty:!!c.querySelector('.sl-empty')};}""")
        check(ch["cols"] == 7 and not ch["empty"], f"[{tag}] M-04 기록이 있으면 차트 그대로", "%d칸" % ch["cols"])
        check(ch["nFs"] >= 12 and ch["nColor"] == "rgb(159, 173, 196)",
              f"[{tag}] R-05 차트 라벨 12px · #9fadc4(7.88:1)", "%gpx · %s" % (ch["nFs"], ch["nColor"]))
        check(ch["dFs"] >= 12, f"[{tag}] R-05 차트 날짜 12px", "%gpx" % ch["dFs"])
        no_overflow(page, tag, "library-chart")
        page.screenshot(path=os.path.join(shots, "cadence-ux-library-390x844.png"))
        ctx.close()

        browser.close()

    srv.stop()
    total = CHECKS[0] + len(FAILS)
    print("\n%d checks · %d passed · %d failed" % (total, CHECKS[0], len(FAILS)))
    print("ALL PASS" if not FAILS else "FAIL")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
