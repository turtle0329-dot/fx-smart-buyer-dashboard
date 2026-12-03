"""/plan 페이지 (비밀번호 보호): 이번 주 환전 계획 · 원금 사용 현황 · 뉴스 판단 · 구매 기록."""
from __future__ import annotations

import datetime as dt
from html import escape

from fxbuyer.rates import fmt

KST = dt.timezone(dt.timedelta(hours=9))

CSS = """
:root { --bg:#f2f6f9; --card:#fff; --text:#2a3542; --muted:#8995a2; --line:#e5ecf2; --accent:#47b0e6;
        --accent-2:#8fd0f2; --accent-soft:#e3f3fc; --track:#e2e6ea; --up:#ec7a7f; --down:#2f97d6; --gray-2:#6e7a86; }
:root[data-theme="dark"] { --bg:#0e1620; --card:#16212c; --text:#e5edf4; --muted:#8b9aa8; --line:#253444;
        --accent:#5bc2f2; --accent-2:#3b8fbf; --accent-soft:#15324a; --track:#26323f; --up:#f08c90; --down:#5bc2f2; --gray-2:#9aa8b5; }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--text); font:15px/1.55 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Noto Sans KR",sans-serif; }
.band { height:10px; background:linear-gradient(90deg,var(--accent),var(--accent-2)); }
:root[data-theme="dark"] .band { box-shadow:0 0 18px rgba(91,194,242,.7); }
main { max-width:960px; margin:0 auto; padding:22px 16px 48px; }
header { text-align:center; margin-bottom:18px; }
h1 { margin:0; font-size:26px; font-weight:800; }
.sub { color:var(--muted); font-size:12px; margin-top:4px; }
a { color:var(--accent); }
.modes { text-align:center; margin:-4px 0 20px; }
.pills { display:inline-flex; gap:6px; background:var(--card); border:1px solid var(--line); border-radius:999px; padding:4px; }
.pills a { color:var(--muted); font-weight:700; padding:8px 22px; border-radius:999px; text-decoration:none; font-size:15px; }
.pills a.on { background:var(--accent); color:#fff; }
:root[data-theme="dark"] .pills a.on { box-shadow:0 0 14px rgba(91,194,242,.55); }
.card { background:var(--card); border:1px solid var(--line); border-radius:16px; padding:22px; margin-bottom:16px; }
.card-title { font-weight:800; font-size:16px; margin:0 0 2px; }
.card-sub { color:var(--muted); font-size:12px; margin:0 0 14px; }
.goals { display:grid; grid-template-columns:repeat(auto-fit,minmax(280px,1fr)); gap:16px; }
.goals .card { margin:0; }
.goal-top { display:flex; gap:16px; align-items:center; }
.ring { width:110px; flex:none; }
.ring .v { font-size:18px; font-weight:800; fill:var(--text); }
.ring .l { font-size:8px; fill:var(--muted); }
:root[data-theme="dark"] .ring .arc { filter:drop-shadow(0 0 6px rgba(91,194,242,.65)); }
.pill { display:inline-block; padding:2px 12px; border-radius:999px; font-size:12px; font-weight:700; color:#fff; background:var(--accent); }
.pill.WAIT { background:var(--gray-2); } .pill.NORMAL { background:var(--accent-2); }
.big { font-size:26px; font-weight:800; letter-spacing:-.5px; font-variant-numeric:tabular-nums; margin-top:6px; }
.small { font-size:12px; color:var(--muted); }
.kv { display:grid; grid-template-columns:1fr auto; gap:4px 10px; font-size:13px; margin-top:14px; border-top:1px dashed var(--line); padding-top:12px; }
.kv span:nth-child(odd) { color:var(--muted); }
.kv b { font-variant-numeric:tabular-nums; }
.bar { height:8px; border-radius:99px; background:var(--track); overflow:hidden; margin-top:4px; }
.bar i { display:block; height:100%; background:var(--accent); border-radius:99px; }
.news li { margin:4px 0; }
form { display:grid; grid-template-columns:1.2fr 1fr 1fr auto; gap:8px; align-items:end; }
label { font-size:12px; color:var(--muted); display:grid; gap:4px; }
input, select { font:inherit; padding:8px 10px; border-radius:10px; border:1px solid var(--line); background:var(--bg); color:var(--text); width:100%; }
button { font:inherit; font-weight:700; border:0; border-radius:10px; padding:9px 16px; background:var(--accent); color:#fff; cursor:pointer; }
table { width:100%; border-collapse:collapse; font-size:13px; font-variant-numeric:tabular-nums; }
th, td { padding:7px 4px; border-bottom:1px dashed var(--line); text-align:right; }
th:first-child, td:first-child, th:nth-child(2), td:nth-child(2) { text-align:left; }
th { color:var(--muted); font-weight:600; }
.msg { background:var(--accent-soft); border-radius:12px; padding:10px 14px; margin-bottom:16px; font-size:14px; }
.empty { color:var(--muted); text-align:center; padding:18px 0; }
@media (max-width:640px) { form { grid-template-columns:1fr 1fr; } form button { grid-column:span 2; } }
"""


def _ring(frac: float, value: str, label: str) -> str:
    f = max(0.0, min(1.0, frac))
    r, c = 44, 2 * 3.14159265 * 44
    arc = (f'<circle class="arc" cx="60" cy="60" r="{r}" fill="none" stroke="var(--accent)" stroke-width="16" '
           f'stroke-linecap="round" stroke-dasharray="{c * f:.2f} {c:.2f}" transform="rotate(-90 60 60)"/>') if f > 0 else ""
    return (f'<svg class="ring" viewBox="0 0 120 120"><circle cx="60" cy="60" r="{r}" fill="none" '
            f'stroke="var(--track)" stroke-width="16"/>{arc}'
            f'<text x="60" y="63" text-anchor="middle" class="v">{escape(value)}</text>'
            f'<text x="60" y="77" text-anchor="middle" class="l">{escape(label)}</text></svg>')


def _goal_card(g: dict) -> str:
    cur = g["currency"]
    budget, spent = g.get("budget_krw"), g.get("spent_krw") or 0
    frac = spent / budget if budget else 0
    if g["buy_krw"] and g["buy_krw"] >= 1000:
        action = (f'<div class="big">{g["buy_krw"]:,.0f}원</div>'
                  f'<div class="small">≈ {g["buy_foreign"]:,.0f} {cur} · 이번 주 남은 권장 금액<br>'
                  f'오늘 최저가 신호가 오면 텔레그램으로 알려드려요</div>')
    elif g["buy_krw"] is not None:
        action = '<div class="big">0원</div><div class="small">이번 주 권장 금액을 모두 환전했어요</div>'
    else:
        action = '<div class="small">금액 미설정</div>'
    kind = (f'월 예산 {g["monthly_krw"]:,.0f}원' if g["type"] == "invest" and g.get("monthly_krw")
            else f'출발일 {g.get("deadline") or "미정"}')
    rows = [
        ("판단 점수", f'{g["score"]:+.2f} (기본의 {g["mult"]}배)'),
        ("과거 환율 위치", f'최근 120일 하위 {g["percentile"] * 100:.0f}%'),
        ("누적 환전", f'{spent:,.0f}원 → {g["bought_foreign"]:,.0f} {cur}'),
        ("평균 환율", fmt(cur, g["avg_rate"]) if g.get("avg_rate") else "-"),
        ("지금 환율", fmt(cur, g["rate"])),
    ]
    kv = "".join(f"<span>{escape(k)}</span><b>{escape(v)}</b>" for k, v in rows)
    return f"""<section class="card">
      <p class="card-title">{escape(g["goal"])} <span class="pill {escape(g["level"])}">{escape(g["label"])}</span></p>
      <p class="card-sub">{escape(kind)}{f" · 원금 {budget:,.0f}원 중 사용" if budget else ""}</p>
      <div class="goal-top">{_ring(frac, f"{frac * 100:.0f}%", "원금 사용")}<div>{action}</div></div>
      <div class="small" style="margin-top:10px">{escape(g["note"])}</div>
      <div class="kv">{kv}</div>
    </section>"""


def render(plan: dict | None, cfg, error: str | None, msg: str) -> str:
    head = ('<!doctype html><html lang="ko" data-theme="light"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1"><title>내 환전 계획</title>'
            '<script>try{var t=localStorage.getItem("fx-theme2");if(t)document.documentElement.dataset.theme=t;}catch(e){}</script>'
            f"<style>{CSS}</style></head><body><div class=band></div><main>")
    top = ('<header><h1>내 환전 계획</h1><div class="sub">과거 환율 위치 + 뉴스 분석 + 원금 기준</div></header>'
           '<nav class="modes"><div class="pills"><a href="/">📈 실시간 환율</a>'
           '<a class="on" href="/plan" aria-current="page">🧭 반자동 환전</a></div></nav>')
    if msg:
        top += f'<div class="msg">{escape(msg)}</div>'
    if not plan:
        why = escape(error) if error else "예산 설정(/var/lib/fx-live/config.yaml)이 없거나 아직 환율을 받는 중입니다. 1분 뒤 새로고침하세요."
        return head + top + f'<section class="card"><div class="empty">{why}</div></section></main></body></html>'

    upd = dt.datetime.fromtimestamp(plan["updated"], KST).strftime("%m/%d %H:%M")
    goals = '<div class="goals">' + "".join(_goal_card(g) for g in plan["goals"]) + "</div>"

    news = ""
    for c, o in plan["outlooks"].items():
        drivers = "".join(f"<li>{escape(d)}</li>" for d in o.get("drivers", []))
        news += (f'<p><b>{c}</b> 뉴스 점수 {o["score"]:+.2f} · 확신 {o["confidence"]:.0%}<br>'
                 f'<span class="small">{escape(o["summary"])}</span></p>'
                 + (f'<ul class="news small">{drivers}</ul>' if drivers else ""))
    news_card = (f'<section class="card" style="margin-top:16px"><p class="card-title">뉴스 판단</p>'
                 f'<p class="card-sub">점수 +는 외화가 오를 전망(빨리 사는 게 유리) · 최종 점수에 '
                 f'{plan["news_weight"]:.0%} 반영 · 계산 {upd}</p>{news}</section>')

    opts = "".join(f'<option value="{escape(g.name)}">{escape(g.name)} ({g.currency})</option>' for g in (cfg.goals if cfg else []))
    first = plan["goals"][0] if plan["goals"] else None
    rate_hint = ""
    if first:
        rate_hint = f'{first["rate"] * (100 if first["currency"] == "JPY" else 1):.2f}'
    form = f"""<section class="card"><p class="card-title">환전 기록하기</p>
      <p class="card-sub">토스에서 환전한 뒤 입력하세요 (텔레그램 알림의 버튼으로도 기록됩니다). 엔화 환율은 100엔 기준으로 써도 됩니다.</p>
      <form method="post" action="/plan/record">
        <label>목표<select name="goal">{opts}</select></label>
        <label>외화 금액<input name="foreign" inputmode="decimal" required placeholder="예: 300"></label>
        <label>환율<input name="rate" inputmode="decimal" required value="{rate_hint}"></label>
        <button type="submit">기록</button>
      </form></section>"""

    rows = "".join(
        f'<tr><td>{p["date"]}</td><td>{escape(p["goal"])}</td><td>{p["foreign"]:,.2f} {p["currency"]}</td>'
        f'<td>{fmt(p["currency"], p["rate"])}</td><td>{p["krw"]:,.0f}원</td></tr>'
        for p in reversed(plan["purchases"]))
    table = ('<section class="card"><p class="card-title">환전 기록</p><p class="card-sub">최근 50건</p>'
             + (f'<table><tr><th>날짜</th><th>목표</th><th>외화</th><th>환율</th><th>원화</th></tr>{rows}</table>'
                if rows else '<div class="empty">아직 기록이 없습니다.</div>') + "</section>")
    return head + top + goals + news_card + form + table + "</main></body></html>"
