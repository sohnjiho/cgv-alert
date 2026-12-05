#!/usr/bin/env python3
"""
나만의 CGV 예매 오픈 알림 봇 v2 (알림 전용 — 예매는 직접 하세요)

텔레그램 버튼으로 조건을 등록하면 계속 지켜보다가 알려 줍니다.
- 버튼 메뉴: ➕ 알림 추가 / 📋 내 알림 / 🔍 지금 확인 / 🩺 상태 / 🔄 업데이트 / ❓ 도움말
- 업데이트: 🔄 버튼을 누르면 GitHub(sohnjiho/cgv-alert)에서 새 버전을 받아 스스로 재시작
- 토큰은 처음 실행할 때 검은 창에 한 번만 입력 (config.json에 저장, PC 밖으로 나가지 않음)

필요한 것: Python 3.8+ (추가 설치 없음). 실행은 run.bat으로.
"""

import json
import os
import re
import sys
import time
import uuid
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

VERSION = "2.1.0"
REPO_RAW = "https://raw.githubusercontent.com/sohnjiho/cgv-alert/main/"
UPDATE_FILES = ["cgv_bot.py", "seats.json"]
RESTART_CODE = 3

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(HERE, "config.json")
WATCH_FILE = os.path.join(HERE, "watches.json")
SEATS_FILE = os.path.join(HERE, "seats.json")

API = "https://cgv.co.kr/api/v1/booking"
CO_CD = "A420"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://cgv.co.kr/cnm/movieBook/cinema",
}
HALL_BTNS = [("전체", ""), ("SCREENX", "SCREENX"), ("4DX", "4DX"),
             ("IMAX", "IMAX"), ("돌비", "DOLBY"), ("일반관", "2D")]
HALL_WORDS = {"SCREENX": "SCREENX", "스크린X": "SCREENX", "스크린엑스": "SCREENX", "4DX": "4DX",
              "IMAX": "IMAX", "아이맥스": "IMAX", "DOLBY": "DOLBY", "돌비": "DOLBY",
              "일반": "2D", "일반관": "2D", "2D": "2D"}
TIME_BTNS = [("종일", "0000", "3000"), ("오전", "0000", "1200"), ("오후", "1200", "1800"),
             ("저녁", "1800", "2400"), ("심야", "2200", "3000")]
WEEK = "월화수목금토일"

MENU = {"keyboard": [["➕ 알림 추가", "📋 내 알림"], ["🔍 지금 확인", "🩺 상태"],
                     ["🔄 업데이트", "❓ 도움말"]],
        "resize_keyboard": True, "is_persistent": True}

HELP = (
    "🎬 CGV 알림 봇 사용법\n\n"
    "➕ 알림 추가: 극장 → 날짜 → 영화 → 상영관 → 인원 → 시간대 순서로 버튼을 누르면 등록돼요.\n"
    "📋 내 알림: 등록한 목록. 🗑 버튼으로 삭제.\n"
    "🔍 지금 확인: 등록한 조건의 남은 좌석을 바로 보여줘요.\n"
    "🩺 상태: 봇이 잘 돌아가는지 확인.\n"
    "🔄 업데이트: 새 기능이 올라오면 눌러 주세요. 알아서 재시작해요.\n\n"
    "알림이 오는 때\n"
    "① 날짜가 열렸을 때 ② 인원 이상 남은 회차가 열렸을 때 ③ 매진됐던 회차에 취소표가 생겼을 때\n\n"
    "※ 남은 좌석 수만 알려줘요. 붙어 있는 자리인지는 배치도에서 확인하세요. 예매는 직접!\n"
    "※ 날짜·시간대는 여러 개 골라도 돼요. 그중 하나라도 열리면 알려 드려요.\n"
    "※ 글로 등록도 돼요: /add 광교 12/24,12/25 어벤져스 SCREENX 2명 오후,저녁"
)

CFG = {}
STATE = {"started": time.time(), "last_check": None, "last_ok": None, "fails": 0,
         "alerted_fail": False, "offset": None}
SESSIONS = {}  # 버튼 등록 진행 상태


def log(msg):
    print(f"[{datetime.now():%m-%d %H:%M:%S}] {msg}", flush=True)


def http_json(url, data=None, timeout=20, headers=None):
    req = urllib.request.Request(url, data=data, headers=headers or HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


# ───────── 처음 설정 ─────────
def setup_config():
    cfg = load_json(CONFIG_FILE, {})
    if cfg.get("token") and cfg.get("chat_id"):
        return cfg
    print("\n=== 처음 한 번만 설정해요 ===")
    print("텔레그램 토큰을 붙여넣고 엔터 (마우스 우클릭 또는 Ctrl+V로 붙여넣기):")
    cfg["token"] = input("> ").strip()
    print("텔레그램 chat id(@userinfobot이 알려준 숫자)를 입력하고 엔터:")
    cfg["chat_id"] = input("> ").strip()
    cfg.setdefault("interval_sec", 60)
    save_json(CONFIG_FILE, cfg)
    print("저장했어요. 다음부터는 묻지 않아요. (바꾸려면 config.json을 지우고 다시 실행)\n")
    return cfg


def disable_quick_edit():
    """창 안을 클릭해도 프로그램이 멈추지 않게 (Windows)"""
    if os.name != "nt":
        return
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.GetStdHandle(-10)
        mode = ctypes.c_uint32()
        if k.GetConsoleMode(h, ctypes.byref(mode)):
            k.SetConsoleMode(h, (mode.value & ~0x0040) | 0x0080)
    except Exception:
        pass


# ───────── 텔레그램 ─────────
def tg(method, **params):
    for k, v in list(params.items()):
        if isinstance(v, (dict, list)):
            params[k] = json.dumps(v, ensure_ascii=False)
    data = urllib.parse.urlencode(params).encode()
    return http_json(f"https://api.telegram.org/bot{CFG['token']}/{method}", data=data,
                     timeout=int(params.get("timeout", 0)) + 20, headers={"User-Agent": "cgv-bot"})


def send(text, markup=None):
    try:
        p = {"chat_id": CFG["chat_id"], "text": text}
        if markup:
            p["reply_markup"] = markup
        tg("sendMessage", **p)
        log("보냄: " + text.replace("\n", " | ")[:120])
    except Exception as e:
        log(f"텔레그램 전송 오류: {e}")


def edit(msg_id, text, markup=None):
    try:
        p = {"chat_id": CFG["chat_id"], "message_id": msg_id, "text": text}
        if markup:
            p["reply_markup"] = markup
        tg("editMessageText", **p)
    except Exception:
        send(text, markup)


def ikb(rows):
    return {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in rows]}


def chunk(items, n):
    return [items[i:i + n] for i in range(0, len(items), n)]


# ───────── CGV ─────────
_site_cache = {}


def _walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def find_sites(keyword):
    if keyword in _site_cache:
        return _site_cache[keyword]
    q = urllib.parse.urlencode({"coCd": CO_CD, "lntd": "127.1138", "lttd": "37.3677", "srchKwrd": keyword})
    found = {}
    for url in (f"{API}/searchRegnList?{q}",
                f"https://cgv.co.kr/api/v1/content/site/searchAllRegionAndSite?coCd={CO_CD}"):
        try:
            data = http_json(url)
        except Exception as e:
            log(f"극장 검색 오류: {e}")
            continue
        for d in _walk(data):
            no, nm = d.get("siteNo"), d.get("siteNm")
            if no and nm:
                found[str(no)] = str(nm)
        if found:
            break
    kw = keyword.replace(" ", "").replace("CGV", "").upper()
    hits = [(no, nm) for no, nm in found.items() if kw in nm.replace(" ", "").upper()]
    exact = [h for h in hits if h[1].replace("CGV", "").replace(" ", "").upper() == kw]
    hits = exact or sorted(hits, key=lambda h: len(h[1]))
    _site_cache[keyword] = hits
    return hits


def open_dates(site_no):
    q = urllib.parse.urlencode({"coCd": CO_CD, "siteNo": site_no})
    return [d["scnYmd"] for d in (http_json(f"{API}/searchSiteScnscYmdListBySite?{q}").get("data") or [])]


def schedule(site_no, ymd):
    q = urllib.parse.urlencode({"coCd": CO_CD, "siteNo": site_no, "scnYmd": ymd, "rtctlScopCd": "08"})
    return http_json(f"{API}/searchMovScnInfo?{q}").get("data") or []


def movies_at(site_no):
    """극장에서 상영 중/예정인 영화 이름 목록 (가장 최근 열린 날짜 기준)"""
    names = []
    dates = open_dates(site_no)
    for ymd in dates[-1:] + dates[:1]:
        for x in schedule(site_no, ymd):
            n = x.get("movNm") or x.get("prodNm")
            if n and n not in names:
                names.append(n)
    return names


def kind_of(x):
    return f'{x.get("movkndDsplNm") or ""} {x.get("scnsNm") or ""}'.upper()


def get_ranges(w):
    return w.get("ranges") or [[w.get("from", "0000"), w.get("to", "3000")]]


def range_name(a, b):
    return next((n for n, x, y in TIME_BTNS if (x, y) == (a, b)), f"{a[:2]}~{b[:2]}시")


def showtimes(w):
    out = []
    ranges = get_ranges(w)
    for x in schedule(w["site_no"], w["date"]):
        name = x.get("movNm") or x.get("prodNm") or ""
        kind = kind_of(x)
        start = x.get("scnsrtTm") or ""
        if w["movie"].replace(" ", "") not in name.replace(" ", ""):
            continue
        if w["hall"] == "2D":
            if any(h in kind for h in ("SCREENX", "4DX", "IMAX", "DOLBY", "SOUNDX")):
                continue
        elif w["hall"] and w["hall"] not in kind:
            continue
        if not any(a <= start < b for a, b in ranges):
            continue
        out.append({"key": f'{x.get("scnsNo")}-{x.get("scnSseq")}',
                    "start": f"{start[:2]}:{start[2:]}", "hall": x.get("scnsNm") or "",
                    "free": int(x.get("frSeatCnt") or 0), "total": int(x.get("stcnt") or 0)})
    return sorted(out, key=lambda s: s["start"])


# ───────── 좌석 추천 ─────────
def seat_tip(site_nm, hall):
    seats = load_json(SEATS_FILE, {})
    site = (seats.get("sites") or {}).get(site_nm, {})
    gen = seats.get("general") or {}
    keys = [hall] if hall else ["SCREENX", "IMAX", "4DX", "DOLBY"]
    tips = [site[k] for k in keys if k in site] or [gen[k] for k in keys[:1] if k in gen]
    return "💺 좌석 추천\n" + "\n".join(tips) if tips else ""


# ───────── 감시 목록 ─────────
def label(w):
    t = "+".join(range_name(a, b) for a, b in get_ranges(w))
    hall = next((n for n, v in HALL_BTNS if v == w["hall"]), w["hall"])
    return f'{w["site_nm"]} {w["date"][4:6]}/{w["date"][6:]} {w["movie"]} {hall} {w["people"]}명 {t}'


def fmt(shows):
    return "\n".join(f'• {s["start"]} {s["hall"]}  남은 {s["free"]}/{s["total"]}석' for s in shows)


def new_watch(site_no, site_nm, date, movie, hall="", people=1, ranges=None):
    return {"id": uuid.uuid4().hex[:6], "site_no": site_no, "site_nm": site_nm, "date": date,
            "movie": movie, "hall": hall, "people": people, "ranges": ranges or [["0000", "3000"]],
            "date_open": False, "seats": {}}


def check(w):
    msgs = []
    if w["date"] not in open_dates(w["site_no"]):
        return msgs
    shows = showtimes(w)
    if not shows:
        if not w["date_open"]:
            msgs.append(f"📅 날짜 열림: {label(w)}\n아직 조건에 맞는 회차는 없어요. 계속 지켜볼게요.")
            w["date_open"] = True
        return msgs
    w["date_open"] = True
    need, prev = w["people"], w["seats"]
    ok_now = [s for s in shows if s["free"] >= need]
    if not prev:
        if ok_now:
            tip = seat_tip(w["site_nm"], w["hall"])
            msgs.append(f"🎬 예매 열림! {label(w)}\n{fmt(ok_now)}\n\n"
                        f"CGV 앱 → 극장별 예매 → {w['site_nm']} → {int(w['date'][6:])}일\n\n{tip}")
        else:
            msgs.append(f"😢 회차는 열렸는데 {need}석 이상 남은 회차가 없어요: {label(w)}\n취소표가 생기면 알려 드릴게요.")
    else:
        back = [s for s in ok_now if prev.get(s["key"], 0) < need]
        if back:
            msgs.append(f"🔁 좌석 생김(취소표) {label(w)}\n{fmt(back)}")
    w["seats"] = {s["key"]: s["free"] for s in shows}
    return msgs


def run_checks(ws, verbose=False):
    STATE["last_check"] = time.time()
    ok = True
    for w in list(ws):
        if w["date"] < datetime.now().strftime("%Y%m%d"):
            ws.remove(w)
            send(f"⌛ 날짜가 지나서 알림을 정리했어요: {label(w)}")
            continue
        try:
            for m in check(w):
                send(m)
            if verbose:
                shows = showtimes(w) if w["date_open"] else []
                send(f"🔍 {label(w)}\n" + (fmt(shows) if shows else "아직 안 열림"))
        except Exception as e:
            ok = False
            log(f"확인 오류(다음에 다시 시도): {label(w)} | {e}")
    save_json(WATCH_FILE, ws)
    if ok:
        STATE["last_ok"] = time.time()
        if STATE["alerted_fail"]:
            send("✅ CGV 확인이 다시 정상으로 돌아왔어요.")
        STATE["fails"], STATE["alerted_fail"] = 0, False
    else:
        STATE["fails"] += 1
        if STATE["fails"] >= 5 and not STATE["alerted_fail"]:
            send("⚠️ CGV 확인이 5번 연속 실패했어요. 인터넷 연결을 확인해 주세요. "
                 "계속되면 CGV가 바뀐 것일 수 있으니 Claude에게 알려 주세요.")
            STATE["alerted_fail"] = True
    if verbose and not ws:
        send("등록된 알림이 없어요. ➕ 알림 추가를 눌러 보세요.")
    log(f"확인 완료: {len(ws)}건" + ("" if ok else " (오류 있음)"))


# ───────── 상태 · 업데이트 ─────────
def ago(t):
    if not t:
        return "아직 없음"
    s = int(time.time() - t)
    return f"{s}초 전" if s < 60 else f"{s // 60}분 전" if s < 3600 else f"{s // 3600}시간 전"


def status_text(ws):
    up = int(time.time() - STATE["started"])
    health = "정상" if STATE["fails"] == 0 else f"오류 {STATE['fails']}회 연속"
    return (f"🩺 봇 상태: {health}\n"
            f"• 버전 {VERSION}\n• 켜진 지 {up // 86400}일 {up % 86400 // 3600}시간 {up % 3600 // 60}분\n"
            f"• 마지막 확인 {ago(STATE['last_check'])} (성공 {ago(STATE['last_ok'])})\n"
            f"• 확인 주기 {CFG['interval_sec']}초 · 감시 {len(ws)}건")


def do_update():
    new = {}
    for f in UPDATE_FILES:
        req = urllib.request.Request(REPO_RAW + f + f"?t={int(time.time())}", headers={"User-Agent": "cgv-bot"})
        with urllib.request.urlopen(req, timeout=30) as r:
            new[f] = r.read()
    code = new["cgv_bot.py"].decode("utf-8")
    compile(code, "cgv_bot.py", "exec")          # 깨진 파일이면 여기서 중단
    json.loads(new["seats.json"].decode("utf-8"))
    m = re.search(r'VERSION = "([^"]+)"', code)
    ver = m.group(1) if m else "?"
    if ver == VERSION:
        with open(SEATS_FILE, "wb") as fh:
            fh.write(new["seats.json"])
        return False, ver
    for f, b in new.items():
        with open(os.path.join(HERE, f + ".new"), "wb") as fh:
            fh.write(b)
        os.replace(os.path.join(HERE, f + ".new"), os.path.join(HERE, f))
    return True, ver


def ack_updates():
    """재시작 전에 받은 메시지를 '처리 완료'로 표시 (재시작 후 같은 명령 반복 방지)"""
    if STATE["offset"]:
        try:
            tg("getUpdates", offset=STATE["offset"], timeout=0)
        except Exception:
            pass


# ───────── 버튼 등록 마법사 ─────────
def date_buttons(s):
    if "opened" not in s:
        try:
            s["opened"] = open_dates(s["site_no"])
        except Exception:
            s["opened"] = []
    today = datetime.now()
    btns = []
    for i in range(28):
        d = today + timedelta(days=i)
        ymd = d.strftime("%Y%m%d")
        mark = ("✔️" if ymd in s["dates"] else "") + ("✅" if ymd in s["opened"] else "")
        btns.append((f"{mark}{d.month}/{d.day}({WEEK[d.weekday()]})", f"d:{ymd}"))
    rows = chunk(btns, 4)
    n = len(s["dates"])
    rows.append([(f"다음 ▶ ({n}일 선택됨)" if n else "날짜를 눌러 고르세요 (여러 개 가능)", "dn")])
    return ikb(rows)


def date_text(s):
    picked = ", ".join(f"{int(d[4:6])}/{int(d[6:])}" for d in sorted(s["dates"])) or "없음"
    return (f"🏢 {s['site_nm']}\n📅 날짜를 고르세요. 여러 개 골라도 돼요.\n"
            f"(✅ 이미 예매 열림 · ✔️ 선택함 · 다시 누르면 취소)\n선택: {picked}")


def time_buttons(s):
    rows = []
    for row in (TIME_BTNS[:3], TIME_BTNS[3:]):
        rows.append([(("✔️" if [a, b] in s["ranges"] else "") + n, f"r:{a}-{b}") for n, a, b in row])
    n = len(s["ranges"])
    rows.append([(f"다음 ▶ ({n}개 선택됨)" if n else "시간대를 눌러 고르세요 (여러 개 가능)", "rn")])
    return ikb(rows)


def wizard_start():
    SESSIONS["w"] = {"step": "site"}
    recent = []
    for w in load_json(WATCH_FILE, []):
        if (w["site_nm"], w["site_no"]) not in recent:
            recent.append((w["site_nm"], w["site_no"]))
    markup = ikb(chunk([(nm, f"t:{no}") for nm, no in recent[-6:]], 2)) if recent else None
    send("🏢 극장 이름을 입력해 주세요. (예: 광교, 용산아이파크몰, 오리)"
         + ("\n최근 극장은 아래 버튼으로 골라도 돼요." if recent else ""), markup)


def wizard_site_chosen(site_no, site_nm, msg_id=None):
    s = SESSIONS["w"]
    s.update(step="date", site_no=site_no, site_nm=site_nm, dates=[], ranges=[])
    s.pop("opened", None)
    mk = date_buttons(s)
    (edit(msg_id, date_text(s), mk) if msg_id else send(date_text(s), mk))


def wizard_text(text):
    s = SESSIONS.get("w")
    if not s:
        return False
    if s["step"] == "site":
        hits = find_sites(text.strip())
        if not hits:
            send("⚠️ 그 이름의 CGV를 못 찾았어요. CGV 앱에 나오는 지점 이름으로 다시 입력해 주세요.")
        elif len(hits) == 1:
            wizard_site_chosen(*hits[0])
        else:
            s["cands"] = dict(hits[:10])
            send("여러 곳이 나왔어요. 골라 주세요.", ikb(chunk([(nm, f"t:{no}") for no, nm in hits[:10]], 2)))
        return True
    if s["step"] == "movie_text":
        s["movie"] = text.strip()
        ask_hall()
        return True
    return False


def ask_movie(msg_id):
    s = SESSIONS["w"]
    try:
        names = movies_at(s["site_no"])
    except Exception:
        names = []
    s["movies"] = names[:12]
    rows = chunk([(n[:20], f"m:{i}") for i, n in enumerate(s["movies"])], 2)
    rows.append([("✏️ 직접 입력 (아직 없는 영화)", "m:x")])
    days = ", ".join(f"{int(d[4:6])}/{int(d[6:])}" for d in sorted(s["dates"]))
    edit(msg_id, f"🏢 {s['site_nm']} · 📅 {days}\n🎬 영화를 고르세요.", ikb(rows))
    s["step"] = "movie"
    s["msg"] = msg_id


def ask_hall(msg_id=None):
    s = SESSIONS["w"]
    s["step"] = "hall"
    text = f"🎬 {s['movie']}\n🎞 상영관을 고르세요."
    mk = ikb(chunk([(n, f"h:{v}") for n, v in HALL_BTNS], 3))
    (edit(msg_id, text, mk) if msg_id else send(text, mk))


def wizard_callback(data, msg_id):
    s = SESSIONS.get("w")
    if data.startswith("t:"):
        if not s:
            SESSIONS["w"] = s = {"step": "site"}
        no = data[2:]
        nm = (s.get("cands") or {}).get(no) or next(
            (w["site_nm"] for w in load_json(WATCH_FILE, []) if w["site_no"] == no), no)
        wizard_site_chosen(no, nm, msg_id)
        return
    if not s:
        edit(msg_id, "이 버튼은 만료됐어요. ➕ 알림 추가를 다시 눌러 주세요.")
        return
    if data.startswith("d:"):
        d = data[2:]
        s["dates"].remove(d) if d in s["dates"] else s["dates"].append(d)
        edit(msg_id, date_text(s), date_buttons(s))
    elif data == "dn":
        if not s.get("dates"):
            return
        ask_movie(msg_id)
    elif data == "m:x":
        s["step"] = "movie_text"
        edit(msg_id, "✏️ 영화 이름(일부만 써도 돼요)을 입력해 주세요. 예: 어벤져스")
    elif data.startswith("m:"):
        s["movie"] = s["movies"][int(data[2:])]
        ask_hall(msg_id)
    elif data.startswith("h:"):
        s["hall"] = data[2:]
        s["step"] = "people"
        edit(msg_id, f"🎬 {s['movie']} · 🎞 {next(n for n, v in HALL_BTNS if v == s['hall'])}\n👥 몇 명이서 보세요?",
             ikb([[(f"{i}명", f"p:{i}") for i in range(1, 5)], [(f"{i}명", f"p:{i}") for i in range(5, 9)]]))
    elif data.startswith("p:"):
        s["people"] = int(data[2:])
        s["step"] = "time"
        edit(msg_id, f"👥 {s['people']}명\n🕐 시간대를 고르세요. 여러 개 골라도 돼요. (✔️ 선택함)", time_buttons(s))
    elif data.startswith("r:"):
        r = data[2:].split("-")
        if r == ["0000", "3000"]:
            s["ranges"] = [] if r in s["ranges"] else [r]
        else:
            s["ranges"] = [x for x in s["ranges"] if x != ["0000", "3000"]]
            s["ranges"].remove(r) if r in s["ranges"] else s["ranges"].append(r)
        s["ranges"].sort()
        edit(msg_id, f"👥 {s['people']}명\n🕐 시간대를 고르세요. 여러 개 골라도 돼요. (✔️ 선택함)", time_buttons(s))
    elif data == "rn":
        if not s.get("ranges"):
            return
        s["pending"] = [new_watch(s["site_no"], s["site_nm"], d, s["movie"], s["hall"], s["people"], s["ranges"])
                        for d in sorted(s["dates"])]
        edit(msg_id, "이대로 등록할까요?\n\n" + "\n".join(label(w) for w in s["pending"]),
             ikb([[("✅ 등록", "ok"), ("❌ 취소", "no")]]))
    elif data == "ok" and s.get("pending"):
        ws = load_json(WATCH_FILE, [])
        new = s["pending"]
        ws.extend(new)
        save_json(WATCH_FILE, ws)
        SESSIONS.pop("w", None)
        edit(msg_id, f"✅ {len(new)}건 등록했어요!\n" + "\n".join(label(w) for w in new)
             + f"\n{CFG['interval_sec']}초마다 확인할게요.")
        w = new[0]
        tip = seat_tip(w["site_nm"], w["hall"])
        if tip:
            send(tip)
        return "added"
    elif data == "no":
        SESSIONS.pop("w", None)
        edit(msg_id, "취소했어요.")


# ───────── 텍스트 명령 (/add) ─────────
def parse_date(tok):
    m = re.fullmatch(r"(\d{1,2})[/.\-월](\d{1,2})일?", tok)
    if m:
        tok = f"{int(m.group(1))}{int(m.group(2)):02d}"
    t = tok.replace("/", "").replace("-", "").replace(".", "")
    if not t.isdigit():
        return None
    if len(t) == 8:
        return t
    if len(t) in (3, 4):
        now = datetime.now()
        mo, d = int(t[:-2]), int(t[-2:])
        y = now.year + (1 if (mo, d) < (now.month, now.day) else 0)
        return f"{y}{mo:02d}{d:02d}"
    return None


def parse_add(args):
    toks = args.split()
    if len(toks) < 3:
        return None, "형식: /add 극장 날짜 영화 [상영관] [인원] [시간대]\n버튼으로 하려면 ➕ 알림 추가를 누르세요."
    dates = [parse_date(x) for x in toks[1].split(",") if x]
    if not dates or None in dates:
        return None, f"날짜를 못 알아들었어요: {toks[1]} (예: 12/24 또는 12/24,12/25)"
    hall, people, ranges, movie = "", 1, [], []
    times = {n: (a, b) for n, a, b in TIME_BTNS}
    for t in toks[2:]:
        if t.upper() in HALL_WORDS or t in HALL_WORDS:
            hall = HALL_WORDS.get(t.upper()) or HALL_WORDS[t]
        elif re.fullmatch(r"\d{1,2}(명|인)?", t) and int(re.sub(r"\D", "", t)) <= 10:
            people = int(re.sub(r"\D", "", t))
        elif all(x in times for x in t.split(",")):
            ranges += [list(times[x]) for x in t.split(",")]
        elif re.fullmatch(r"\d{4}-\d{4}", t):
            ranges.append(t.split("-"))
        else:
            movie.append(t)
    if not movie:
        return None, "영화 이름을 넣어 주세요."
    sites = find_sites(toks[0])
    if not sites:
        return None, f"'{toks[0]}' 극장을 못 찾았어요."
    if len(sites) > 1:
        return None, "극장이 여러 개예요: " + ", ".join(nm for _, nm in sites[:6])
    return [new_watch(sites[0][0], sites[0][1], d, " ".join(movie), hall, people, ranges or None)
            for d in dates], None


# ───────── 메시지 처리 ─────────
def handle_text(text, ws):
    t = text.strip()
    if t.startswith("/add "):
        new, err = parse_add(t[5:])
        if err:
            return send("⚠️ " + err, MENU)
        ws.extend(new)
        save_json(WATCH_FILE, ws)
        send(f"✅ {len(new)}건 등록했어요!\n" + "\n".join(label(w) for w in new), MENU)
        tip = seat_tip(new[0]["site_nm"], new[0]["hall"])
        if tip:
            send(tip)
        return run_checks(ws)
    if t in ("➕ 알림 추가", "/new"):
        return wizard_start()
    if t in ("📋 내 알림", "/list"):
        SESSIONS.pop("w", None)
        if not ws:
            return send("등록된 알림이 없어요. ➕ 알림 추가를 눌러 보세요.", MENU)
        rows = [[(f"🗑 {i}번 삭제", f"x:{w['id']}")] for i, w in enumerate(ws, 1)]
        return send("📋 내 알림\n" + "\n".join(f"{i}. {label(w)}" for i, w in enumerate(ws, 1)), ikb(rows))
    if t in ("🔍 지금 확인", "/check"):
        SESSIONS.pop("w", None)
        return run_checks(ws, verbose=True)
    if t in ("🩺 상태", "/status"):
        return send(status_text(ws), MENU)
    if t in ("🔄 업데이트", "/update"):
        send("🔄 새 버전을 확인하는 중…")
        try:
            changed, ver = do_update()
        except Exception as e:
            return send(f"⚠️ 업데이트 실패 (지금 버전 그대로 계속 돌아가요): {e}", MENU)
        if not changed:
            return send(f"이미 최신 버전이에요 (v{VERSION}). 좌석 정보는 새로 받았어요.", MENU)
        send(f"✅ v{ver}로 업데이트했어요. 잠깐 재시작할게요…")
        ack_updates()
        sys.exit(RESTART_CODE)
    if t in ("❓ 도움말", "/help", "/start"):
        SESSIONS.pop("w", None)
        return send(HELP, MENU)
    if wizard_text(t):
        return
    send("버튼을 눌러 주세요 👇", MENU)


def handle_callback(cb, ws):
    data = cb.get("data", "")
    msg_id = (cb.get("message") or {}).get("message_id")
    try:
        tg("answerCallbackQuery", callback_query_id=cb["id"])
    except Exception:
        pass
    if data.startswith("x:"):
        w = next((w for w in ws if w["id"] == data[2:]), None)
        if w:
            ws.remove(w)
            save_json(WATCH_FILE, ws)
            edit(msg_id, f"🗑 삭제했어요: {label(w)}")
        else:
            edit(msg_id, "이미 삭제된 알림이에요.")
        return
    if wizard_callback(data, msg_id) == "added":
        ws[:] = load_json(WATCH_FILE, [])
        run_checks(ws)


def main():
    global CFG
    disable_quick_edit()
    CFG = setup_config()
    CFG["interval_sec"] = max(60, int(CFG.get("interval_sec", 60)))
    ws = load_json(WATCH_FILE, [])
    log(f"CGV 알림 봇 v{VERSION} 시작 — 감시 {len(ws)}건, {CFG['interval_sec']}초마다. 이 창은 닫지 마세요.")
    send(f"🤖 CGV 알림 봇 v{VERSION}이 켜졌어요. 감시 {len(ws)}건.", MENU)
    next_check = 0
    while True:
        if time.time() >= next_check:
            run_checks(ws)
            next_check = time.time() + CFG["interval_sec"]
        wait = max(1, min(25, int(next_check - time.time())))
        try:
            p = {"timeout": wait, "allowed_updates": ["message", "callback_query"]}
            if STATE["offset"]:
                p["offset"] = STATE["offset"]
            for u in tg("getUpdates", **p).get("result", []):
                STATE["offset"] = u["update_id"] + 1
                if "callback_query" in u:
                    cb = u["callback_query"]
                    if str((cb.get("message") or {}).get("chat", {}).get("id")) == str(CFG["chat_id"]):
                        handle_callback(cb, ws)
                    continue
                msg = u.get("message") or {}
                if str(msg.get("chat", {}).get("id")) != str(CFG["chat_id"]):
                    continue  # 내 채팅 말고는 무시
                if msg.get("text"):
                    log("받음: " + msg["text"])
                    handle_text(msg["text"], ws)
        except SystemExit:
            raise
        except Exception as e:
            log(f"텔레그램 오류(잠시 후 재시도): {e}")
            time.sleep(5)


if __name__ == "__main__":
    main()
