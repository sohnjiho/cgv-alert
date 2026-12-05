#!/usr/bin/env python3
"""
CGV 예매 오픈 알리미 (알림 전용 — 예매는 직접 하세요)

CGV 광교 SCREENX '어벤져스-둠스데이' 12/24 회차가 열리면 텔레그램(또는 디스코드)으로 알려 줍니다.
예매가 열린 뒤에는 남은 좌석 수가 늘어나면(=취소표) 다시 알려 줍니다.

필요한 것: Python 3.8+ (추가 설치 없음, 표준 라이브러리만 사용)

환경변수(또는 아래 DEFAULTS 수정):
  TELEGRAM_TOKEN    텔레그램 봇 토큰 (BotFather에서 발급)
  TELEGRAM_CHAT_ID  내 채팅 ID (python cgv_alert.py --chat-id 로 확인)
  DISCORD_WEBHOOK   (선택) 디스코드 채널 웹훅 URL
  TARGET_DATE       보려는 날짜, 기본 20261224
  SITE_NO           극장 코드, 기본 0257 (CGV 광교)
  MOVIE_KEYWORD     영화 이름 일부, 기본 어벤져스
  HALL_KEYWORD      상영관 종류, 기본 SCREENX
  AFTER_HHMM        이 시각 이후 회차만, 기본 1200 (오후)
  INTERVAL_SEC      확인 주기(초), 기본 180 = 3분

사용법:
  python cgv_alert.py --test      # 알림이 오는지 테스트 메시지 1번 보내기
  python cgv_alert.py --chat-id   # 텔레그램 chat id 확인
  python cgv_alert.py --once      # 1번만 확인하고 종료 (GitHub Actions용)
  python cgv_alert.py             # 계속 돌면서 감시 (PC용)
"""

import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime

DEFAULTS = {
    "TELEGRAM_TOKEN": "",
    "TELEGRAM_CHAT_ID": "",
    "DISCORD_WEBHOOK": "",
    "TARGET_DATE": "20261224",
    "SITE_NO": "0257",
    "MOVIE_KEYWORD": "어벤져스",
    "HALL_KEYWORD": "SCREENX",
    "AFTER_HHMM": "1200",
    "INTERVAL_SEC": "180",
}


def cfg(key):
    return os.environ.get(key) or DEFAULTS[key]


API = "https://cgv.co.kr/api/v1/booking"
CO_CD = "A420"
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://cgv.co.kr/cnm/movieBook/cinema",
}


def log(msg):
    print(f"[{datetime.now():%m-%d %H:%M:%S}] {msg}", flush=True)


def get_json(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def open_dates(site_no):
    q = urllib.parse.urlencode({"coCd": CO_CD, "siteNo": site_no})
    data = get_json(f"{API}/searchSiteScnscYmdListBySite?{q}").get("data") or []
    return [d["scnYmd"] for d in data]


def showtimes(site_no, ymd):
    q = urllib.parse.urlencode({"coCd": CO_CD, "siteNo": site_no, "scnYmd": ymd, "rtctlScopCd": "08"})
    data = get_json(f"{API}/searchMovScnInfo?{q}").get("data") or []
    movie_kw = cfg("MOVIE_KEYWORD")
    hall_kw = cfg("HALL_KEYWORD").upper()
    after = cfg("AFTER_HHMM")
    out = []
    for x in data:
        name = x.get("movNm") or x.get("prodNm") or ""
        kind = f'{x.get("movkndDsplNm") or ""} {x.get("scnsNm") or ""}'.upper()
        start = x.get("scnsrtTm") or ""
        if movie_kw in name and hall_kw in kind and start >= after:
            out.append({
                "start": f"{start[:2]}:{start[2:]}",
                "free": int(x.get("frSeatCnt") or 0),
                "total": int(x.get("stcnt") or 0),
                "hall": x.get("scnsNm") or "",
                "key": f'{x.get("scnsNo")}-{x.get("scnSseq")}',
            })
    return sorted(out, key=lambda s: s["start"])


def notify(text):
    sent = False
    token, chat = cfg("TELEGRAM_TOKEN"), cfg("TELEGRAM_CHAT_ID")
    if token and chat:
        body = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
        urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", body, timeout=20)
        sent = True
    hook = cfg("DISCORD_WEBHOOK")
    if hook:
        req = urllib.request.Request(
            hook, json.dumps({"content": text}).encode(),
            headers={"Content-Type": "application/json", "User-Agent": "cgv-alert"})
        urllib.request.urlopen(req, timeout=20)
        sent = True
    if not sent:
        log("알림 채널이 설정되지 않았습니다. TELEGRAM_TOKEN/TELEGRAM_CHAT_ID 또는 DISCORD_WEBHOOK을 넣으세요.")
    log("알림: " + text.replace("\n", " | "))


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(st):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)


def fmt(shows):
    return "\n".join(f'• {s["start"]}  남은 {s["free"]}/{s["total"]}석' for s in shows)


def check_once():
    site, ymd = cfg("SITE_NO"), cfg("TARGET_DATE")
    label = f"CGV 광교 {cfg('HALL_KEYWORD')} {ymd[4:6]}/{ymd[6:]}"
    st = load_state()

    dates = open_dates(site)
    if ymd not in dates:
        log(f"{ymd} 아직 안 열림 (열린 마지막 날짜: {dates[-1] if dates else '-'})")
        return

    shows = showtimes(site, ymd)
    if not shows:
        if not st.get("date_open"):
            notify(f"📅 {label} 날짜가 열렸어요! 아직 {cfg('MOVIE_KEYWORD')} {cfg('HALL_KEYWORD')} 회차는 없음. 계속 지켜볼게요.")
            st["date_open"] = True
            save_state(st)
        log("날짜는 열렸지만 대상 회차 없음")
        return

    prev = st.get("seats") or {}
    if not prev:
        notify(f"🎬 {label} 예매 열림!\n{fmt(shows)}\n\n지금 CGV 앱 → 극장별 예매 → 광교 → {ymd[6:]}일")
    else:
        freed = [s for s in shows if s["free"] > prev.get(s["key"], 0)]
        if freed:
            notify(f"🔁 {label} 좌석이 풀렸어요 (취소표)\n{fmt(freed)}")
    st["date_open"] = True
    st["seats"] = {s["key"]: s["free"] for s in shows}
    save_state(st)
    log("현재: " + ", ".join(f'{s["start"]}={s["free"]}' for s in shows))


def show_chat_id():
    token = cfg("TELEGRAM_TOKEN")
    if not token:
        sys.exit("TELEGRAM_TOKEN을 먼저 넣으세요.")
    res = get_json(f"https://api.telegram.org/bot{token}/getUpdates")
    ids = {u["message"]["chat"]["id"] for u in res.get("result", []) if "message" in u}
    print("chat id:", ", ".join(map(str, ids)) or "없음 — 봇에게 아무 메시지나 보낸 뒤 다시 실행하세요.")


def main():
    args = sys.argv[1:]
    if "--chat-id" in args:
        return show_chat_id()
    if "--test" in args:
        return notify("✅ CGV 알리미 테스트 메시지입니다. 이게 보이면 설정 완료!")
    if "--once" in args:
        return check_once()
    interval = max(60, int(cfg("INTERVAL_SEC")))  # CGV 서버 부담 방지: 최소 1분
    log(f"감시 시작: {cfg('TARGET_DATE')} / {cfg('MOVIE_KEYWORD')} / {cfg('HALL_KEYWORD')} / {interval}초마다")
    while True:
        try:
            check_once()
        except Exception as e:
            log(f"오류(다음 주기에 다시 시도): {e}")
        time.sleep(interval)


if __name__ == "__main__":
    main()
