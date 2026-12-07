#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_grammar_new_units.py — 2026-12-07 신설 문법 6유닛(u27~u32) · 30문제 정밀 검증

비비안 요청(#14532 · #14544 · #14555)
  "너가 나열한 주제 당 5개 문제씩 더 수록해줘"
  "정답 오답 해설까지 채우고, 문제와 해설이 맞는지 재검증해줘"
  "답이 맞는지도"

확인하는 것
  A. 구조(정적 검사)
    1  유닛 32개(기존 26 + 신설 6) · 문법 350문제(기존 320 + 신설 30)
    2  u27~u32가 n=27~32 · title/sub/short/emoji를 모두 갖춤
    3  신설 문제 id가 g27-1~g32-5와 정확히 일치(유닛당 5문제)
    4  prompt에 빈칸(____)이 정확히 1개
    5  prompt의 빈칸에 options[answer]를 넣은 문장 == full (문자 단위 일치)
    6  보기 4개가 서로 다름(공백·대소문자 무시) · 보기 안에 ____ 없음
    7  answer가 0~3의 정수
    8  ko(정답 규칙 해설)·kr(해석)이 채워지고 한국어 문장으로 끝맺음
    9  wrongKo가 정답을 뺀 3개 인덱스를 정확히 모두 가지며 빈 해설 0
   10  wrongKo[i]가 실제 options[i]를 가리킴(보기 고유 단어가 해설에 등장)
   11  wrongKo[i]에 다른 오답 보기의 고유 단어가 섞이지 않음(인덱스 밀림 0)
   12  기존 320문제와 prompt/full 문장 중복 0 · 신설끼리 중복 0
  B. 화면(390×844 Playwright)
   13  머리말 '유닛 32 · 문제 350' · 학습한 문제 / 350 · 유닛 타일 33개
   14  u27~u32 유닛 자세히: 제목·부제·5문제 목록의 '정답 · X'가 데이터와 일치
   15  30문제 전부 실제 풀이: 오답 보기 3개를 하나씩 골라
       · 채점이 '오답'으로 뜨고
       · 표시되는 해설이 그 보기의 wrongKo와 정확히 같고
       · '이 문제 다시 풀기'로 되돌린 뒤
       정답 보기를 고르면 '정답' + ko(규칙) + full(완성 문장) + kr(해석)이 모두 표시된다
   16  콘솔 오류 0
   17  390×844 스크린샷 2장(신설 유닛 목록 · 신설 문제 해설)

Usage:
  python3 tests/test_grammar_new_units.py [--shots DIR] [--skip-ui]
"""
import argparse, difflib, functools, http.server, os, re, socket, sys, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIBS = "/workspace/work/_browser_libs/usr/lib/x86_64-linux-gnu"
if os.path.isdir(LIBS):
    os.environ["LD_LIBRARY_PATH"] = LIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

FAILS = []
CHECKS = 0
SKIPS = []

NEW_UNITS = ["u27", "u28", "u29", "u30", "u31", "u32"]
NEW_IDS = ["g%d-%d" % (u, i) for u in range(27, 33) for i in range(1, 6)]
STOP = set("""a an the and or but if so as to of in on at for with from by about into over
it its this that these those he she they we you i his her their our your my me them us
do does did done be is are was were been have has had not no nor than then there here
one only all any some more most very can could will would shall should may might must""".split())


def fail(m):
    global CHECKS
    CHECKS += 1
    FAILS.append(m)
    print("FAIL ", m)


def ok(m):
    global CHECKS
    CHECKS += 1
    print("ok   ", m)


def skip(m):
    SKIPS.append(m)
    print("skip ", m)


def check(cond, good, bad):
    if cond:
        ok(good)
    else:
        fail(bad)


# ---------------------------------------------------------------- JS 배열 파싱
def js_array(src, name):
    i = src.index("var %s = [" % name)
    j = src.index("\n  ];", i)
    return src[i + len("var %s = " % name):j + 5]


def objects(arr):
    parts = re.split(r"\n    \{", arr)[1:]
    out = []
    for p in parts:
        p = p.rsplit("\n    }", 1)[0]
        out.append("{" + p)
    return out


def unesc(s):
    return s.replace('\\"', '"').replace("\\\\", "\\").replace("\\n", "\n")


def field(obj, name):
    m = re.search(r'(?:^|[\s,{])%s: "((?:[^"\\]|\\.)*)"' % name, obj)
    return unesc(m.group(1)) if m else None


def str_list(text):
    return [unesc(x) for x in re.findall(r'"((?:[^"\\]|\\.)*)"', text)]


def parse_questions(obj):
    opts = re.search(r"options: \[(.*?)\], answer: (\d+)", obj, re.S)
    if not opts:
        return None
    wm = re.search(r"wrongKo: \{(.*?)\}\s*$", obj.strip(), re.S)
    wrong = {}
    if wm:
        for k, v in re.findall(r'(\d+): "((?:[^"\\]|\\.)*)"', wm.group(1)):
            wrong[int(k)] = unesc(v)
    return {
        "id": field(obj, "id"),
        "unit": field(obj, "unit"),
        "prompt": field(obj, "prompt"),
        "options": str_list(opts.group(1)),
        "answer": int(opts.group(2)),
        "full": field(obj, "full"),
        "kr": field(obj, "kr"),
        "ko": field(obj, "ko"),
        "wrongKo": wrong,
    }


def tokens(s):
    return [t.lower() for t in re.findall(r"[A-Za-z][A-Za-z'\-]*", s or "")]


def content_tokens(s):
    return set(t for t in tokens(s) if len(t) >= 3 and t not in STOP)


# ---------------------------------------------------------------- 정적 검사
def static_checks():
    html = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()

    units_raw = objects(js_array(html, "GRAMMAR_UNITS"))
    gs_raw = objects(js_array(html, "STARTER_GRAMMAR"))
    units = [{"id": field(u, "id"), "n": (re.search(r"n: (\d+)", u) or [None, None])[1], "short": field(u, "short"),
              "title": field(u, "title"), "sub": field(u, "sub"), "emoji": field(u, "emoji")}
             for u in units_raw]
    qs = [parse_questions(q) for q in gs_raw]
    assert all(qs), "문법 문제 파싱 실패"

    check(len(units) == 32, "유닛 32개(기존 26 + 신설 6)", "유닛이 32개가 아니다: %d" % len(units))
    check(len(qs) == 350, "문법 350문제(기존 320 + 신설 30)", "문법 문제가 350개가 아니다: %d" % len(qs))
    check([u["id"] for u in units] == ["u%d" % n for n in range(1, 33)],
          "유닛 id u1~u32가 순서대로", "유닛 id 순서가 어긋난다: %s" % [u["id"] for u in units][-8:])

    # 신설 유닛 정의
    by_id = {u["id"]: u for u in units}
    for n, uid in enumerate(NEW_UNITS, start=27):
        u = by_id.get(uid)
        check(u is not None, "[%s] 유닛 정의 있음" % uid, "[%s] 유닛 정의가 없다" % uid)
        if not u:
            continue
        check(str(u["n"]) == str(n), "[%s] n=%d" % (uid, n), "[%s] n이 %s" % (uid, u["n"]))
        missing = [k for k in ("short", "title", "sub", "emoji") if not u.get(k)]
        check(not missing, "[%s] 제목·부제·이모지 채움" % uid, "[%s] 비어 있는 필드: %s" % (uid, missing))
        check(len(u["short"] or "") <= 12, "[%s] 짧은 이름 12자 이내(%r)" % (uid, u["short"]),
              "[%s] 짧은 이름이 길다: %r" % (uid, u["short"]))

    # 신설 문제 id
    new = [q for q in qs if q["id"] in set(NEW_IDS)]
    check(len(new) == 30, "신설 문제 30개", "신설 문제가 30개가 아니다: %d" % len(new))
    check([q["id"] for q in new] == NEW_IDS,
          "신설 id g27-1~g32-5가 순서대로", "신설 id 목록이 다르다: %s" % [q["id"] for q in new])
    for uid in NEW_UNITS:
        got = [q["id"] for q in new if q["unit"] == uid]
        check(len(got) == 5, "[%s] 5문제" % uid, "[%s] 문제가 5개가 아니다: %d" % (uid, len(got)))
        bad = [q["id"] for q in new if q["unit"] == uid and q["id"].split("-")[0] != "g" + uid[1:]]
        check(not bad, "[%s] id 접두어 일치" % uid, "[%s] id 접두어 불일치: %s" % (uid, bad))

    # 문항 정합성
    bad_blank, bad_full, bad_opt, bad_ans = [], [], [], []
    for q in new:
        p = q["prompt"] or ""
        if p.count("____") != 1:
            bad_blank.append(q["id"])
        opts = q["options"]
        if len(opts) != 4 or any(not o for o in opts):
            bad_opt.append(q["id"])
            continue
        normed = [o.strip().lower() for o in opts]
        if len(set(normed)) != 4 or any("____" in o for o in opts):
            bad_opt.append(q["id"])
        if not (0 <= q["answer"] < 4):
            bad_ans.append(q["id"])
            continue
        if p.count("____") == 1:
            built = p.replace("____", opts[q["answer"]])
            if built != q["full"]:
                bad_full.append((q["id"], q["full"], built))
    check(not bad_blank, "빈칸(____)이 문제마다 정확히 1개", "빈칸 개수가 이상한 문제: %s" % bad_blank)
    check(not bad_opt, "보기 4개가 서로 다른 문자열", "보기가 겹치거나 비었다: %s" % bad_opt)
    check(not bad_ans, "answer가 0~3", "answer 범위 오류: %s" % bad_ans)
    check(not bad_full, "빈칸+정답 == full(완성 문장) 30/30",
          "full 문장이 어긋난 문제: %s" % [(i, f, b) for i, f, b in bad_full][:3])

    # 해설
    bad_ko, bad_kr, bad_wrong, missing_wrong = [], [], [], []
    for q in new:
        if not q["ko"] or len(q["ko"]) < 25 or not q["ko"].rstrip().endswith("."):
            bad_ko.append(q["id"])
        if not q["kr"] or not re.search(r"[가-힣]", q["kr"]) or not q["kr"].rstrip().endswith((".", "?", "!")):
            bad_kr.append(q["id"])
        want = set(range(4)) - {q["answer"]}
        keys = set(q["wrongKo"])
        if keys != want:
            missing_wrong.append((q["id"], sorted(keys), sorted(want)))
        for i in sorted(want):
            v = q["wrongKo"].get(i, "")
            if len(v) < 25 or not v.rstrip().endswith(".") or not re.search(r"[가-힣]", v):
                bad_wrong.append((q["id"], i, v[:20]))
    check(not bad_ko, "정답 규칙 해설(ko) 30/30 채움", "ko가 비었거나 짧다: %s" % bad_ko)
    check(not bad_kr, "한국어 해석(kr) 30/30 채움", "kr이 비었거나 짧다: %s" % bad_kr)
    check(not missing_wrong, "wrongKo가 정답을 뺀 3개 인덱스를 모두 가짐",
          "wrongKo 인덱스가 어긋난 문제: %s" % missing_wrong[:3])
    check(not bad_wrong, "오답 해설 90개 모두 25자 이상 한국어 문장", "짧거나 빈 오답 해설: %s" % bad_wrong[:3])

    # wrongKo ↔ 보기 1:1 (보기에서만 쓰인 고유 단어를 해설이 실제로 언급하는지)
    mismatch, crossed = [], []
    for q in new:
        opts = q["options"]
        wrong_idx = sorted(set(range(4)) - {q["answer"]})
        for i in wrong_idx:
            text_w = q["wrongKo"].get(i, "")
            tok_w = set(tokens(text_w))
            others_tok = set()
            for j in range(4):
                if j != i:
                    others_tok |= set(tokens(opts[j]))
            distinct = set(tokens(opts[i])) - others_tok
            if distinct:
                if not (distinct & tok_w):
                    mismatch.append((q["id"], i, opts[i], sorted(distinct), text_w[:40]))
            elif norm(opts[i]).lower() not in norm(text_w).lower():
                mismatch.append((q["id"], i, opts[i], "(어순형)", text_w[:40]))
            # 다른 오답 보기만의 고유 단어가 섞였는지 (지문에 있거나 철자 변형이면 제외)
            prompt_tok = set(tokens(q["prompt"]))
            leak = set()
            for j in wrong_idx:
                if j == i:
                    continue
                other_distinct = set(tokens(opts[j])) - set(tokens(opts[i])) - set(tokens(opts[q["answer"]]))
                for t in other_distinct - prompt_tok:
                    if t in tok_w and not any(difflib.SequenceMatcher(None, t, u).ratio() >= 0.7
                                             or t.startswith(u) or u.startswith(t)
                                             for u in set(tokens(opts[i]))):
                        leak.add(t)
            if leak:
                crossed.append((q["id"], i, opts[i], sorted(leak)))
    check(not mismatch, "wrongKo[i]가 options[i]의 고유 단어를 실제로 언급(인덱스 1:1, 90/90)",
          "보기 설명이 어긋난 의심 문항: %s" % mismatch[:3])
    check(not crossed, "wrongKo[i]에 다른 오답 보기의 고유 단어가 섞이지 않음",
          "오답 보기 단어가 섞인 문항: %s" % crossed[:3])

    # 중복
    old_prompts = {}
    old_fulls = {}
    for q in qs:
        if q["id"] in set(NEW_IDS):
            continue
        old_prompts[(q["prompt"] or "").strip().lower()] = q["id"]
        old_fulls[(q["full"] or "").strip().lower()] = q["id"]
    dup_p = [(q["id"], old_prompts[(q["prompt"] or "").strip().lower()])
             for q in new if (q["prompt"] or "").strip().lower() in old_prompts]
    dup_f = [(q["id"], old_fulls[(q["full"] or "").strip().lower()])
             for q in new if (q["full"] or "").strip().lower() in old_fulls]
    check(not dup_p, "기존 320문제와 prompt 중복 0", "기존 문제와 같은 prompt: %s" % dup_p[:3])
    check(not dup_f, "기존 320문제와 완성 문장 중복 0", "기존 문제와 같은 문장: %s" % dup_f[:3])
    ps = [(q["prompt"] or "").strip().lower() for q in new]
    check(len(set(ps)) == len(ps), "신설 30문제끼리 prompt 중복 0",
          "신설끼리 겹치는 prompt: %s" % [p for p in set(ps) if ps.count(p) > 1][:3])

    # 앱 표기(정적 텍스트)
    check("문법 350문제" in html and "32유닛 · 350문제" in html,
          "앱 설명·머리말 문구가 350문제/32유닛", "정적 문구가 아직 320문제/26유닛이다")

    return {q["id"]: q for q in new}


# ---------------------------------------------------------------- 브라우저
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
        fail("[%s] console.error: %s" % (tag, t))
    page.on("console", on_console)
    page.on("pageerror", lambda e: fail("[%s] pageerror: %s" % (tag, e)))


def click(page, sel):
    page.eval_on_selector(sel, "e=>e.scrollIntoView({block:'center',behavior:'instant'})")
    page.wait_for_timeout(50)
    page.click(sel)


def text(page, sel):
    try:
        return (page.text_content(sel) or "").strip()
    except Exception:
        return ""


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


def ui_checks(data, shots):
    from playwright.sync_api import sync_playwright

    srv = Server()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                  has_touch=True, locale="ko-KR", device_scale_factor=2)
        page = ctx.new_page()
        watch(page, "390x844")
        page.goto(srv.base + "/index.html", wait_until="domcontentloaded")
        page.wait_for_timeout(1300)
        click(page, '.tab[data-tab="grammar"]')
        page.wait_for_timeout(700)

        meta = text(page, "#grListMeta")
        check("유닛 32" in meta and "문제 350" in meta, "[390x844] 머리말 '유닛 32 · 문제 350'",
              "[390x844] 머리말이 다르다: %r" % meta)
        check(text(page, "#grTotal") == "350", "[390x844] 학습한 문제 / 350",
              "[390x844] grTotal이 350이 아니다: %r" % text(page, "#grTotal"))
        tiles = page.eval_on_selector_all("#grUnits .gr-unit", "els=>els.length")
        check(tiles == 33, "[390x844] 유닛 타일 33개(전체+32)",
              "[390x844] 유닛 타일 수가 다르다: %d" % tiles)
        asks = page.eval_on_selector_all('#grUnits .gr-unit[data-gunit^="u2"] .n, #grUnits .gr-unit[data-gunit^="u3"] .n',
                                         "els=>els.map(e=>e.textContent.trim())")
        check("27" in asks and "32" in asks, "[390x844] 유닛 고르기에 27~32 타일 노출",
              "[390x844] 27~32 타일 번호가 보이지 않는다: %s" % asks)

        # 신설 유닛 타일 화면(스크린샷)
        page.evaluate("""() => { const p=document.getElementById('grUnitPicker'); if(p) p.open=true;
                                 const t=document.querySelector('#grUnits .gr-unit[data-gunit=\\"u27\\"]');
                                 if(t) t.scrollIntoView({block:'center',behavior:'instant'}); }""")
        page.wait_for_timeout(400)
        p_tiles = os.path.join(shots, "cadence-grammar-units-27-32-390x844.png")
        page.screenshot(path=p_tiles)
        ok("스크린샷 %s" % p_tiles)

        total_walked = 0
        for uid in NEW_UNITS:
            n = int(uid[1:])
            # 유닛 자세히(진도 목록) → 이 유닛 풀기
            page.evaluate("""(u) => { const e = document.querySelector('#grUnitList [data-gopen="' + u + '"]');
                                         if (e) e.click(); }""", uid)
            page.wait_for_timeout(450)
            title = text(page, "#grUnitTitle")
            check(str(n) in title, "[%s] 유닛 자세히 제목" % uid, "[%s] 제목이 다르다: %r" % (uid, title))
            rows = page.eval_on_selector_all("#grUnitQs .gr-uq", "els=>els.map(e=>e.innerText.replace(/\\s+/g,' ').trim())")
            check(len(rows) == 5, "[%s] 유닛 자세히 목록 5문제" % uid, "[%s] 목록이 %d행" % (uid, len(rows)))
            mine = [q for q in data.values() if q["unit"] == uid]
            for row, q in zip(rows, mine):
                want = "정답 · " + q["options"][q["answer"]]
                check(want in row, "[%s] '%s' 표시" % (uid, want[:24]),
                      "[%s] 정답 표시가 다르다: %s" % (uid, row[:80]))
            page.evaluate("""() => { const b = document.getElementById('grUnitStart'); if (b) b.click(); }""")
            page.wait_for_timeout(600)

            seen = []
            for k in range(5):
                cur = norm(text(page, "#grMount .gr-sentence"))
                q = None
                for cand in data.values():
                    if cand["unit"] == uid and norm(cand["prompt"]) == cur:
                        q = cand
                        break
                if q is None:
                    fail("[%s] %d번째 문제 문장을 데이터에서 찾지 못했다: %r" % (uid, k + 1, cur[:80]))
                    break
                seen.append(q["id"])
                total_walked += 1

                for i in range(4):
                    if i == q["answer"]:
                        continue
                    opt = q["options"][i]
                    btn = page.evaluate("""(o) => {
                        const bs=[...document.querySelectorAll('#grMount .gr-opt')];
                        const b=bs.find(x=>x.querySelector('.t') && x.querySelector('.t').textContent.trim()===o);
                        if(!b) return false; b.click(); return true; }""", opt)
                    if not btn:
                        fail("[%s] 보기 버튼을 찾지 못했다: %r" % (q["id"], opt))
                        continue
                    page.wait_for_timeout(360)
                    res = text(page, "#grMount .gr-result")
                    pick = norm(text(page, "#grMount .gr-pick"))
                    want = norm(q["wrongKo"][i])
                    check("오답" in res, "[%s] '%s' → 오답 채점" % (q["id"], opt[:18]),
                          "[%s] '%s' 고르니 채점이 오답이 아니다: %r" % (q["id"], opt, res[:60]))
                    check(want in pick, "[%s] '%s' 해설 표시" % (q["id"], opt[:18]),
                          "[%s] '%s' 해설 불일치\n   기대: %s\n   실제: %s" % (q["id"], opt, want[:120], pick[:160]))
                    page.evaluate("""() => { const b=document.querySelector('#grMount [data-gnav="0"]');
                                             if(b) b.click(); }""")
                    page.wait_for_timeout(200)
                    if page.eval_on_selector("#grMount .gr-explain", "e=>!e.hidden"):
                        fail("[%s] 다시 풀기 뒤에도 해설이 열려 있다" % q["id"])

                ans = q["options"][q["answer"]]
                page.evaluate("""(o) => {
                    const bs=[...document.querySelectorAll('#grMount .gr-opt')];
                    const b=bs.find(x=>x.querySelector('.t') && x.querySelector('.t').textContent.trim()===o);
                    if(b) b.click(); }""", ans)
                page.wait_for_timeout(360)
                check("정답" in text(page, "#grMount .gr-result"), "[%s] 정답 채점" % q["id"],
                      "[%s] 정답이 정답으로 채점되지 않았다: %r" % (q["id"], text(page, "#grMount .gr-result")[:70]))
                check(norm(text(page, "#grMount .gr-rule")) == norm(q["ko"]),
                      "[%s] 규칙 해설 = ko" % q["id"],
                      "[%s] 규칙 해설 불일치\n   기대: %s\n   실제: %s" % (q["id"], q["ko"][:100], text(page, "#grMount .gr-rule")[:120]))
                check(norm(text(page, "#grMount .gr-full")) == norm(q["full"]),
                      "[%s] 완성 문장 = full" % q["id"],
                      "[%s] 완성 문장 불일치\n   기대: %s\n   실제: %s" % (q["id"], q["full"], text(page, "#grMount .gr-full")))
                check(norm(text(page, "#grMount .gr-kr")) == norm(q["kr"]),
                      "[%s] 해석 = kr" % q["id"], "[%s] 해석 불일치" % q["id"])
                if k < 4:
                    page.evaluate("""() => { const b=document.querySelector('#grMount [data-gnav="1"]');
                                             if(b) b.click(); }""")
                    page.wait_for_timeout(500)

            check(len(set(seen)) == 5, "[%s] 5문제를 모두 실제로 풀었다" % uid,
                  "[%s] 실제로 본 문제가 %d개: %s" % (uid, len(set(seen)), seen))

        check(total_walked == 30, "신설 30문제 전부 화면에서 풀이", "화면에서 푼 문제가 %d개" % total_walked)

        # 해설 화면 스크린샷: u32 첫 문제를 정답으로 풀어 해설까지 펼친 상태
        page.evaluate("""() => { const e = document.querySelector('#grUnitList [data-gopen="u32"]');
                                 if (e) e.click(); }""")
        page.wait_for_timeout(400)
        page.evaluate("""() => { const b = document.getElementById('grUnitStart'); if (b) b.click(); }""")
        page.wait_for_timeout(600)
        q0 = [q for q in data.values() if q["unit"] == "u32"][0]
        page.evaluate("""(o) => { const bs=[...document.querySelectorAll('#grMount .gr-opt')];
                                 const b=bs.find(x=>x.querySelector('.t') && x.querySelector('.t').textContent.trim()===o);
                                 if(b) b.click(); }""", q0["options"][q0["answer"]])
        page.wait_for_timeout(4600)   # 되돌리기 스낵바가 사라진 뒤에 찍는다
        page.evaluate("""() => { const e=document.querySelector('#grMount .gr-sentence');
                                 const h=(document.querySelector('.topbar')||{}).offsetHeight||0;
                                 if(e){ e.style.scrollMarginTop=(h+10)+'px';
                                        e.scrollIntoView({block:'start',behavior:'instant'}); } }""")
        page.wait_for_timeout(350)
        p_q = os.path.join(shots, "cadence-grammar-u32-question-390x844.png")
        page.screenshot(path=p_q)
        ok("스크린샷 %s" % p_q)
        page.evaluate("""() => { const e=document.querySelector('#grMount .gr-explain');
                                 if(e) e.scrollIntoView({block:'center',behavior:'instant'}); }""")
        page.wait_for_timeout(350)
        check(norm(text(page, "#grMount .gr-full")) == norm(q0["full"]),
              "스크린샷 화면의 완성 문장 = full", "스크린샷 화면 문장이 다르다")
        p_expl = os.path.join(shots, "cadence-grammar-u32-explained-390x844.png")
        page.screenshot(path=p_expl)
        ok("스크린샷 %s" % p_expl)

        sw = page.evaluate("document.documentElement.scrollWidth")
        iw = page.evaluate("window.innerWidth")
        check(sw <= iw + 1, "[390x844] 가로 넘침 0 (%d ≤ %d)" % (sw, iw),
              "[390x844] 가로 넘침: %d > %d" % (sw, iw))

        ctx.close()
        browser.close()
    srv.stop()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="/workspace/downloads")
    ap.add_argument("--skip-ui", action="store_true")
    args = ap.parse_args()
    shots = os.path.abspath(args.shots)
    os.makedirs(shots, exist_ok=True)

    data = static_checks()
    if not args.skip_ui:
        ui_checks(data, shots)

    print()
    if SKIPS:
        print("%d skipped checks" % len(SKIPS))
    if FAILS:
        print("%d FAIL / %d checks" % (len(FAILS), CHECKS))
        sys.exit(1)
    print("ALL PASS (%d checks)" % CHECKS)


if __name__ == "__main__":
    main()
