"""반자동 모드 생활 기능 (네트워크 없는 순수 함수 → 테스트 가능).

① 목표 환율 알림   /alert JPY 900  → 100엔이 900원 이하가 되면 한 번 알림
② 환율 계산기      '3500엔', '$25', '5만원' 처럼 보내면 원화/외화로 환산
③ 월간 절약 리포트 매달 1일 지난달 결과, /report [YYYY-MM]
④ 급변 알림        전일 대비 move_alert_pct(기본 1%) 넘게 움직이면 뉴스 요약과 함께
⑥ 남은 엔화 처리   /leftover 30000 → 보관할지 원화로 되팔지 + 되팔기 좋은 때 알림

환율은 모두 '외화 1단위당 원화' (엔화도 1엔 기준, 표시할 때만 100엔).
"""
from __future__ import annotations

import datetime as dt
import io
import re
import zipfile
from pathlib import Path

from .ledger import Purchase
from .rates import fmt

CUR_NAME = {"USD": "달러", "JPY": "엔"}
MAX_ALERTS = 10


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _foreign(cur: str, amount: float) -> str:
    return f"{amount:,.2f} USD" if cur == "USD" else f"{amount:,.0f}엔"


def normalize(cur: str, rate: float) -> float:
    """엔화는 100엔 기준(예: 900)으로 말하므로 1엔 기준으로."""
    return rate / 100 if cur == "JPY" and rate > 50 else rate


# ---------- 텔레그램: / 없이 한글로도 명령 ----------
ALIASES = {
    "뉴스": "/news", "정세": "/news", "news": "/news", "브리핑": "/news",
    "계획": "/plan", "plan": "/plan", "현황": "/plan",
    "리포트": "/report", "report": "/report", "보고서": "/report",
    "알림": "/alert", "알림목록": "/alert", "alert": "/alert",
    "도움말": "/help", "help": "/help", "사용법": "/help", "명령어": "/help", "?": "/help",
    "남은엔화": "/leftover", "기록": "/bought", "토스": "/toss", "환전": "/toss",
    "백업": "/backup", "backup": "/backup",
    "일정": "/schedule", "schedule": "/schedule", "금리일정": "/schedule",
    "금리": "/rate", "기준금리": "/rate", "rate": "/rate",
    "알림테스트": "/pushtest", "pushtest": "/pushtest",
    "수익": "/profit", "팔기": "/profit", "매도": "/profit", "profit": "/profit",
}
BOT_COMMANDS = [  # 텔레그램 입력창의 / 메뉴에 보이는 목록
    ("plan", "이번 주 환전 계획"), ("news", "국제 정세·오늘의 브리핑"), ("schedule", "금리 결정·여행 일정"), ("rate", "기준금리 (미국·한국·일본)"), ("alert", "목표 환율 알림 (예: /alert JPY 900)"),
    ("toss", "토스 앱 열기"), ("report", "월간 절약 리포트"), ("leftover", "여행 후 남은 엔화"), ("bought", "환전 직접 기록"),
    ("profit", "지금 팔면 얼마 · 오르면 알림"), ("backup", "기록 백업 파일 받기"), ("help", "사용법"),
]


def normalize_command(text: str) -> str:
    """'뉴스' → '/news', '알림 JPY 900' → '/alert JPY 900'. 명령이 아니면 그대로."""
    if text.replace(" ", "") == "알림테스트":
        return "/pushtest"
    parts = text.strip().split(maxsplit=1)
    if not parts or parts[0].startswith("/"):
        return text.strip()
    cmd = ALIASES.get(parts[0].lower())
    return f"{cmd} {parts[1]}".strip() if cmd and len(parts) > 1 else (cmd or text.strip())


# ---------- ① 목표 환율 알림 ----------

ALERT_HELP = ("형식: /alert <USD|JPY> <환율>\n"
              "  예) /alert JPY 900   (100엔이 900원 이하가 되면 알림)\n"
              "  예) /alert USD 1450  (지금보다 높게 적으면 그 이상 오를 때 알림)\n"
              "목록: /alert   삭제: /alert del <번호>")


def alert_list_text(alerts: list[dict]) -> str:
    if not alerts:
        return "설정된 목표 환율 알림이 없습니다.\n" + ALERT_HELP
    lines = ["🎯 목표 환율 알림"]
    for i, a in enumerate(alerts, 1):
        lines.append(f"{i}. {a['cur']} {fmt(a['cur'], a['rate'])} {'이하' if a['op'] == '<=' else '이상'}")
    lines.append("삭제: /alert del <번호>")
    return "\n".join(lines)


def handle_alert_cmd(text: str, alerts: list[dict], current: dict[str, float]) -> tuple[str, list[dict]]:
    """'/alert ...' 명령 → (답장, 바뀐 알림 목록)."""
    parts = text.split()[1:]
    if not parts:
        return alert_list_text(alerts), alerts
    if parts[0].lower() in ("del", "삭제", "rm"):
        try:
            idx = int(parts[1]) - 1
            if not 0 <= idx < len(alerts):
                raise IndexError
        except (IndexError, ValueError):
            return "삭제할 번호를 확인하세요. 목록: /alert", alerts
        removed = alerts[idx]
        rest = alerts[:idx] + alerts[idx + 1:]
        return f"삭제했습니다: {removed['cur']} {fmt(removed['cur'], removed['rate'])}", rest
    if len(parts) != 2 or parts[0].upper() not in CUR_NAME:
        return ALERT_HELP, alerts
    cur = parts[0].upper()
    try:
        rate = normalize(cur, _num(parts[1]))
    except ValueError:
        return ALERT_HELP, alerts
    if rate <= 0:
        return ALERT_HELP, alerts
    if len(alerts) >= MAX_ALERTS:
        return f"알림은 최대 {MAX_ALERTS}개까지입니다. /alert del <번호> 로 지워주세요.", alerts
    now = current.get(cur)
    op = "<=" if now is None or rate <= now else ">="
    new = alerts + [{"cur": cur, "op": op, "rate": rate}]
    word = "이하로 내려가면" if op == "<=" else "이상으로 오르면"
    now_txt = f" (지금 {fmt(cur, now)})" if now else ""
    return f"🎯 설정 완료: {cur} {fmt(cur, rate)} {word} 알려드릴게요{now_txt}", new


def check_alerts(alerts: list[dict], current: dict[str, float]) -> tuple[list[str], list[dict]]:
    """도달한 알림 → (보낼 메시지, 남은 알림). 한 번 울리면 삭제."""
    fired, rest = [], []
    for a in alerts:
        p = current.get(a["cur"])
        hit = p is not None and (p <= a["rate"] if a["op"] == "<=" else p >= a["rate"])
        if hit:
            word = "이하로 내려왔어요 📉" if a["op"] == "<=" else "이상으로 올랐어요 📈"
            fired.append(f"🎯 목표 환율 도달: {a['cur']} 지금 {fmt(a['cur'], p)}\n"
                         f"설정하신 {fmt(a['cur'], a['rate'])} {word}")
        else:
            rest.append(a)
    return fired, rest


# ---------- ② 환율 계산기 ----------

_AMOUNT = re.compile(
    r"^\s*([$¥￥₩])?\s*([\d,]+(?:\.\d+)?)\s*(만|천)?\s*"
    r"(엔|円|jpy|yen|달러|불|usd|dollars?|원|krw)?\s*$", re.IGNORECASE)
_SUFFIX = {"엔": "JPY", "円": "JPY", "jpy": "JPY", "yen": "JPY", "달러": "USD", "불": "USD",
           "usd": "USD", "dollar": "USD", "dollars": "USD", "원": "KRW", "krw": "KRW"}
_PREFIX = {"$": "USD", "¥": "JPY", "￥": "JPY", "₩": "KRW"}


def parse_amount(text: str) -> tuple[str, float] | None:
    """'3500엔', '¥3,500', '$25', '25달러', '1.5만엔', '5만원' → (통화, 금액). 통화가 없으면 None."""
    m = _AMOUNT.match(text)
    if not m:
        return None
    pre, num, mult, suf = m.groups()
    cur = _PREFIX.get(pre or "") or _SUFFIX.get((suf or "").lower())
    if not cur:
        return None
    amount = _num(num) * {"만": 10_000, "천": 1_000}.get(mult or "", 1)
    return (cur, amount) if amount > 0 else None


def calc_text(cur: str, amount: float, current: dict[str, float], avg: dict[str, float | None]) -> str:
    """환산 결과. avg = 통화별 내 평균 매입 환율 (없으면 None)."""
    if cur == "KRW":
        lines = [f"💱 {amount:,.0f}원은"]
        for c in ("USD", "JPY"):
            if current.get(c):
                lines.append(f"  ≈ {_foreign(c, amount / current[c])}  (지금 {fmt(c, current[c])})")
        return "\n".join(lines)
    rate = current.get(cur)
    if not rate:
        return "아직 환율을 받지 못했습니다. 잠시 후 다시 보내주세요."
    lines = [f"💱 {_foreign(cur, amount)} ≈ {amount * rate:,.0f}원",
             f"  지금 환율 {fmt(cur, rate)}"]
    if avg.get(cur):
        lines.append(f"  내가 산 평균가 {fmt(cur, avg[cur])} 기준 {amount * avg[cur]:,.0f}원")
    return "\n".join(lines)


# ---------- ③ 월간 절약 리포트 ----------

def prev_month(today: dt.date) -> str:
    first = today.replace(day=1) - dt.timedelta(days=1)
    return f"{first.year:04d}-{first.month:02d}"


def monthly_stats(purchases: list[Purchase], daily: dict[str, list[tuple[dt.date, float]]], month: str) -> dict:
    """month='YYYY-MM'. 통화별 실제 평균 환율과 '1일에 한 번에 샀을 때'·'그달 평균 환율' 대비 절약액."""
    mine = [p for p in purchases if p.date.isoformat()[:7] == month]
    items, t1, t2 = [], 0.0, 0.0
    for cur in sorted({p.currency for p in mine}):
        ps = [p for p in mine if p.currency == cur]
        foreign = sum(p.foreign_amount for p in ps)
        krw = sum(p.krw for p in ps)
        rows = [v for d, v in daily.get(cur, []) if d.isoformat()[:7] == month]
        it = {"cur": cur, "count": len(ps), "krw": krw, "foreign": foreign, "avg": krw / foreign,
              "first": None, "mean": None, "save_first": None, "save_mean": None}
        if rows:
            it["first"], it["mean"] = rows[0], sum(rows) / len(rows)
            it["save_first"], it["save_mean"] = foreign * it["first"] - krw, foreign * it["mean"] - krw
            t1 += it["save_first"]
            t2 += it["save_mean"]
        items.append(it)
    return {"month": month, "items": items, "save_first": t1, "save_mean": t2}


def total_savings(purchases: list[Purchase], daily: dict[str, list[tuple[dt.date, float]]]) -> dict:
    """처음부터 지금까지: 달마다 '그달 평균 환율' 대비 아낀 금액의 합 (일별 환율이 있는 달만, 서버는 120일치)."""
    months = sorted({p.date.isoformat()[:7] for p in purchases})
    total, counted, krw = 0.0, [], 0.0
    for m in months:
        st = monthly_stats(purchases, daily, m)
        ok = [it for it in st["items"] if it["mean"] is not None]
        if ok:
            total += sum(it["save_mean"] for it in ok)
            krw += sum(it["krw"] for it in ok)
            counted.append(m)
    return {"save_mean": total, "months": counted, "krw": krw, "skipped": [m for m in months if m not in counted]}


def total_line(tot: dict) -> str:
    if not tot["months"]:
        return ""
    pct = tot["save_mean"] / tot["krw"] * 100 if tot["krw"] else 0
    s = f"누적 {len(tot['months'])}개월: 월평균 환율 대비 {won(tot['save_mean'])} ({pct:+.2f}%)"
    return s + (f" · {len(tot['skipped'])}개월은 환율 자료가 없어 빠짐" if tot["skipped"] else "")


def monthly_report(purchases: list[Purchase], daily: dict[str, list[tuple[dt.date, float]]], month: str) -> str:
    st = monthly_stats(purchases, daily, month)
    head = f"📊 {month} 환전 리포트"
    if not st["items"]:
        return f"{head}\n이 달에는 환전 기록이 없습니다."
    lines = [head]
    for it in st["items"]:
        cur = it["cur"]
        lines += ["", f"■ {cur}: {it['count']}번, {it['krw']:,.0f}원 → {_foreign(cur, it['foreign'])}",
                  f"  내 평균 {fmt(cur, it['avg'])}"]
        if it["first"] is not None:
            lines.append(f"  매달 1일에 샀다면 {fmt(cur, it['first'])} → {won(it['save_first'])}")
            lines.append(f"  그달 평균 {fmt(cur, it['mean'])} 대비 → {won(it['save_mean'])}")
        else:
            lines.append("  (비교할 일별 환율이 없어 절약액은 생략)")
    if any(it["first"] is not None for it in st["items"]):
        lines += ["", f"합계: 1일 일괄 대비 {won(st['save_first'])}, 월평균 대비 {won(st['save_mean'])}"]
    tl = total_line(total_savings(purchases, daily))
    if tl:
        lines.append(tl)
    return "\n".join(lines)


def won(saved: float) -> str:
    if abs(saved) < 1:
        return "차이 없음"
    return f"{saved:,.0f}원 아낌" if saved > 0 else f"{-saved:,.0f}원 더 씀"


# ---------- ④ 급변 알림 ----------

def move_level(price: float, prev_close: float | None, pct: float) -> int:
    """전일 대비 변동을 pct 단위 단계로 (+2 = 2×pct 이상 급등, -1 = pct 이상 급락, 0 = 보통)."""
    if not prev_close or pct <= 0:
        return 0
    chg = (price / prev_close - 1) * 100
    lvl = int(abs(chg) // pct)
    return lvl if chg > 0 else -lvl


def should_alert_move(seen: dict, today: str, cur: str, level: int) -> bool:
    """같은 날 같은 방향은 더 큰 단계로 커질 때만 다시 알림. seen은 제자리에서 갱신."""
    if level == 0:
        return False
    if seen.get("date") != today:
        seen.clear()
        seen["date"] = today
    key = f"{cur}:{'up' if level > 0 else 'down'}"
    if abs(level) <= seen.get(key, 0):
        return False
    seen[key] = abs(level)
    return True


def move_text(cur: str, price: float, prev_close: float, outlook: dict | None) -> str:
    chg = (price / prev_close - 1) * 100
    up = chg > 0
    lines = [f"{'⚡📈' if up else '⚡📉'} {cur} {'급등' if up else '급락'} {chg:+.2f}%",
             f"  지금 {fmt(cur, price)} (전일 {fmt(cur, prev_close)})"]
    if outlook:
        lines.append(f"  뉴스: {outlook.get('summary', '')}")
        if outlook.get("drivers"):
            lines.append("  요인: " + ", ".join(outlook["drivers"]))
    lines.append("  → " + ("급등 중엔 서두르지 말고 계획된 금액만 나눠서."
                           if up else "싸게 살 기회일 수 있어요. 오늘 최저가 신호를 기다려 보세요."))
    return "\n".join(lines)


# ---------- ⑥ 여행 후 남은 엔화 ----------

LEFTOVER_HELP = ("형식: /leftover <남은 엔화>\n  예) /leftover 30000\n"
                 "보관할지 원화로 되팔지 알려드리고, 되팔기 좋은 때가 오면 알림을 보냅니다.\n"
                 "다 쓰셨으면 /leftover 0")
SELL_PERCENTILE = 0.8   # 최근 120일 중 상위 20% 이상 비쌀 때 = 되팔기 좋은 때


def _pos(percentile: float) -> str:
    """0=기간 최저, 1=기간 최고 → '비싼 쪽 상위 10%' / '싼 쪽 하위 20%'."""
    if percentile >= 0.5:
        return f"비싼 쪽 상위 {max(1, round((1 - percentile) * 100))}%"
    return f"싼 쪽 하위 {max(1, round(percentile * 100))}%"


def leftover_advice(amount: float, rate: float, avg_rate: float | None, percentile: float,
                    next_trip: str | None) -> str:
    lines = [f"🧳 남은 엔화 {amount:,.0f}엔 = 지금 {amount * rate:,.0f}원 ({fmt('JPY', rate)})"]
    if avg_rate:
        diff = amount * (rate - avg_rate)
        lines.append(f"  살 때 평균 {fmt('JPY', avg_rate)} 대비 {'+' if diff >= 0 else ''}{diff:,.0f}원")
    lines.append(f"  최근 120일 중 {_pos(percentile)} 위치 (비쌀수록 되팔기 유리)")
    if next_trip:
        lines.append(f"→ 보관 추천: 다음 여행({next_trip})에 그대로 쓰면 환전을 두 번 안 해도 됩니다.")
    elif percentile >= SELL_PERCENTILE:
        lines.append("→ 되팔기 좋은 때: 엔화가 비싼 편이라 지금 토스에서 원화로 바꾸는 게 유리합니다.")
    elif percentile <= 0.3:
        lines.append("→ 보관 추천: 엔화가 싼 편이라 지금 팔면 손해예요. 비싸지면 알려드릴게요.")
    else:
        lines.append("→ 보통 수준: 급하지 않으면 보관하세요. 되팔기 좋은 때가 오면 알려드릴게요.")
    return "\n".join(lines)


def leftover_sell_signal(leftover: dict | None, rate: float, percentile: float, week: str) -> str | None:
    """되팔기 좋은 때면 메시지 (주 1회). leftover는 제자리에서 갱신."""
    if not leftover or leftover.get("amount", 0) <= 0 or percentile < SELL_PERCENTILE:
        return None
    if leftover.get("alerted_week") == week:
        return None
    leftover["alerted_week"] = week
    return ("🧳 남은 엔화 되팔기 좋은 때예요\n"
            f"  {leftover['amount']:,.0f}엔 = 지금 {leftover['amount'] * rate:,.0f}원 ({fmt('JPY', rate)})\n"
            f"  최근 120일 중 {_pos(percentile)}로 비싼 편입니다.\n"
            "  토스에서 원화로 바꾸셨으면 /leftover 0")


# ---------- 백업 ----------

RESTORE_HELP = ("복원 방법: 새 서버에 설치한 뒤 이 파일을 올리고 아래 한 줄 실행\n"
                "sudo python3 -m zipfile -e fx-backup-*.zip /var/lib/fx-live && "
                "sudo chown -R nobody:nogroup /var/lib/fx-live && sudo systemctl restart fx-live")


def make_backup(files: list[Path], now: dt.datetime) -> tuple[str, bytes, list[str]]:
    """있는 파일만 zip으로 묶는다 → (파일 이름, 내용, 담긴 이름들)."""
    buf, names = io.BytesIO(), []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            if f.is_file() and f.name not in names:
                z.write(f, f.name)
                names.append(f.name)
    return f"fx-backup-{now:%Y%m%d}.zip", buf.getvalue(), names


BACKUP_KEEP_DAYS = 30


def save_daily_backup(folder: Path, files: list[Path], now: dt.datetime,
                      keep: int = BACKUP_KEEP_DAYS) -> Path | None:
    """서버 자동 백업: 하루 한 번 folder/fx-backup-YYYYMMDD.zip 저장, keep일 넘은 것은 지움.
    오늘 것이 이미 있거나 묶을 파일이 없으면 None."""
    name = f"fx-backup-{now:%Y%m%d}.zip"
    path = folder / name
    if path.exists():
        return None
    _, data, names = make_backup(files, now)
    if not names:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
    cutoff = f"fx-backup-{(now - dt.timedelta(days=keep)):%Y%m%d}.zip"
    for old in folder.glob("fx-backup-*.zip"):
        if old.name < cutoff:
            old.unlink(missing_ok=True)
    return path


def latest_backup(folder: Path) -> str:
    """가장 최근 자동 백업 날짜 'YYYY-MM-DD' (없으면 '')."""
    zips = sorted(folder.glob("fx-backup-*.zip")) if folder.is_dir() else []
    if not zips:
        return ""
    d = zips[-1].stem.removeprefix("fx-backup-")
    return f"{d[:4]}-{d[4:6]}-{d[6:]}"


# ---------- 산 값보다 오르면 팔기 알림 ----------

PROFIT_PCT = 3.0  # 기본: 내 평균 매입가보다 3% 오르면 첫 알림, 이후 1%p 더 오를 때마다
CUR_NAME = {"USD": "달러", "JPY": "엔화"}
PROFIT_HELP = ("형식: 수익 — 지금 팔면 얼마인지 (판 기록: '30000엔 팔았어')\n"
               "  수익 5 — 평균가보다 5% 오르면 알림 (기본 3%)\n"
               "  수익 끄기 — 알림 끄기")


def holdings(purchases: list[Purchase], sales: list | None = None) -> dict[str, tuple[float, float]]:
    """통화별 (지금 가진 외화, 그 외화의 원가). 판 만큼은 평균 매입가로 빼서 계산."""
    out: dict[str, tuple[float, float]] = {}
    for p in purchases:
        f, k = out.get(p.currency, (0.0, 0.0))
        out[p.currency] = (f + p.foreign_amount, k + p.krw)
    for x in sales or []:
        f, k = out.get(x.currency, (0.0, 0.0))
        if f <= 0:
            continue
        sold = min(x.foreign_amount, f)
        out[x.currency] = (f - sold, k * (f - sold) / f)
    return {c: v for c, v in out.items() if v[0] > 1e-9}


def realized(purchases: list[Purchase], sales: list) -> dict[str, float]:
    """통화별 판 것의 손익(원) = 받은 원화 - 판 외화 × 평균 매입가."""
    out: dict[str, float] = {}
    for cur in {x.currency for x in sales}:
        mine = [p for p in purchases if p.currency == cur]
        f = sum(p.foreign_amount for p in mine)
        avg = sum(p.krw for p in mine) / f if f else 0
        out[cur] = sum(x.krw - x.foreign_amount * avg for x in sales if x.currency == cur)
    return out


def sale_text(cur: str, foreign: float, krw: float, rate: float, gain: float | None, left: float) -> str:
    g = f"\n  평균 매입가 대비 {gain:+,.0f}원" if gain is not None else ""
    return (f"판매 기록: {_amt(cur, foreign)} → {krw:,.0f}원 ({fmt(cur, rate)}){g}\n"
            f"  남은 {CUR_NAME[cur]} {_amt(cur, left)}")


def _amt(cur: str, v: float) -> str:
    return f"${v:,.2f}" if cur == "USD" else f"{v:,.0f}엔"


def profit_alert(seen: dict, cur: str, price: float, foreign: float, krw: float, pct: float) -> str | None:
    """평균가보다 pct% 이상 오르면 알림. 이후 1%p 더 오를 때마다 다시. 평균가 근처로 내려오면 처음부터."""
    if pct <= 0 or foreign <= 0 or krw <= 0:
        return None
    avg = krw / foreign
    gain = (price / avg - 1) * 100
    if gain < pct - 1:  # 충분히 내려오면 다음에 다시 알림
        seen.pop(cur, None)
        return None
    if gain < pct:
        return None
    level = int(gain - pct)
    if level <= seen.get(cur, -1):
        return None
    seen[cur] = level
    won = foreign * price - krw
    return (f"💰 {CUR_NAME[cur]}가 내가 산 평균보다 {gain:.1f}% 올랐어요\n"
            f"  평균 {fmt(cur, avg)} → 지금 {fmt(cur, price)}\n"
            f"  가진 {_amt(cur, foreign)}를 지금 팔면 약 {won:+,.0f}원\n"
            "  팔지 말지는 직접 정하세요. 토스 외화통장에서 원화로 바꿀 수 있어요.\n"
            f"  (기준 바꾸기: 수익 5 · 끄기: 수익 끄기)")


def profit_text(hold: dict[str, tuple[float, float]], current: dict[str, float], pct: float,
                real: dict[str, float] | None = None) -> str:
    lines = ["💰 지금 팔면"]
    for cur in ("USD", "JPY"):
        f, k = hold.get(cur, (0.0, 0.0))
        p = current.get(cur)
        if f <= 0 or not p:
            continue
        avg = k / f
        lines.append(f"  {CUR_NAME[cur]} {_amt(cur, f)}: {f * p - k:+,.0f}원 ({(p / avg - 1) * 100:+.1f}%)\n"
                     f"    평균 {fmt(cur, avg)} → 지금 {fmt(cur, p)}")
    if len(lines) == 1:
        lines.append("  가진 외화가 없어요.")
    for cur, v in (real or {}).items():
        lines.append(f"  이미 판 {CUR_NAME[cur]} 손익: {v:+,.0f}원")
    lines.append(f"알림: 평균보다 {pct:g}% 오르면" if pct > 0 else "알림: 꺼짐 (켜기: 수익 3)")
    return "\n".join(lines)


def handle_profit_cmd(text: str, st: dict) -> str | None:
    """'/profit 5' → 기준 변경, '/profit 끄기' → 끔. 상태만 볼 때는 None."""
    parts = text.split()
    if len(parts) < 2:
        return None
    arg = parts[1]
    if arg in ("끄기", "off", "0"):
        st["profit_pct"] = 0
        return "수익 알림을 껐어요. 다시 켜려면: 수익 3"
    try:
        v = float(arg.rstrip("%"))
    except ValueError:
        return PROFIT_HELP
    if not 0.5 <= v <= 30:
        return "0.5 ~ 30 사이로 적어 주세요. 예) 수익 5"
    st["profit_pct"] = v
    st.pop("profit_seen", None)
    return f"평균가보다 {v:g}% 오르면 알려드릴게요. 이후 1%p 더 오를 때마다 다시 알려요."
