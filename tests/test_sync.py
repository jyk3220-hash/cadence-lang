#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_sync.py — Cadence Lang ☁️ 비공개 Gist 동기화, 끝에서 끝까지 (Playwright + 가짜 GitHub API)

확인하는 것
  1  설정이 없으면 API 호출이 없고, 라이브러리에 '기기 간 동기화' 패널이 54px 이상 버튼으로 보인다
  2  토큰만 넣으면 비공개(public:false) Gist를 자동으로 만들고 cadence-lang-sync.json 한 파일만 올린다
  3  학습(단어 평가) → 1.5초 모아서 자동 PATCH, 토큰은 Gist 내용·백업 JSON 어디에도 남지 않는다
  4  두 번째 기기: Gist ID만 붙여 넣으면 문장 카드·단어·문법 진도·학습 기록이 그대로 복원된다
  5  두 기기 합치기: 학습량(reps)은 줄지 않고, 이 기기에만 있던 카드는 지워지지 않는다
  6  잘못된 토큰(401)·없는 Gist(404)는 상태 문구와 안내로 알려 주고, 실패한 설정은 남기지 않는다
  7  360·390·1280 화면에서 가로 넘침 없음, 콘솔 오류 0

Usage:
  python3 tests/test_sync.py [--shots DIR]
"""
import argparse, functools, http.server, json, os, re, socket, sys, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIBS = "/workspace/work/_browser_libs/usr/lib/x86_64-linux-gnu"
if os.path.isdir(LIBS):
    os.environ["LD_LIBRARY_PATH"] = LIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

from playwright.sync_api import sync_playwright

FAILS = []
TOKEN = "ghp_testTOKEN0123456789abcdefghij"
BAD_TOKEN = "ghp_notARealToken0000000000000000"
FILE = "cadence-lang-sync.json"
CORS = {
    "access-control-allow-origin": "*",
    "access-control-allow-methods": "GET,POST,PATCH,OPTIONS",
    "access-control-allow-headers": "authorization, content-type, accept, x-github-api-version",
    "access-control-max-age": "600",
}

CARD = {
    "id": "c-sync-test-1", "videoId": "iG9CE55wbtY", "start": 12.5, "end": 18.2,
    "sentence": "Could you walk me through the numbers?",
    "meaning": "숫자를 하나씩 설명해 주시겠어요?",
    "lang": "en", "title": "Meeting English", "tags": ["meeting"],
    "reps": 0, "interval": 0, "ef": 2.5, "lapses": 0, "due": 0,
    "createdAt": 1700000000000, "lastReviewed": 0, "sample": False, "mastered": False,
}
CARD_B = dict(CARD, id="c-sync-test-b", sentence="Let's circle back to that next week.",
              videoId="XO2ott7VxrU", createdAt=1700000100000)
WORD = {
    "id": "word-sync-test-1", "deck": "custom", "lang": "en", "word": "stakeholder",
    "meaning": "이해관계자", "example": "", "exampleKo": "", "level": "", "tags": [],
    "reps": 2, "interval": 3, "ef": 2.5, "lapses": 0, "due": 1700000000000,
    "createdAt": 1700000000000, "lastReviewed": 1700000000000, "mastered": False, "custom": True,
}
# 단어장 탭은 '아직 안 본 새 단어'만 평가 대상이다 — 학습 기록을 만들어 PATCH가 도는지 보려면 새 단어 하나가 필요하다
NEW_WORD = dict(WORD, id="word-sync-new-1", word="throughput", meaning="처리량",
                reps=0, interval=0, lastReviewed=0, createdAt=1700000200000)
NEW_WORD2 = dict(WORD, id="word-sync-new-2", word="refurbish", meaning="보수하다",
                 reps=0, interval=0, lastReviewed=0, createdAt=1700000300000)
GRAMMAR_ID = "g1-1"
GRAMMAR = {
    "id": GRAMMAR_ID, "unit": "u1", "prompt": "I ____ in this lab since 2021.",
    "options": ["have worked", "work", "worked", "am working"], "answer": 0,
    "full": "I have worked in this lab since 2021.",
    "kr": "나는 2021년부터 이 실험실에서 일해 왔다.",
    "ko": "since 2021처럼 지금까지 이어지는 기간에는 현재완료를 씁니다.",
    "wrongKo": {}, "reps": 3, "interval": 6, "ef": 2.6, "lapses": 0,
    "due": 1700000000000, "createdAt": 1700000000000, "lastReviewed": 1700000000000,
    "mastered": False, "missed": False,
}
DAY = "2026-12-05"


def fail(m):
    FAILS.append(m)
    print("FAIL ", m)


def ok(m):
    print("ok   ", m)


def store(cards=None, with_progress=True):
    return {
        "cards": cards if cards is not None else ([CARD] if with_progress else []),
        "settings": {"speed": 1, "gap": 1.5, "loop": True},
        "dailyLog": {DAY: [CARD["id"]]} if with_progress else {},
        "words": [WORD, NEW_WORD, NEW_WORD2] if with_progress else [],
        "wordLog": {DAY: [WORD["id"]]} if with_progress else {},
        "wordsSeeded": bool(with_progress),
        "wordsSeedVersion": 4 if with_progress else 0,
        "grammar": [GRAMMAR] if with_progress else [],
        "grammarLog": {DAY: [GRAMMAR_ID]} if with_progress else {},
        "grammarSeeded": bool(with_progress),
        "reviewDay": None,
        "hints": {},
        "milestones": {},
        "lastBackupAt": 0,
    }


class Mock:
    """api.github.com 뒤의 비공개 Gist 하나 — 이 앱이 쓰는 만큼만 흉내 낸다."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.content = None
        self.gid = "g1st7f0a2b3c4d5e6f7a8b9c0"
        self.calls = []
        self.gets = 0
        self.patches = 0
        self.posts = 0
        self.created_body = None
        self.auth_seen = set()
        self.reject_tokens = set()

    def files_json(self):
        return {FILE: {"filename": FILE, "size": len(self.content or ""), "truncated": False,
                       "content": self.content or "", "raw_url": ""}}

    def handler(self, route, request):
        m, url = request.method, request.url
        if m == "OPTIONS":
            route.fulfill(status=204, headers=CORS, body="")
            return
        auth = request.headers.get("authorization", "")
        if auth:
            self.auth_seen.add(auth)
        token = auth.replace("Bearer ", "").strip()
        path = re.sub(r"^https://api\.github\.com", "", url).split("?")[0]
        body = None
        if request.post_data:
            try:
                body = json.loads(request.post_data)
            except Exception:
                body = request.post_data
        self.calls.append((m, path, body))
        hdr = dict(CORS)
        hdr["content-type"] = "application/json"

        if token in self.reject_tokens:
            route.fulfill(status=401, headers=hdr, body=json.dumps({"message": "Bad credentials"}))
            return
        if m == "POST" and path == "/gists":
            if not isinstance(body, dict) or body.get("public") is not False:
                route.fulfill(status=422, headers=hdr, body=json.dumps({"message": "public must be false"}))
                return
            self.posts += 1
            self.created_body = body
            self.content = body["files"][FILE]["content"]
            route.fulfill(status=201, headers=hdr,
                          body=json.dumps({"id": self.gid, "public": False, "files": self.files_json()}))
            return
        if path.startswith("/gists/"):
            gid = path.split("/gists/")[1]
            if gid != self.gid:
                route.fulfill(status=404, headers=hdr, body=json.dumps({"message": "Not Found"}))
                return
            if m == "GET":
                self.gets += 1
                route.fulfill(status=200, headers=hdr,
                              body=json.dumps({"id": self.gid, "public": False, "files": self.files_json()}))
                return
            if m == "PATCH":
                self.patches += 1
                self.content = body["files"][FILE]["content"]
                route.fulfill(status=200, headers=hdr,
                              body=json.dumps({"id": self.gid, "public": False, "files": self.files_json()}))
                return
        route.fulfill(status=404, headers=hdr, body=json.dumps({"message": "Not Found"}))

    # ---- helpers -------------------------------------------------------
    def payload(self):
        return json.loads(self.content) if self.content else None

    def state(self):
        return (self.payload() or {}).get("state") or {}

    def find(self, kind, rid):
        for rec in self.state().get(kind) or []:
            if str(rec.get("id")) == rid:
                return rec
        return None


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
        if "Failed to load resource" in txt:      # 가짜 API의 401·404, 썸네일 이미지
            return
        if "ERR_CONNECTION" in txt:               # 유튜브 사전 연결(테스트 환경은 오프라인)
            return
        fail(f"[{tag}] console.error: {txt}")
    page.on("console", on_console)
    page.on("pageerror", lambda e: fail(f"[{tag}] pageerror: {e}"))


def no_overflow(page, tag, where):
    sw = page.evaluate("document.documentElement.scrollWidth")
    iw = page.evaluate("window.innerWidth")
    if sw > iw + 1:
        fail(f"[{tag}] 가로 넘침 at {where}: {sw} > {iw}")


def click(page, sel, **kw):
    page.eval_on_selector(sel, "el=>el.scrollIntoView({block:'center',behavior:'instant'})")
    page.wait_for_timeout(60)
    page.click(sel, **kw)


def open_panel(page, sel):
    """R-03/M-05: 기록 보관(동기화·백업)은 목록 아래 접힌 details — 펼쳐 놓고 쓴다."""
    page.evaluate("s=>{const d=document.querySelector(s); if(d && 'open' in d && !d.open) d.open = true;}", sel)
    page.wait_for_timeout(200)


def local(page, key):
    return page.evaluate("k=>{try{return JSON.parse(localStorage.getItem(k)||'null')}catch(e){return null}}", key)


def wait_stat(page, needle, timeout=9000):
    try:
        page.wait_for_function(
            "n=>{const e=document.querySelector('#syncStat');return e&&e.textContent.includes(n)}",
            arg=needle, timeout=timeout)
        return True
    except Exception:
        return False


def js_str(s):
    # JSON 문자열 표기는 그대로 JS 문자열 리터럴로 쓸 수 있다(따옴표·역슬래시 이스케이프 동일)
    return json.dumps(s, ensure_ascii=False)


def ctx_with(browser, w, h, mock, preload_store=None, sync_cfg=None, mobile=True):
    ctx = browser.new_context(viewport={"width": w, "height": h}, is_mobile=mobile, has_touch=mobile,
                              locale="ko-KR", device_scale_factor=1)
    ctx.route("**/api.github.com/**", mock.handler)
    if preload_store is not None:
        payload = js_str(json.dumps(preload_store, ensure_ascii=False))
        ctx.add_init_script("(function(){try{if(!localStorage.getItem('shadowAnki.v1'))"
                            "localStorage.setItem('shadowAnki.v1', %s)}catch(e){}})()" % payload)
    if sync_cfg is not None:
        payload = js_str(json.dumps(sync_cfg, ensure_ascii=False))
        ctx.add_init_script("(function(){try{localStorage.setItem('cadence-sync-v1', %s)}catch(e){}})()" % payload)
    return ctx


APP = "/index.html"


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

        # ================= 1. 설정 없음 — 로컬 전용 그대로 =================
        mock = Mock()
        tag = "fresh"
        ctx = ctx_with(browser, 390, 844, mock, preload_store=store(with_progress=False))
        page = ctx.new_page()
        watch_console(page, tag)
        page.goto(base + APP, wait_until="domcontentloaded")
        page.wait_for_timeout(900)
        click(page, '.tab[data-tab="library"]')
        page.wait_for_timeout(400)
        if not page.is_visible("#syncPanel"):
            fail("[fresh] 라이브러리에 동기화 패널이 없다")
        else:
            ok("라이브러리에 '다른 기기와 이어서 공부하기' 패널이 보인다")
        open_panel(page, "#syncPanel")
        if "연결 안 됨" not in page.inner_text("#syncStat"):
            fail(f"[fresh] 상태 문구가 '연결 안 됨'이 아니다: {page.inner_text('#syncStat')}")
        if mock.calls:
            fail(f"[fresh] 설정이 없는데 API를 불렀다: {mock.calls}")
        else:
            ok("설정이 없으면 API 호출 0")
        for sel, name in [("#syncConnect", "연결하고 동기화"), ("#syncNow", "지금 동기화"),
                          ("#syncCopy", "Gist ID 복사"), ("#syncOff", "연결 해제"),
                          ("#syncToken", "토큰 입력"), ("#syncGist", "Gist ID 입력")]:
            h = page.evaluate("s=>{const e=document.querySelector(s);return e?Math.round(e.getBoundingClientRect().height):0}", sel)
            if h < 54:
                fail(f"[fresh] {name} 높이 {h}px < 54px")
            else:
                ok(f"{name} 높이 {h}px")
        no_overflow(page, tag, "library 390")
        page.screenshot(path=os.path.join(shots, "cadence-gist-sync-disconnected-390x844.png"))
        ctx.close()

        # ================= 2. 첫 기기 — 토큰만으로 비공개 Gist 생성 =================
        mock.reset()
        tag = "a"
        ctx = ctx_with(browser, 390, 844, mock, preload_store=store())
        page = ctx.new_page()
        watch_console(page, tag)
        page.goto(base + APP, wait_until="domcontentloaded")
        page.wait_for_timeout(900)
        if len(page.query_selector_all(".cardrow")) != 1:
            fail("[a] 미리 넣은 카드가 라이브러리에 안 보인다")
        click(page, '.tab[data-tab="words"]')
        page.wait_for_timeout(600)
        if page.inner_text("#vwWord").strip() != NEW_WORD["word"]:
            fail(f"[a] 단어장 카드가 새 단어가 아니다: {page.inner_text('#vwWord')!r}")
        click(page, '[data-wgrade="good"]')
        page.wait_for_timeout(500)
        rated = [w for w in (local(page, "shadowAnki.v1") or {}).get("words", []) if w.get("lastReviewed")]
        if not rated:
            fail("[a] 단어 평가가 기록되지 않았다")
        else:
            ok("단어 하나 평가(로컬 기록)")
        click(page, '.tab[data-tab="library"]')
        page.wait_for_timeout(300)
        open_panel(page, "#syncPanel")
        page.fill("#syncToken", TOKEN)
        click(page, "#syncConnect")
        if not wait_stat(page, "마지막 동기화"):
            fail(f"[a] 연결 뒤 상태 문구가 갱신되지 않았다: {page.inner_text('#syncStat')}")
        else:
            ok("토큰만 넣고 '연결하고 동기화' → Gist 생성·첫 업로드")
        posts = [c for c in mock.calls if c[0] == "POST"]
        if len(posts) != 1:
            fail(f"[a] POST /gists 횟수 {len(posts)}")
        body = mock.created_body or {}
        if body.get("public") is not False:
            fail("[a] Gist가 public 이다")
        if list((body.get("files") or {}).keys()) != [FILE]:
            fail(f"[a] Gist 파일 이름이 {list((body.get('files') or {}).keys())}")
        else:
            ok(f"비공개 Gist · 파일 {FILE} 하나")
        st = mock.state()
        if not any(c["id"] == CARD["id"] for c in st.get("cards") or []):
            fail("[a] Gist에 문장 카드가 없다")
        g = mock.find("grammar", GRAMMAR_ID)
        if not g or int(g.get("reps") or 0) < 3:
            fail(f"[a] Gist에 문법 진도가 없다: {g}")
        if any(rec.get("prompt") for rec in st.get("grammar") or []):
            fail("[a] 기본 문법 문제 내용까지 올라갔다(진도만 올려야 함)")
        else:
            ok("기본 문법 묶음은 진도만 올린다(내용은 각 기기 것이 그대로)")
        w = mock.find("words", WORD["id"])
        if not w or not w.get("word"):
            fail(f"[a] 사용자가 만든 단어의 내용이 빠졌다: {w}")
        if TOKEN in (mock.content or ""):
            fail("[a] Gist 내용에 토큰이 들어갔다")
        else:
            ok("Gist 내용에 토큰 없음")
        # Gist ID 복사
        click(page, "#syncCopy")
        page.wait_for_timeout(600)
        tcopy = page.inner_text("#toast") if page.query_selector("#toast") else ""
        if "복사" not in tcopy:
            fail(f"[a] Gist ID 복사 안내가 없다: {tcopy!r}")
        else:
            ok("Gist ID 복사 → 안내")
        if (local(page, "cadence-sync-v1") or {}).get("gistId") != mock.gid:
            fail("[a] 복사 뒤 Gist ID 입력칸이 비었다")
        cfg = local(page, "cadence-sync-v1") or {}
        if cfg.get("token") != TOKEN or not cfg.get("gistId"):
            fail(f"[a] cadence-sync-v1 설정이 남지 않았다: {cfg}")
        else:
            ok("cadence-sync-v1 에 토큰·Gist ID 저장")
        # 학습 → 1.5초 모아서 자동 PATCH
        before = mock.patches
        click(page, '.tab[data-tab="words"]')
        page.wait_for_timeout(400)
        if page.inner_text("#vwWord").strip() != NEW_WORD2["word"]:
            fail(f"[a] 두 번째로 평가할 새 단어가 아니다: {page.inner_text('#vwWord')!r}")
        click(page, '[data-wgrade="good"]')
        page.wait_for_timeout(2600)
        if mock.patches == before:
            fail("[a] 학습 뒤 자동 PATCH가 일어나지 않았다")
        else:
            ok(f"학습 → 1.5초 모아서 자동 PATCH ({mock.patches - before}회)")
        # '지금 동기화' — 내려받아 합치고 다시 올린다
        gets_before = mock.gets
        click(page, '.tab[data-tab="library"]')
        page.wait_for_timeout(250)
        click(page, "#syncNow")
        page.wait_for_timeout(1800)
        if mock.gets == gets_before:
            fail("[a] '지금 동기화'가 Gist를 내려받지 않았다")
        else:
            ok("'지금 동기화' → GET으로 합친 뒤 PATCH")
        if "이미 최신 상태" not in (page.inner_text("#toast") if page.query_selector("#toast") else ""):
            fail(f"[a] '지금 동기화' 안내 문구: {page.inner_text('#toast') if page.query_selector('#toast') else None}")
        else:
            ok("'지금 동기화' → '이미 최신 상태예요'")
        # 백업 JSON에 토큰이 없다
        click(page, '.tab[data-tab="library"]')
        page.wait_for_timeout(250)
        try:
            with page.expect_download(timeout=9000) as dl:
                open_panel(page, "#backupPanel")
                click(page, "#exportBtn")
            text = open(dl.value.path(), encoding="utf-8").read()
            if TOKEN in text or "cadence-sync-v1" in text:
                fail("[a] 백업 JSON에 토큰/동기화 설정이 들어갔다")
            else:
                ok("백업 JSON에는 토큰·동기화 설정이 없다")
            data = json.loads(text)
            if not any(c["id"] == CARD["id"] for c in data.get("cards") or []):
                fail("[a] 백업 JSON에 카드가 없다")
        except Exception as e:
            fail(f"[a] 백업 내보내기 실패: {e}")
        no_overflow(page, tag, "library 390")
        cfg_a = local(page, "cadence-sync-v1")
        gist_after_a = mock.content
        # 동기화 패널 스크린샷(390×844): 토스트가 사라진 뒤, 패널 전체가 화면에 들어오게
        page.wait_for_timeout(3200)
        page.evaluate("()=>{const t=document.querySelector('.topbar').getBoundingClientRect().height;"
                      "const r=document.querySelector('#syncPanel').getBoundingClientRect();"
                      "window.scrollTo(0, r.top + window.pageYOffset - t - 8)}")
        page.wait_for_timeout(400)
        page.screenshot(path=os.path.join(shots, "cadence-gist-sync-390x844.png"))
        ok("스크린샷 cadence-gist-sync-390x844.png")
        ctx.close()

        # ================= 3. 두 번째 기기 — Gist ID만으로 복원 =================
        mock.reset()
        mock.content = gist_after_a          # 첫 기기가 올린 그 Gist
        tag = "b"
        ctx = ctx_with(browser, 390, 844, mock, preload_store=store(with_progress=False,
                                                                   cards=[]),
                       sync_cfg={"token": TOKEN, "gistId": mock.gid, "mt": {}, "lastSync": 0})
        page = ctx.new_page()
        watch_console(page, tag)
        page.goto(base + APP, wait_until="domcontentloaded")
        if not wait_stat(page, "마지막 동기화"):
            fail(f"[b] 시작할 때 자동 동기화가 끝나지 않았다: {page.inner_text('#syncStat')}")
        else:
            ok("두 번째 기기: 시작하자마자 Gist에서 내려받아 합침")
        if mock.gets < 1:
            fail("[b] GET /gists 호출이 없다")
        page.wait_for_timeout(400)
        click(page, '.tab[data-tab="library"]')
        page.wait_for_timeout(450)
        rows = page.eval_on_selector_all(".cardrow", "els=>els.map(e=>e.getAttribute('data-id'))")
        if CARD["id"] not in rows:
            fail(f"[b] 문장 카드가 복원되지 않았다: {rows}")
        else:
            ok("문장 카드 복원")
        stb = local(page, "shadowAnki.v1") or {}
        words = {w["id"]: w for w in stb.get("words") or []}
        if int((words.get(WORD["id"]) or {}).get("reps") or 0) < 2:
            fail(f"[b] 사용자 단어 진도가 복원되지 않았다: {words.get(WORD['id'])}")
        else:
            ok("사용자 단어(내용+진도) 복원")
        base_word = [w for w in stb.get("words") or [] if w["id"] == "word-biz-1"]
        if not base_word:
            fail("[b] 기본 단어 묶음이 없다")
        gb = {q["id"]: q for q in stb.get("grammar") or []}
        if int((gb.get(GRAMMAR_ID) or {}).get("reps") or 0) < 3:
            fail(f"[b] 문법 진도가 복원되지 않았다: {gb.get(GRAMMAR_ID)}")
        else:
            ok("문법 진도 복원")
        if CARD["id"] not in ((stb.get("dailyLog") or {}).get(DAY) or []):
            fail(f"[b] 학습 기록(dailyLog)이 복원되지 않았다: {(stb.get('dailyLog') or {}).get(DAY)}")
        else:
            ok("학습 기록(문장 수·연속일) 복원")
        if not gb:
            fail("[b] 문법 묶음이 비었다")
        no_overflow(page, tag, "library 390")
        ctx.close()

        # ================= 4. 두 기기 합치기 — 진도는 줄지 않는다 =================
        mock.reset()
        # Gist: 카드 CARD(진도 reps 0), 단어 WORD
        mock.content = gist_after_a
        tag = "merge"
        # 이 기기에는 다른 카드(CARD_B)만 있고, WORD 는 더 많이 학습한 상태(reps 5)
        w_more = dict(WORD, reps=5, lastReviewed=1800000000000, interval=10)
        ctx = ctx_with(browser, 390, 844, mock,
                       preload_store=store(cards=[CARD_B], with_progress=False),
                       sync_cfg={"token": TOKEN, "gistId": mock.gid, "mt": {}, "lastSync": 0})
        page = ctx.new_page()
        watch_console(page, tag)
        page.goto(base + APP, wait_until="domcontentloaded")
        page.wait_for_timeout(300)
        # 로컬 단어 WORD 를 더 많이 학습한 기록으로 바꿔 둔다(같은 id, 다른 진도)
        page.evaluate("""w=>{
            const k='shadowAnki.v1';
            const st=JSON.parse(localStorage.getItem(k));
            const i=st.words.findIndex(x=>x.id===w.id);
            if(i>=0) st.words[i]=Object.assign({}, st.words[i], w); else st.words.push(w);
            localStorage.setItem(k, JSON.stringify(st));
        }""", w_more)
        # 새로고침 → 시작 동기화가 Gist와 합친다
        page.reload(wait_until="domcontentloaded")
        if not wait_stat(page, "마지막 동기화"):
            fail(f"[merge] 시작 동기화 실패: {page.inner_text('#syncStat')}")
        page.wait_for_timeout(500)
        stm = local(page, "shadowAnki.v1") or {}
        ids = [c["id"] for c in stm.get("cards") or []]
        if CARD["id"] not in ids or CARD_B["id"] not in ids:
            fail(f"[merge] 두 기기 카드가 합쳐지지 않았다: {ids}")
        else:
            ok("두 기기 문장 카드 합치기")
        wm = {w["id"]: w for w in stm.get("words") or []}.get(WORD["id"]) or {}
        if int(wm.get("reps") or 0) < 5:
            fail(f"[merge] 더 많이 학습한 쪽(reps 5)이 살아남지 않았다: {wm}")
        else:
            ok("학습량(reps)은 줄지 않는다")
        g_now = mock.find("cards", CARD_B["id"])
        if not g_now:
            fail("[merge] 이 기기에만 있던 카드가 Gist로 올라가지 않았다")
        else:
            ok("이 기기에만 있던 카드도 Gist에 올라간다")
        ctx.close()

        # ================= 5. 지운 카드도 다른 기기에서 사라진다 =================
        both = json.loads(gist_after_a)
        both["state"]["cards"] = [CARD, CARD_B]
        mock.reset()
        mock.content = json.dumps(both, ensure_ascii=False)
        tag = "del"
        ctx = ctx_with(browser, 390, 844, mock, preload_store=store(cards=[CARD, CARD_B]),
                       sync_cfg={"token": TOKEN, "gistId": mock.gid, "mt": {}, "lastSync": 0})
        page = ctx.new_page()
        watch_console(page, tag)
        page.on("dialog", lambda d: d.accept())
        page.goto(base + APP, wait_until="domcontentloaded")
        wait_stat(page, "마지막 동기화")
        click(page, '.tab[data-tab="library"]')
        page.wait_for_timeout(400)
        click(page, '.cardrow[data-id="%s"] [data-act="delete"]' % CARD["id"])
        page.wait_for_timeout(2600)
        st = mock.state()
        ids = [c["id"] for c in st.get("cards") or []]
        if CARD["id"] in ids:
            fail(f"[del] 지운 카드가 Gist에 남았다: {ids}")
        else:
            ok("카드를 지우면 Gist에서도 빠진다")
        gist_after_del = mock.content
        ctx.close()

        # 다른 기기에서도 그 카드가 사라진다
        mock.reset()
        mock.content = gist_after_del
        ctx = ctx_with(browser, 390, 844, mock, preload_store=store(cards=[CARD, CARD_B]),
                       sync_cfg={"token": TOKEN, "gistId": mock.gid, "mt": {}, "lastSync": 0})
        page = ctx.new_page()
        watch_console(page, "del2")
        page.goto(base + APP, wait_until="domcontentloaded")
        wait_stat(page, "마지막 동기화")
        page.wait_for_timeout(500)
        ids = [c["id"] for c in (local(page, "shadowAnki.v1") or {}).get("cards") or []]
        if CARD["id"] in ids:
            fail(f"[del2] 저쪽에서 지운 카드가 되살아났다: {ids}")
        else:
            ok("저쪽에서 지운 카드는 이 기기에서도 빠진다")
        if CARD_B["id"] not in ids:
            fail(f"[del2] 남아 있어야 할 카드가 사라졌다: {ids}")
        ctx.close()

        # ================= 6. 잘못된 토큰 / 없는 Gist =================
        mock.reset()
        mock.reject_tokens.add(BAD_TOKEN)
        tag = "bad"
        ctx = ctx_with(browser, 390, 844, mock, preload_store=store(with_progress=False))
        page = ctx.new_page()
        watch_console(page, tag)
        page.goto(base + APP, wait_until="domcontentloaded")
        page.wait_for_timeout(800)
        click(page, '.tab[data-tab="library"]')
        page.wait_for_timeout(300)
        open_panel(page, "#syncPanel")
        page.fill("#syncToken", BAD_TOKEN)
        click(page, "#syncConnect")
        if not wait_stat(page, "연결 실패"):
            fail(f"[bad] 잘못된 토큰인데 실패 상태가 아니다: {page.inner_text('#syncStat')}")
        else:
            ok("잘못된 토큰(401) → 상태 '연결 실패'")
        tip = page.get_attribute("#syncStat", "title") or ""
        toast = page.inner_text("#toast") if page.query_selector("#toast") else ""
        if "토큰" not in tip and "토큰" not in toast:
            fail(f"[bad] 토큰 문제를 안내하지 않는다 (title={tip!r}, toast={toast!r})")
        else:
            ok("토큰이 올바르지 않다는 안내")
        cfg = local(page, "cadence-sync-v1") or {}
        if cfg.get("token"):
            fail(f"[bad] 실패한 연결이 설정으로 남았다: {cfg}")
        else:
            ok("실패한 연결은 저장하지 않는다")
        ctx.close()

        # 없는 Gist ID(404) — 토큰은 정상
        mock.reject_tokens.clear()
        ctx = ctx_with(browser, 390, 844, mock, preload_store=store(with_progress=False))
        page = ctx.new_page()
        watch_console(page, "bad404")
        page.goto(base + APP, wait_until="domcontentloaded")
        page.wait_for_timeout(800)
        click(page, '.tab[data-tab="library"]')
        page.wait_for_timeout(300)
        open_panel(page, "#syncPanel")
        page.fill("#syncToken", TOKEN)
        page.fill("#syncGist", "deadbeefdeadbeefdeadbeefdeadbeef")
        click(page, "#syncConnect")
        page.wait_for_timeout(1800)
        tip = page.get_attribute("#syncStat", "title") or ""
        toast = page.inner_text("#toast") if page.query_selector("#toast") else ""
        if "찾을 수 없" not in tip and "찾을 수 없" not in toast:
            fail(f"[bad] 없는 Gist 안내가 없다: title={tip!r}, toast={toast!r}")
        else:
            ok("없는 Gist(404) → 'Gist를 찾을 수 없어요'")
        cfg = local(page, "cadence-sync-v1") or {}
        if cfg.get("gistId"):
            fail(f"[bad] 실패한 Gist ID가 남았다: {cfg}")
        ctx.close()

        # ================= 7. 연결 해제 =================
        mock.reset()
        mock.content = gist_after_a
        tag = "off"
        ctx = ctx_with(browser, 390, 844, mock, preload_store=store(),
                       sync_cfg={"token": TOKEN, "gistId": mock.gid, "mt": {}, "lastSync": 0})
        page = ctx.new_page()
        watch_console(page, tag)
        page.on("dialog", lambda d: d.accept())
        page.goto(base + APP, wait_until="domcontentloaded")
        wait_stat(page, "마지막 동기화")
        click(page, '.tab[data-tab="library"]')
        page.wait_for_timeout(300)
        open_panel(page, "#syncPanel")
        click(page, "#syncOff")
        page.wait_for_timeout(500)
        cfg = local(page, "cadence-sync-v1") or {}
        if cfg.get("token") or cfg.get("gistId"):
            fail(f"[off] 연결 해제 뒤에도 설정이 남았다: {cfg}")
        else:
            ok("연결 해제 → 토큰·Gist ID 삭제")
        if "연결 안 됨" not in page.inner_text("#syncStat"):
            fail(f"[off] 해제 뒤 상태 문구: {page.inner_text('#syncStat')}")
        if len(page.query_selector_all(".cardrow")) != 1:
            fail("[off] 해제 뒤 학습 기록이 화면에서 사라졌다")
        else:
            ok("해제해도 학습 기록은 이 기기에 그대로")
        ctx.close()

        # ================= 8. 360·1280 레이아웃 =================
        for w, h, mobile in [(360, 780, True), (1280, 900, False)]:
            mock.reset()
            tag = "vp%d" % w
            ctx = ctx_with(browser, w, h, mock, preload_store=store(),
                           sync_cfg={"token": TOKEN, "gistId": mock.gid, "mt": {}, "lastSync": 0},
                           mobile=mobile)
            mock.content = gist_after_a
            page = ctx.new_page()
            watch_console(page, tag)
            page.goto(base + APP, wait_until="domcontentloaded")
            wait_stat(page, "마지막 동기화")
            click(page, '.tab[data-tab="library"]')
            page.wait_for_timeout(500)
            open_panel(page, "#syncPanel")
            no_overflow(page, tag, "library %d" % w)
            panel_w = page.eval_on_selector("#syncPanel", "el=>Math.round(el.getBoundingClientRect().width)")
            if panel_w <= 0 or panel_w > w:
                fail(f"[{tag}] 동기화 패널 폭 {panel_w} (화면 {w})")
            else:
                ok("%dpx 화면: 가로 넘침 없음 · 패널 폭 %d" % (w, panel_w))
            ctx.close()

        browser.close()

    srv.stop()
    if FAILS:
        print("\n%d FAIL" % len(FAILS))
        sys.exit(1)
    print("\nALL PASS")


if __name__ == "__main__":
    main()
