#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_content_fixes.py — 2026-12-09 콘텐츠 오류 6건 수정 검증 (정적)

확인하는 것
  1  독일어 pack-de-a1-8 재귀대명사: 'mich mit Freunden zu treffen' (주어 ich) — 'sich …' 없음
  2  독일어 pack-de-a2-44 관용구: 'von Tag zu Tag' — 'vom Tag zu Tag' 없음
  3  여행영어 pack-travel-mom-14 한국어: '여기서 마실게요' — 손님 자신에게 높임말('드시고 갈게요') 없음
  4  영·미 철자 통일(미국식): analysing·licence·cancelled·organise·centre·personalised·grey·burnt 0곳
  5  근접 중복 3쌍 정리: 예전 g5-1/g5-10, g9-1/g9-9, g21-5/g25-8 문장이 남아 있지 않다
     (문법 350문제 prompt 쌍의 최대 Jaccard 유사도 < 0.65)
  6  g4-1 대화형 문제: 이중 공백 없음 · full = prompt 의 빈칸을 정답으로 채운 문장
  7  모든 문법 문제(350)의 full = prompt 에 정답을 채운 문장 (g4-1 예외가 다시 생기지 않게)

Usage:
  python3 tests/test_content_fixes.py
"""
import os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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


def js_array(src, name):
    i = src.index("var %s = [" % name)
    j = src.index("\n  ];", i)
    return src[i + len("var %s = " % name):j + 5]


def objects(arr):
    parts = re.split(r"\n    \{", arr)[1:]
    out = []
    for p in parts:
        out.append("{" + p.rsplit("\n    }", 1)[0])
    return out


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


def main():
    html = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()

    # ---------- 1·2·3: 특정 카드 ----------
    def card_block(cid):
        i = html.index('id: "%s"' % cid)
        return html[i:i + 900]

    de1 = card_block("pack-de-a1-8")
    check("mich mit Freunden zu treffen" in de1, "[1] pack-de-a1-8: 'mich mit Freunden zu treffen' (주어 ich)",
          de1[:200])
    check("sich mit Freunden zu treffen" not in de1, "[1] pack-de-a1-8: 재귀대명사 'sich' 없음",
          "문장에 'sich mit Freunden zu treffen' 이 남아 있다")

    de2 = card_block("pack-de-a2-44")
    check("wird von Tag zu Tag besser" in de2, "[2] pack-de-a2-44: 'von Tag zu Tag'", de2[:200])
    check("vom Tag zu Tag" not in de2, "[2] pack-de-a2-44: 'vom Tag zu Tag' 없음", "")

    tr = card_block("pack-travel-mom-14")
    check("여기서 마실게요" in tr, "[3] pack-travel-mom-14: '여기서 마실게요'", tr[:200])
    check("드시고 갈게요" not in tr, "[3] pack-travel-mom-14: 손님 자신에게 쓴 높임말 없음", "")

    # ---------- 4: 영·미 철자 통일 ----------
    british = ["cancelled", "cancelling", "analysing", "analysed", "analyse", "licence",
               "organise", "organised", "organising", "organisation", "centre", "centres",
               "personalised", "personalise", "grey", "burnt", "colour", "favourite",
               "travelling", "programme", "realise", "recognise", "summarise", "apologise"]
    hits = []
    for w in british:
        for m in re.finditer(r"\b%s\b" % w, html, re.I):
            hits.append((w, html[max(0, m.start() - 40):m.end() + 20].replace("\n", " ")))
    check(not hits, "[4] 영·미 철자 통일: 영국식 표기 0곳", "영국식 표기가 남아 있다: %s" % hits[:4])
    check("canceled" in html and "analyzing" in html and "organize" in html and "personalized" in html,
          "[4] 미국식 표기로 바뀌었다(canceled·analyzing·organize·personalized)", "")

    # ---------- 6·7: full = prompt + 정답 ----------
    gs = objects(js_array(html, "STARTER_GRAMMAR"))
    bad_full = []
    for q in gs:
        qid = field(q, "id")
        prompt = field(q, "prompt") or ""
        full = field(q, "full") or ""
        opts, ans = options_and_answer(q)
        if not opts or ans is None:
            bad_full.append((qid, "options"))
            continue
        filled = prompt.replace("____", opts[ans])
        if filled != full:
            bad_full.append((qid, filled[:60], full[:60]))
        if "  " in prompt:
            bad_full.append((qid, "이중 공백"))
    check(not bad_full, "[6·7] 모든 문제: full = prompt 에 정답을 채운 문장 · 이중 공백 0",
          "어긋난 문제: %s" % bad_full[:4])

    g41 = [q for q in gs if field(q, "id") == "g4-1"][0]
    p41 = field(g41, "prompt") or ""
    f41 = field(g41, "full") or ""
    opts41, ans41 = options_and_answer(g41)
    check(p41.startswith("A:") and "B:" in p41, "[6] g4-1 은 A/B 대화 프롬프트", p41)
    check(f41.startswith("A:") and "B:" in f41 and opts41[ans41] in f41,
          "[6] g4-1 완성 문장에 A·B 발화가 모두 있다", f41)
    check("  " not in p41, "[6] g4-1 프롬프트 이중 공백 없음", p41)

    # ---------- 5: 근접 중복 ----------
    old_pairs = [
        ("All visitors ____ wear safety goggles in this area — it's the rule.",
         "All visitors ____ wear safety goggles in this area — it's a company rule."),
        ("The engineer ____ designed the pump will join the call.",
         "The engineer ____ designed the reactor will join the call."),
        ("The samples were not warm ____ for the reaction to start.",
         "The mixture is not warm ____ for the reaction to start."),
    ]
    prompts = [re.sub(r"\s+", " ", (field(q, "prompt") or "")).strip() for q in gs]
    for a, b in old_pairs:
        left = [p for p in prompts if p in (a, b)]
        check(len(left) == 1, "[5] 근접 중복 쌍 정리: 한 문장만 남음 — %s" % left,
              "두 문장이 함께 남아 있다: %s" % left)

    def toks(s):
        return set(re.findall(r"[a-z']+", s.lower()))

    worst = (0, "", "")
    for i in range(len(gs)):
        ti = toks(prompts[i])
        if not ti:
            continue
        for j in range(i + 1, len(gs)):
            tj = toks(prompts[j])
            if not tj:
                continue
            jac = len(ti & tj) / len(ti | tj)
            if jac > worst[0]:
                worst = (jac, field(gs[i], "id"), field(gs[j], "id"))
    check(worst[0] < 0.65, "[5] 문법 prompt 최대 유사도 < 0.65 (사실상 같은 문제 0쌍)",
          "유사도 %.2f — %s ↔ %s" % worst)

    print("\n%d checks · %d failed" % (CHECKS, len(FAILS)))
    print("ALL PASS" if not FAILS else "%d FAIL" % len(FAILS))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
