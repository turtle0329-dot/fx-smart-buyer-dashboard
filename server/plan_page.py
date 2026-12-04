"""/plan 페이지 (비밀번호 보호): 이번 주 환전 계획 · 원금 사용 현황 · 뉴스 판단 · 구매 기록."""
from __future__ import annotations

import datetime as dt
import json
from html import escape

from fxbuyer import extras, freeview, market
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
@media (max-width:640px) { form { grid-template-columns:1fr 1fr; } form button { grid-column:span 2; }
  header { padding-top:30px; } .theme { top:10px; } }
.jump { display:flex; flex-wrap:wrap; justify-content:center; gap:6px; margin:-6px 0 18px; }
.jump a { font-size:13px; font-weight:700; color:var(--text); text-decoration:none; background:var(--card);
          border:1px solid var(--line); border-radius:999px; padding:6px 12px; }
.jump a:hover { border-color:var(--accent); color:var(--accent); }
.section-h { font-size:18px; font-weight:800; margin:26px 0 10px; }
.tools { display:grid; grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); gap:16px; }
.tools .card { margin:0; scroll-margin-top:12px; }
.tools .wide { grid-column:1 / -1; }
.tools form, form.row { display:flex; flex-wrap:wrap; gap:8px; align-items:center; }
.tools form input { flex:1 1 100px; width:auto; min-width:0; }
.tools form button { flex:0 0 auto; }
.scroll th, .scroll td { white-space:nowrap; }
.tools form select { flex:0 0 auto; width:auto; }
.calc-out { margin-top:12px; font-size:14px; line-height:1.7; min-height:3.4em; }
.calc-out b { font-size:22px; font-weight:800; font-variant-numeric:tabular-nums; }
.list { list-style:none; padding:0; margin:0 0 12px; }
.list li { display:flex; justify-content:space-between; align-items:center; padding:7px 0; border-bottom:1px dashed var(--line); font-size:14px; }
.list form { display:inline; }
button.ghost { background:transparent; color:var(--muted); border:1px solid var(--line); padding:4px 10px; font-size:12px; }
.move { display:grid; gap:12px; }
.move-row { display:grid; grid-template-columns:44px 1fr auto; gap:10px; align-items:center; font-size:14px; }
.meter { position:relative; height:10px; background:var(--track); border-radius:99px; }
.meter i { position:absolute; top:0; height:100%; border-radius:99px; }
.meter .mid { position:absolute; left:50%; top:-3px; width:2px; height:16px; background:var(--muted); }
.meter .th { position:absolute; top:-3px; width:1px; height:16px; background:var(--line); border-left:1px dashed var(--muted); }
.up { color:var(--up); } .down { color:var(--down); }
.save { font-size:24px; font-weight:800; font-variant-numeric:tabular-nums; }
.advice { white-space:pre-line; font-size:14px; background:var(--accent-soft); border-radius:12px; padding:12px 14px; margin-top:12px; }
.scroll { overflow-x:auto; -webkit-overflow-scrolling:touch; }
.scroll table { min-width:560px; }
.recs { display:grid; }
.rec { display:flex; justify-content:space-between; align-items:center; gap:10px; padding:10px 0; border-bottom:1px dashed var(--line); }
.rec b { font-size:16px; font-variant-numeric:tabular-nums; }
.rec-krw { color:var(--muted); font-size:14px; margin-left:4px; font-variant-numeric:tabular-nums; }
.rec form { display:block; flex:none; }
.rec button.ghost { padding:5px 10px; }
.theme { position:absolute; top:18px; right:16px; background:var(--card); color:var(--text); border:1px solid var(--line);
         padding:6px 12px; font-size:13px; border-radius:999px; }
main { position:relative; }
.tabbar { display:none; }
.goal-top .big { white-space:nowrap; font-size:clamp(22px, 6.4vw, 28px); }
.goal-top > div:last-child { min-width:0; }
@media (max-width:640px) { .ring { width:92px; } .goal-top { gap:12px; } }
.week { display:flex; flex-wrap:wrap; gap:10px; align-items:center; justify-content:space-between;
        background:var(--accent-soft); border-radius:14px; padding:12px 14px; margin-top:14px; }
.week-amt { font-size:20px; font-weight:800; font-variant-numeric:tabular-nums; margin:2px 0; }
.week .toss-btn { margin-top:0; }
.toss-btn { display:inline-flex; align-items:center; gap:6px; margin-top:12px; background:#3182f6; color:#fff !important;
            font-weight:700; font-size:15px; text-decoration:none; padding:11px 18px; border-radius:14px;
            box-shadow:0 4px 14px rgba(49,130,246,.28); letter-spacing:-.2px; }
.toss-btn span { font-size:18px; line-height:1; }
.toss-btn:active { transform:scale(.97); background:#1b64da; }
.tp { max-width:420px; margin:0 auto; padding:28px 4px calc(110px + env(safe-area-inset-bottom)); }
.tp-cap { color:var(--muted); font-size:14px; font-weight:600; }
.tp-h { font-size:24px; font-weight:800; letter-spacing:-.6px; margin:6px 0 26px; line-height:1.35; }
.tp-card { background:var(--card); border-radius:22px; padding:22px 20px; }
.tp-lbl { color:var(--muted); font-size:14px; }
.tp-amt { font-size:38px; font-weight:800; letter-spacing:-1.2px; font-variant-numeric:tabular-nums; margin:4px 0 2px; }
.tp-sub { color:var(--muted); font-size:15px; }
.tp-copy { margin-top:16px; background:var(--bg); color:var(--text); border-radius:12px; padding:10px 14px; font-size:14px; font-weight:700; }
.tp-steps { list-style:none; padding:0; margin:22px 0 0; counter-reset:s; }
.tp-steps li { counter-increment:s; display:flex; gap:12px; align-items:flex-start; padding:9px 0; font-size:15px; color:var(--text); }
.tp-steps li::before { content:counter(s); flex:none; width:24px; height:24px; border-radius:50%; background:rgba(49,130,246,.14);
                       color:#3182f6; font-size:13px; font-weight:800; display:grid; place-items:center; }
.tp-bottom { position:fixed; left:0; right:0; bottom:0; padding:12px 16px calc(14px + env(safe-area-inset-bottom));
             background:linear-gradient(to top, var(--bg) 70%, transparent); }
.tp-go { display:block; max-width:420px; margin:0 auto; text-align:center; background:#3182f6; color:#fff !important; font-size:17px;
         font-weight:700; text-decoration:none; padding:17px; border-radius:16px; letter-spacing:-.3px; }
.tp-go:active { background:#1b64da; }
.tp-alt { text-align:center; font-size:13px; color:var(--muted); margin-top:10px; }
.curpick { display:none; }
.install { display:none; align-items:center; gap:10px; background:var(--card); border:1px solid var(--line);
           border-radius:14px; padding:10px 12px; margin-bottom:14px; font-size:13px; }
.install img { width:36px; height:36px; border-radius:9px; flex:none; }
.install .x { margin-left:auto; background:transparent; color:var(--muted); padding:4px 8px; }
.logout { text-align:center; margin-top:8px; }
@media (max-width:640px) {
  .jump { display:none; }
  body { padding-bottom:calc(64px + env(safe-area-inset-bottom)); }
  .tabbar { display:flex; position:fixed; left:0; right:0; bottom:0; z-index:10; background:var(--card);
            border-top:1px solid var(--line); padding:6px 4px calc(6px + env(safe-area-inset-bottom)); }
  .tabbar a { flex:1; display:flex; flex-direction:column; align-items:center; gap:2px; text-decoration:none;
              color:var(--muted); font-size:10.5px; font-weight:700; padding:4px 0; border-radius:10px; }
  .tabbar a span { font-size:20px; line-height:1.1; filter:grayscale(1); opacity:.7; }
  .tabbar a.on { color:var(--accent); }
  .tabbar a.on span { filter:none; opacity:1; }
  :root[data-theme="dark"] .tabbar { box-shadow:0 -4px 18px rgba(0,0,0,.35); }
}
@media (max-width:640px) {
  body.tabbed [data-sec]:not(.tab-on), body.tabbed #tools { display:none !important; }
  body.tabbed .tools { margin-top:16px; }
  body.tabbed header { margin-bottom:10px; padding-top:4px; }
  body.tabbed .curpick { display:flex; justify-content:center; margin:0 0 12px; }
  body.tabbed .curpick .pills { display:inline-flex; gap:6px; background:var(--card); border:1px solid var(--line);
                                border-radius:999px; padding:4px; }
  body.tabbed .curpick button { background:transparent; color:var(--muted); padding:8px 26px; border-radius:999px; font-size:15px; }
  body.tabbed .curpick button[aria-selected="true"] { background:var(--accent); color:#fff; }
  :root[data-theme="dark"] body.tabbed .curpick button[aria-selected="true"] { box-shadow:0 0 14px rgba(91,194,242,.55); }
  body.tabbed.cur-filter [data-cur]:not(.cur-on) { display:none !important; }
  body.tabbed header h1 { font-size:19px; }
  body.tabbed header .sub { display:none; }
  body.tabbed .modes { margin:0 0 12px; }
  body.tabbed .pills a { padding:6px 16px; font-size:13px; }
  body.tabbed .theme { top:8px; padding:4px 10px; font-size:12px; }
  body.tabbed main { min-height:calc(100vh - 80px); }
}
@media (display-mode: standalone) { main { padding-top:calc(22px + env(safe-area-inset-top)); } .band { display:none; } }
.login { max-width:360px; margin:12vh auto 0; text-align:center; }
.login img { width:84px; height:84px; border-radius:20px; box-shadow:0 8px 24px rgba(47,151,214,.35); }
.login form { display:grid; grid-template-columns:1fr; gap:10px; margin-top:20px; }
.login input { font-size:17px; padding:12px 14px; text-align:center; }
.login button { padding:13px; font-size:16px; }
.err { color:var(--up); font-size:13px; margin-top:10px; }
.brief { border:1px solid var(--accent); border-radius:14px; padding:12px 14px; margin:8px 0 12px; }
:root[data-theme="dark"] .brief { box-shadow:0 0 14px rgba(91,194,242,.25); }
.brief-h { font-weight:800; font-size:14px; margin-bottom:6px; }
.brief-t { font-size:14px; line-height:1.7; }
.tiles { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:10px; margin:10px 0 4px; }
.tile { background:var(--bg); border-radius:12px; padding:10px 12px; }
.tile b { display:block; font-size:18px; font-variant-numeric:tabular-nums; }
.tile .small { display:block; }
.verdict { display:grid; gap:10px; margin:6px 0 4px; }
.verdict > div { background:var(--accent-soft); border-radius:12px; padding:10px 12px; font-size:14px; }
.events { list-style:none; padding:0; margin:6px 0 0; }
.events li { display:flex; gap:10px; align-items:center; padding:6px 0; border-bottom:1px dashed var(--line); font-size:14px; }
.dday { flex:none; min-width:44px; text-align:center; font-size:12px; font-weight:800; color:#fff; background:var(--accent);
        border-radius:999px; padding:2px 8px; }
.dday.hot { background:var(--up); }
.heads { display:grid; grid-template-columns:repeat(auto-fit,minmax(280px,1fr)); gap:14px; margin-top:6px; }
.heads ul { list-style:none; padding:0; margin:6px 0 0; }
.heads li { padding:5px 0; border-bottom:1px dashed var(--line); font-size:13px; line-height:1.45; }
.heads a { color:var(--text); text-decoration:none; } .heads a:hover { color:var(--accent); }
.sub-h { font-weight:800; font-size:14px; margin:16px 0 2px; }
.note { font-size:12px; color:var(--muted); margin-top:8px; }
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
    fx = (lambda v: f"{v:,.2f} USD") if cur == "USD" else (lambda v: f"{v:,.0f} JPY")
    # 위: 지금까지 환전한 금액
    avg = fmt(cur, g["avg_rate"]) if g.get("avg_rate") else None
    bought = g["bought_foreign"] or 0
    big = f"${bought:,.2f}" if cur == "USD" else f"¥{bought:,.0f}"
    total = (f'<div class="small">지금까지 환전</div><div class="big">{big}</div>'
             f'<div class="small">{spent:,.0f}원 사용' + (f' · 평균 {avg}' if avg else "") + "</div>")
    if budget:
        total += f'<div class="small">남은 원금 {max(0, budget - spent):,.0f}원</div>'
    # 아래: 이번 주 남은 권장 금액 + 토스 버튼
    if g["buy_krw"] and g["buy_krw"] >= 1000:
        q = f'cur={cur}&f={g["buy_foreign"]:.2f}&krw={g["buy_krw"]:.0f}'
        week = (f'<div class="week"><div><div class="small">이번 주 남은 권장 금액</div>'
                f'<div class="week-amt">{g["buy_krw"]:,.0f}원 <span class="small">≈ {fx(g["buy_foreign"])}</span></div>'
                f'<div class="small">오늘 최저가 신호가 오면 텔레그램으로 알려드려요</div></div>'
                f'<a class="toss-btn" href="/go/toss?{q}">토스에서 환전하기 <span>›</span></a></div>')
    elif g["buy_krw"] is not None:
        week = '<div class="week"><div class="small">이번 주 권장 금액을 모두 환전했어요 ✅</div></div>'
    else:
        week = '<div class="week"><div class="small">목표 금액이 설정되지 않았어요</div></div>'
    kind = (f'월 예산 {g["monthly_krw"]:,.0f}원' if g["type"] == "invest" and g.get("monthly_krw")
            else f'출발일 {g.get("deadline") or "미정"}')
    rows = [
        ("판단 점수", f'{g["score"]:+.2f} (기본의 {g["mult"]}배)'),
        ("과거 환율 위치", f'최근 120일 하위 {g["percentile"] * 100:.0f}%'),
        ("지금 환율", fmt(cur, g["rate"])),
    ]
    kv = "".join(f"<span>{escape(k)}</span><b>{escape(v)}</b>" for k, v in rows)
    return f"""<section class="card" data-cur="{escape(cur)}">
      <p class="card-title">{escape(g["goal"])} <span class="pill {escape(g["level"])}">{escape(g["label"])}</span></p>
      <p class="card-sub">{escape(kind)}{f" · 원금 {budget:,.0f}원" if budget else ""}</p>
      <div class="goal-top">{_ring(frac, f"{frac * 100:.0f}%", "원금 사용")}<div>{total}</div></div>
      {week}
      <div class="small" style="margin-top:10px">{escape(g["note"])}</div>
      <div class="kv">{kv}</div>
    </section>"""


JUMP = [("plan", "📋 계획"), ("world", "🌏 정세"), ("calc", "🧮 계산기"), ("alerts", "🎯 목표 알림"), ("move", "⚡ 오늘 변동"),
        ("report", "📊 월간 리포트"), ("leftover", "🧳 남은 엔화"), ("history", "📝 기록")]
CUR_KO = {"USD": "달러", "JPY": "엔"}


def _calc_card(x: dict) -> str:
    data = json.dumps({"rates": x["current"], "avg": x["avg"]}).replace("</", "<\\/")
    return f"""<section class="card" id="calc"><p class="card-title">🧮 환율 계산기</p>
      <p class="card-sub">여행 중 가격표나 주식 금액을 바로 원화로. 지금 환율과 내가 산 평균가로 계산해요.</p>
      <form onsubmit="return false"><input id="calc-amt" inputmode="decimal" placeholder="예: 3500" autocomplete="off">
        <select id="calc-cur"><option value="JPY">엔</option><option value="USD">달러</option><option value="KRW">원</option></select></form>
      <div class="calc-out" id="calc-out"><span class="small">금액을 입력하세요</span></div>
      <script>(function(){{var D={data};var a=document.getElementById("calc-amt"),c=document.getElementById("calc-cur"),o=document.getElementById("calc-out");
      function n(v,d){{return v.toLocaleString("ko-KR",{{maximumFractionDigits:d,minimumFractionDigits:d}});}}
      function rt(k,r){{return k==="JPY"?n(r*100,2)+"원/100엔":n(r,2)+"원/달러";}}
      function go(){{var v=parseFloat((a.value||"").replace(/,/g,""));var k=c.value;if(!(v>0)){{o.innerHTML='<span class="small">금액을 입력하세요</span>';return;}}
        if(k==="KRW"){{var h="";["USD","JPY"].forEach(function(x){{var r=D.rates[x];if(r)h+='<div><b>'+(x==="USD"?n(v/r,2)+" 달러":n(v/r,0)+" 엔")+'</b> <span class="small">지금 '+rt(x,r)+'</span></div>';}});o.innerHTML=h;return;}}
        var r=D.rates[k];if(!r){{o.textContent="아직 환율을 받는 중입니다.";return;}}
        var h='<div><b>'+n(v*r,0)+'원</b> <span class="small">지금 '+rt(k,r)+'</span></div>';
        if(D.avg[k])h+='<div class="small">내가 산 평균가 '+rt(k,D.avg[k])+' 기준 '+n(v*D.avg[k],0)+'원</div>';o.innerHTML=h;}}
      a.addEventListener("input",go);c.addEventListener("change",go);}})();</script></section>"""


def _alerts_card(x: dict) -> str:
    items = "".join(
        f'<li><span>{escape(a["cur"])} <b>{escape(fmt(a["cur"], a["rate"]))}</b> {"이하로 내려가면" if a["op"] == "<=" else "이상으로 오르면"}</span>'
        f'<form method="post" action="/plan/alert"><input type="hidden" name="action" value="del">'
        f'<input type="hidden" name="idx" value="{i}"><button class="ghost">삭제</button></form></li>'
        for i, a in enumerate(x["alerts"], 1))
    cur = x["current"]
    ph = lambda c: (f'{cur[c] * (100 if c == "JPY" else 1):,.0f}' if cur.get(c) else "")  # noqa: E731
    warn = "" if x["telegram"] else '<div class="note">⚠️ 텔레그램이 아직 연결되지 않아 알림이 가지 않습니다.</div>'
    return f"""<section class="card" id="alerts"><p class="card-title">🎯 목표 환율 알림</p>
      <p class="card-sub">이 가격이 되면 텔레그램으로 한 번 알려드려요. 엔화는 100엔 기준으로 입력.</p>
      {f'<ul class="list">{items}</ul>' if items else '<div class="empty" style="padding:6px 0 14px">설정된 알림이 없습니다.</div>'}
      <form method="post" action="/plan/alert"><input type="hidden" name="action" value="add">
        <select name="cur"><option value="JPY">엔화</option><option value="USD">달러</option></select>
        <input name="rate" inputmode="decimal" required placeholder="예: {ph('JPY') or '900'} (지금)">
        <button>추가</button></form>{warn}</section>"""


def _move_card(x: dict) -> str:
    pct = x["move_pct"] or 1.0
    span = pct * 2
    rows = ""
    for c in ("USD", "JPY"):
        p, prev = x["current"].get(c), x["prev"].get(c)
        if not p or not prev:
            rows += f'<div class="move-row" data-cur="{c}"><b>{c}</b><span class="small">전일 환율을 받는 중</span><span></span></div>'
            continue
        chg = (p / prev - 1) * 100
        w = min(abs(chg), span) / span * 50
        left = 50 if chg >= 0 else 50 - w
        color = "var(--up)" if chg >= 0 else "var(--down)"
        th = "".join(f'<span class="th" style="left:{50 + d * pct / span * 50:.1f}%"></span>' for d in (-1, 1))
        rows += (f'<div data-cur="{c}"><div class="move-row"><b>{c}</b><div class="meter">{th}<span class="mid"></span>'
                 f'<i style="left:{left:.1f}%;width:{w:.1f}%;background:{color}"></i></div>'
                 f'<span class="{"up" if chg >= 0 else "down"}"><b>{chg:+.2f}%</b></span></div>'
                 f'<div class="small" style="margin:2px 0 0 54px">지금 {escape(fmt(c, p))} · 전일 {escape(fmt(c, prev))}</div></div>')
    return f"""<section class="card" id="move"><p class="card-title">⚡ 오늘 변동</p>
      <p class="card-sub">전일 대비 ±{pct:g}%(점선)를 넘을 때마다 뉴스 요약과 함께 텔레그램 알림</p>
      <div class="move">{rows}</div>
      <div class="note">급등 땐 계획 금액만 나눠서, 급락 땐 오늘 최저가 신호를 기다려 보세요.</div></section>"""


def _report_card(x: dict) -> str:
    r = x["report"]
    opts = "".join(f'<option value="{m}"{" selected" if m == x["month"] else ""}>{m}</option>' for m in x["months"])
    sel = (f'<form method="get" action="/plan#report" class="row"><select name="month" onchange="this.form.submit()">{opts}</select>'
           '<noscript><button>보기</button></noscript></form>')
    if not r["items"]:
        body = '<div class="empty">이 달에는 환전 기록이 없습니다.</div>'
    else:
        trs = ""
        for it in r["items"]:
            c = it["cur"]
            fx = f'{it["foreign"]:,.2f} USD' if c == "USD" else f'{it["foreign"]:,.0f}엔'
            cmp1 = escape(extras.won(it["save_first"])) if it["first"] is not None else "-"
            cmp2 = escape(extras.won(it["save_mean"])) if it["mean"] is not None else "-"
            trs += (f'<tr><td>{c}</td><td>{it["count"]}번</td><td>{it["krw"]:,.0f}원 → {fx}</td>'
                    f'<td>{escape(fmt(c, it["avg"]))}</td><td>{cmp1}</td><td>{cmp2}</td></tr>')
        has = any(it["first"] is not None for it in r["items"])
        total = (f'<div class="small">1일에 한 번에 샀을 때보다</div><div class="save">{escape(extras.won(r["save_first"]))}</div>'
                 f'<div class="small" style="margin-bottom:12px">그달 평균 환율 대비 {escape(extras.won(r["save_mean"]))}</div>') if has else ""
        body = (total + '<div class="scroll"><table><tr><th>통화</th><th>횟수</th><th>환전</th><th>내 평균</th>'
                f'<th>1일 대비</th><th>월평균 대비</th></tr>{trs}</table></div>')
    return f"""<section class="card wide" id="report"><p class="card-title">📊 월간 절약 리포트</p>
      <p class="card-sub">나눠 사서 얼마나 아꼈는지. 매달 1일 09시에 지난달 결과가 텔레그램으로도 옵니다.</p>
      {sel}<div style="margin-top:12px">{body}</div></section>"""


def _leftover_card(x: dict) -> str:
    lo = x.get("leftover") or {}
    amt = f'{lo["amount"]:.0f}' if lo.get("amount") else ""
    adv = f'<div class="advice">{escape(x["leftover_advice"])}</div>' if x.get("leftover_advice") else ""
    clear = ('<form method="post" action="/plan/leftover" style="margin-top:8px"><input type="hidden" name="amount" value="0">'
             '<button class="ghost">다 썼어요 (지우기)</button></form>') if amt else ""
    return f"""<section class="card" id="leftover" data-cur="JPY"><p class="card-title">🧳 여행 후 남은 엔화</p>
      <p class="card-sub">보관할지 원화로 되팔지 알려드리고, 엔화가 비쌀 때(최근 120일 상위 20%) 주 1회 알림을 보내요.</p>
      <form method="post" action="/plan/leftover"><input name="amount" inputmode="numeric" required placeholder="남은 엔화 예: 30000" value="{amt}">
        <button>판단 받기</button></form>{adv}{clear}</section>"""


def _brief_line(line: str) -> str:
    """💵 줄은 달러, 💴 줄은 엔화 화면에만, 나머지는 둘 다."""
    cur = "USD" if line.startswith("💵") else ("JPY" if line.startswith("💴") else "USD JPY")
    return f'<div data-cur="{cur}">{escape(line)}</div>'


def _briefing(plan: dict) -> str:
    b = plan.get("briefing") or {}
    if not b.get("text"):
        return ""
    src = "Gemini 무료 AI가 작성" if b.get("source") == "gemini" else "자동 요약 (AI 키 없음)"
    return (f'<div class="brief"><div class="brief-h">🤖 오늘의 브리핑 <span class="small">{src}</span></div>'
            f'<div class="brief-t">{"".join(_brief_line(l) for l in b["text"].splitlines())}</div></div>')


def _world_card(plan: dict, upd: str) -> str:
    """🌏 국제 정세: 종합 판단 · 시장 지표 · 금리 일정 · 헤드라인."""
    claude = plan.get("news_mode") == "claude"
    mode = "Claude 뉴스 분석" if claude else "무료 분석 (시장 지표 + 뉴스 키워드 + 금리 일정)"
    verdict = ""
    for c, o in plan["outlooks"].items():
        drivers = " · ".join(escape(d) for d in o.get("drivers", []))
        verdict += (f'<div data-cur="{c}"><b>{c}</b> 점수 {o["score"]:+.2f} · 확신 {o["confidence"]:.0%}<br>{escape(o["summary"])}'
                    + (f'<div class="small">{drivers}</div>' if drivers else "") + "</div>")
    w = plan.get("world") or {}
    tiles = ""
    for key, it in (w.get("market") or {}).items():
        cls = "up" if it["chg5"] > 0 else "down"
        rel = " ".join(c for c, ws in freeview.MARKET_WEIGHTS.items() if any(k == key for k, _ in ws)) or "USD JPY"
        tiles += (f'<div class="tile" data-cur="{rel}"><span class="small">{escape(it["name"])}</span><b>{it["last"]:,.2f}</b>'
                  f'<span class="{cls}" style="font-weight:700">5일 {escape(market.fmt_change(it))}</span>'
                  f'<span class="small">{escape(it["desc"])}</span></div>')
    tiles = f'<div class="tiles">{tiles}</div>' if tiles else '<div class="small">시장 지표를 받는 중입니다.</div>'
    evs = w.get("events") or []
    if evs:
        ev = "".join(f'<li data-cur="{" ".join(e["currencies"])}"><span class="dday{" hot" if e["days"] <= 1 else ""}">{freeview.dday(e["days"])}</span>'
                     f'<span>{escape(e["date"])} <b>{escape(e["name"])}</b>'
                     f'{" · " + escape(e["note"]) if e["note"] else ""}</span></li>' for e in evs)
        ev += "".join(f'<li data-cur="{c}" class="small">2주 안에 {"달러" if c == "USD" else "엔화"} 관련 금리 결정이 없어요.</li>'
                      for c in ("USD", "JPY") if not any(c in e["currencies"] for e in evs))
        ev = f'<ul class="events">{ev}</ul><div class="note">발표 전날 18시에 텔레그램으로 알려드려요. 발표 전후엔 나눠서 환전하세요.</div>'
    elif w.get("calendar_count"):
        ev = '<div class="small">2주 안에 예정된 금리 결정이 없어요.</div>'
    else:
        ev = ('<div class="small">금리 결정 일정이 아직 입력되지 않았어요 '
              '(서버의 /var/lib/fx-live/cb_calendar.yaml).</div>')
    heads = ""
    for c in ("USD", "JPY"):
        h = (w.get("headlines") or {}).get(c) or {}
        lis = ""
        for i in h.get("items", [])[:5]:
            t = escape(i["title"])
            lis += (f'<li><a href="{escape(i["link"])}" target="_blank" rel="noopener noreferrer">{t}</a></li>'
                    if i.get("link") else f"<li>{t}</li>")
        heads += (f'<div data-cur="{c}"><b>{"💵 달러" if c == "USD" else "💴 엔화"}</b> '
                  f'<span class="small">키워드 강세 {h.get("up", 0)} · 약세 {h.get("down", 0)}</span>'
                  f'<ul>{lis or "<li class=small>헤드라인 없음</li>"}</ul></div>')
    return (f'<section class="card" id="world" style="margin-top:16px;scroll-margin-top:12px">'
            f'<p class="card-title">🌏 국제 정세</p>'
            f'<p class="card-sub">{escape(mode)} · 점수 +는 외화가 오를 전망(빨리 사는 게 유리) · '
            f'최종 점수에 {plan["news_weight"]:.0%} 반영 · 계산 {upd}</p>'
            f'{_briefing(plan)}<div class="verdict">{verdict}</div>'
            f'<p class="sub-h">📈 시장 지표</p>{tiles}'
            f'<p class="sub-h">📅 금리 결정 일정 (2주)</p>{ev}'
            f'<p class="sub-h">📰 오늘의 환율 뉴스</p><div class="heads">{heads}</div></section>')


def _auto_card(x: dict) -> str:
    url = x.get("hook_url") or ""
    if url:
        box = (f'<div class="advice" style="word-break:break-all;font-size:12px">{escape(url)}</div>'
               f'<button class="ghost" id="hook-copy" data-v="{escape(url)}" style="margin-top:8px">주소 복사</button>'
               '<script>(function(){var b=document.getElementById("hook-copy");b.onclick=function(){var v=b.getAttribute("data-v");'
               '(navigator.clipboard?navigator.clipboard.writeText(v):Promise.reject()).then(function(){b.textContent="복사했어요";},'
               'function(){prompt("길게 눌러 복사하세요",v);});};})();</script>')
    else:
        box = '<div class="small">서버 주소 설정이 없어요. SSH에서 update.sh를 한 번 실행해 주세요.</div>'
    return f"""<section class="card" id="autorec"><p class="card-title">📝 환전 기록하는 법</p>
      <ol class="small" style="line-height:1.8;padding-left:18px;margin:0 0 12px">
        <li><b>캡처 보내기</b>: 토스 '○○ JPY 샀어요' 화면을 캡처 → 공유 → 텔레그램 봇 (금액·환율 자동으로 읽어요)</li>
        <li><b>짧게 입력</b>: 텔레그램에 <b>30000엔 샀어</b> 또는 <b>100달러 샀어</b></li>
        <li><b>버튼</b>: 환전 알림의 [✅ 환전했어요]</li>
      </ol>
      <p class="card-sub" style="margin-top:4px">완전 자동(선택, 안드로이드 MacroDroid): 토스 알림을 폰이 읽어 이 주소로 보내요. 이 주소는 비밀번호처럼 남에게 알려주지 마세요.</p>
      {box}
      <details style="margin-top:12px"><summary class="small" style="cursor:pointer">MacroDroid 설정 방법 보기 (선택)</summary>
      <ol class="small" style="line-height:1.8;padding-left:18px;margin:8px 0 0">
        <li>플레이스토어에서 <b>MacroDroid</b> 설치 → 매크로 추가</li>
        <li>트리거: <b>알림 → 알림 수신</b> → 앱 <b>토스</b> 선택 (알림 접근 권한 허용)</li>
        <li>동작: <b>웹 상호작용 → HTTP 요청</b> → 방법 <b>POST</b>, URL에 위 주소 붙여넣기</li>
        <li>본문(Body)에 <b>[notification_title] [notification]</b> 입력, 형식 text/plain</li>
        <li>저장 후 매크로 <b>테스트 실행</b> → 텔레그램에 "연결 확인"이 오면 끝</li>
      </ol></details></section>"""


def _tools(x: dict | None) -> str:
    if not x:
        return ""
    return ('<h2 class="section-h" id="tools">생활 도구</h2><div class="tools">'
            + _calc_card(x) + _alerts_card(x) + _move_card(x) + _leftover_card(x) + _report_card(x) + "</div>")


TABS = [("plan", "📋", "계획"), ("world", "🌏", "정세"), ("calc", "🧮", "계산기"), ("alerts", "🎯", "알림"), ("report", "📊", "리포트")]

APP_JS = """<script>
(function(){
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(function(){});
  var r = document.documentElement, meta = document.querySelector('meta[name="theme-color"]');
  function tc(){ if (meta) meta.content = r.dataset.theme === "dark" ? "#16212c" : "#ffffff"; }
  tc(); new MutationObserver(tc).observe(r, {attributes:true, attributeFilter:["data-theme"]});
  var standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone;
  // 앱을 다시 열면(1분 이상 지난 뒤) 최신 환율로 새로고침
  var hid = 0;
  document.addEventListener("visibilitychange", function(){
    if (document.hidden) hid = Date.now();
    else if (hid && Date.now() - hid > 60000 && !document.activeElement.matches("input")) location.reload();
  });
  // 홈 화면에 추가 안내 (폰 브라우저에서만, 닫으면 다시 안 보임)
  var box = document.getElementById("install");
  if (box && !standalone && innerWidth <= 640) {
    var off = false; try { off = localStorage.getItem("fx-install-off") === "1"; } catch(e) {}
    var ios = /iphone|ipad|ipod/i.test(navigator.userAgent), txt = document.getElementById("install-txt"), deferred;
    if (!off && ios) { txt.innerHTML = "<b>앱처럼 쓰기</b><br>Safari 아래 공유 버튼 → <b>홈 화면에 추가</b>"; box.style.display = "flex"; }
    window.addEventListener("beforeinstallprompt", function(e){
      e.preventDefault(); deferred = e; if (off) return;
      txt.innerHTML = "<b>앱으로 설치</b><br>홈 화면에서 바로 열 수 있어요"; box.style.display = "flex";
      var b = document.getElementById("install-go"); b.style.display = "inline-block";
      b.onclick = function(){ deferred.prompt(); deferred.userChoice.then(function(){ box.style.display = "none"; }); };
    });
    document.getElementById("install-x").onclick = function(){ box.style.display = "none"; try { localStorage.setItem("fx-install-off", "1"); } catch(e) {} };
  }
  // 폰: 아래 탭을 누르면 그 탭의 카드만 보임 (PC는 전체 표시)
  var tabs = document.querySelectorAll(".tabbar a");
  var MAP = {curpick:"plan", plan:"plan", leftover:"plan", autorec:"plan", record:"plan", history:"plan", logout:"plan", world:"world", move:"world",
             calc:"calc", alerts:"alerts", report:"report"};
  var mq = matchMedia("(max-width: 640px)"), cur = "plan";
  Object.keys(MAP).forEach(function(id){ var el = document.getElementById(id); if (el) el.setAttribute("data-sec", MAP[id]); });
  var cp = document.getElementById("curpick"); if (cp) cp.setAttribute("data-sec", "plan world");  // 계획·정세 탭에 전환 버튼
  function show(tab, top){
    cur = MAP[tab] || "plan";
    tabs.forEach(function(a){ a.classList.toggle("on", a.dataset.tab === cur); });
    if (!mq.matches) { document.body.classList.remove("tabbed"); return; }
    document.body.classList.add("tabbed");
    document.querySelectorAll("[data-sec]").forEach(function(el){ el.classList.toggle("tab-on", el.getAttribute("data-sec").split(" ").indexOf(cur) >= 0); });
    try { localStorage.setItem("fx-plantab", cur); } catch(e) {}
    if (top) scrollTo(0, 0);
  }
  if (tabs.length) {
    tabs.forEach(function(a){ a.addEventListener("click", function(e){
      if (!mq.matches) return;            // PC: 원래처럼 해당 위치로 이동
      e.preventDefault(); show(a.dataset.tab, true);
      history.replaceState(null, "", "#" + a.dataset.tab);
    }); });
    var h = location.hash.slice(1), saved = "plan";
    try { saved = localStorage.getItem("fx-plantab") || "plan"; } catch(e) {}
    show(MAP[h] ? h : saved, false);
    if (MAP[h] && mq.matches) { var el = document.getElementById(h); if (el) setTimeout(function(){ el.scrollIntoView(); }, 0); }
    (mq.addEventListener ? mq.addEventListener("change", function(){ show(cur, false); }) : mq.addListener(function(){ show(cur, false); }));
  }
  // 계획 탭: 실시간 환율 화면처럼 달러/엔화 전환 (선택은 실시간 화면과 공유)
  var pills = document.querySelectorAll("[data-cur-btn]");
  function pickCur(c){
    document.body.classList.add("cur-filter");
    document.querySelectorAll("[data-cur]").forEach(function(el){ el.classList.toggle("cur-on", el.getAttribute("data-cur").split(" ").indexOf(c) >= 0); });
    pills.forEach(function(b){ b.setAttribute("aria-selected", b.getAttribute("data-cur-btn") === c); });
    var sel = document.querySelector('#record select[name="goal"]'), rate = document.querySelector('#record input[name="rate"]');
    if (sel) for (var i = 0; i < sel.options.length; i++) if (sel.options[i].getAttribute("data-cur") === c) {
      sel.selectedIndex = i; if (rate && sel.options[i].getAttribute("data-rate") !== "0.00") rate.value = sel.options[i].getAttribute("data-rate"); break;
    }
    try { localStorage.setItem("fx-tab", c); } catch(e) {}
  }
  if (pills.length) {
    pills.forEach(function(b){ b.addEventListener("click", function(){ pickCur(b.getAttribute("data-cur-btn")); }); });
    var c0 = "USD"; try { c0 = localStorage.getItem("fx-tab") || "USD"; } catch(e) {}
    if (!document.querySelector('[data-cur-btn="' + c0 + '"]')) c0 = pills[0].getAttribute("data-cur-btn");
    pickCur(c0);
  }
})();
</script>"""


def _head(title: str) -> str:
    return ('<!doctype html><html lang="ko" data-theme="light"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'
            f'<title>{escape(title)}</title>'
            '<link rel="manifest" href="/manifest.webmanifest">'
            '<link rel="icon" href="/icons/icon-192.png">'
            '<link rel="apple-touch-icon" href="/icons/apple-touch-icon.png">'
            '<meta name="apple-mobile-web-app-capable" content="yes">'
            '<meta name="mobile-web-app-capable" content="yes">'
            '<meta name="apple-mobile-web-app-title" content="환전">'
            '<meta name="apple-mobile-web-app-status-bar-style" content="default">'
            '<meta name="theme-color" content="#ffffff">'
            '<script>try{var t=localStorage.getItem("fx-theme2");if(t)document.documentElement.dataset.theme=t;}catch(e){}</script>'
            f"<style>{CSS}</style></head><body><div class=band></div><main>")


def toss_page(cur: str, foreign: str, krw: str) -> str:
    """토스 앱을 열고, 권장 금액을 크게 보여주며 복사 버튼 제공. 값은 링크에 담긴 것만 사용."""
    cur = cur if cur in ("USD", "JPY") else ""
    try:
        f = float(foreign)
        k = int(float(krw))
    except ValueError:
        f, k = 0.0, 0
    name = {"USD": "달러", "JPY": "엔화"}.get(cur, "외화")
    amt = (f"{f:,.2f} USD" if cur == "USD" else f"{f:,.0f}엔") if f else ""
    body = (f'<div class="tp"><div class="tp-cap">환전 도우미</div>'
            f'<div class="tp-h">토스에서<br>{name}를 환전할 차례예요</div>')
    if k:
        body += (f'<div class="tp-card"><div class="tp-lbl">권장 환전 금액</div>'
                 f'<div class="tp-amt">{k:,}원</div><div class="tp-sub">≈ {escape(amt)}</div>'
                 f'<button class="tp-copy" id="copy" data-v="{k}">금액 복사</button></div>')
    body += ('<ol class="tp-steps"><li>토스에서 외화통장을 열어요</li><li>환전을 누르고 금액을 붙여넣어요</li>'
             '<li>환전 후 텔레그램 알림의 [✅ 환전했어요]를 눌러 기록해요</li></ol></div>'
             '<div class="tp-bottom"><a class="tp-go" id="open" href="supertoss://">토스 앱 열기</a>'
             '<div class="tp-alt">앱이 안 열리면 <a href="https://toss.im">toss.im</a></div></div>')
    js = """<script>(function(){
  var a = document.getElementById("open");
  if (/android/i.test(navigator.userAgent)) a.href = "intent://#Intent;scheme=supertoss;package=viva.republica.toss;end";
  var c = document.getElementById("copy");
  if (c) c.onclick = function(){
    var v = c.getAttribute("data-v");
    (navigator.clipboard ? navigator.clipboard.writeText(v) : Promise.reject()).then(function(){ c.textContent = "복사했어요"; },
      function(){ prompt("금액을 길게 눌러 복사하세요", v); });
  };
  setTimeout(function(){ location.href = a.href; }, 400);  // 바로 열기 시도 (막히면 버튼을 누르면 돼요)
})();</script>"""
    return _head("토스 열기") + body + js + "</main></body></html>"


def login_page(failed: bool) -> str:
    err = '<div class="err">비밀번호가 맞지 않아요. 다시 입력하세요.</div>' if failed else ""
    return (_head("환전 도우미 로그인") + '<div class="login"><img src="/icons/icon-192.png" alt="">'
            '<h1 style="margin-top:16px">환전 도우미</h1><div class="sub">서버 설치 때 받은 비밀번호를 입력하세요</div>'
            '<form method="post" action="/plan/login">'
            '<input type="password" name="password" autocomplete="current-password" required placeholder="비밀번호" autofocus>'
            '<button>로그인</button></form>' + err
            + f'<div class="small" style="margin-top:14px">한 번 로그인하면 {90}일 동안 유지돼요</div></div>'
            + APP_JS + "</main></body></html>")


def _app_chrome() -> str:
    install = ('<div class="install" id="install"><img src="/icons/icon-192.png" alt="">'
               '<span id="install-txt"></span>'
               '<button id="install-go" style="display:none;padding:7px 12px">설치</button>'
               '<button class="x" id="install-x" aria-label="닫기">✕</button></div>')
    tabbar = ('<nav class="tabbar">' + "".join(f'<a href="#{k}" data-tab="{k}"><span>{i}</span>{t}</a>' for k, i, t in TABS) + "</nav>")
    logout = ('<form class="logout" id="logout" method="post" action="/plan/logout">'
              '<button class="ghost">로그아웃</button></form>')
    return install, tabbar + logout + APP_JS


def render(plan: dict | None, cfg, error: str | None, msg: str, ext: dict | None = None) -> str:
    head = _head("내 환전 계획")
    install, tail = _app_chrome()
    top = ('<button class="theme" id="themeBtn" type="button">🌙 다크</button>'
           '<script>(function(){var b=document.getElementById("themeBtn"),r=document.documentElement;'
           'function p(){b.textContent=r.dataset.theme==="dark"?"☀️ 라이트":"🌙 다크";}p();'
           'b.onclick=function(){r.dataset.theme=r.dataset.theme==="dark"?"light":"dark";'
           'try{localStorage.setItem("fx-theme2",r.dataset.theme);}catch(e){}p();};})();</script>'
           '<header><h1>내 환전 계획</h1><div class="sub">과거 환율 위치 + 뉴스 분석 + 원금 기준</div></header>'
           '<nav class="modes"><div class="pills"><a href="/">📈 실시간 환율</a>'
           '<a class="on" href="/plan" aria-current="page">🧭 반자동 환전</a></div></nav>')
    top += '<nav class="jump">' + "".join(f'<a href="#{k}">{v}</a>' for k, v in JUMP) + "</nav>" + install
    if msg:
        top += f'<div class="msg">{escape(msg)}</div>'
    if not plan:
        why = escape(error) if error else "예산 설정(/var/lib/fx-live/config.yaml)이 없거나 아직 환율을 받는 중입니다. 1분 뒤 새로고침하세요."
        return (head + top + f'<section class="card" id="plan"><div class="empty">{why}</div></section>'
                + _tools(ext) + tail + "</main></body></html>")

    upd = dt.datetime.fromtimestamp(plan["updated"], KST).strftime("%m/%d %H:%M")
    curs = [c for c in ("USD", "JPY") if any(g["currency"] == c for g in plan["goals"])]
    pick = ('<div class="curpick" id="curpick"><div class="pills" role="tablist">'
            + "".join(f'<button type="button" role="tab" data-cur-btn="{c}">{"$ USD" if c == "USD" else "¥ JPY"}</button>'
                      for c in curs) + "</div></div>") if len(curs) > 1 else ""
    goals = pick + '<div class="goals" id="plan">' + "".join(_goal_card(g) for g in plan["goals"]) + "</div>"

    news_card = _world_card(plan, upd)

    rates = {g["goal"]: g["rate"] * (100 if g["currency"] == "JPY" else 1) for g in plan["goals"]}
    opts = "".join(f'<option value="{escape(g.name)}" data-cur="{g.currency}" data-rate="{rates.get(g.name, 0):.2f}">'
                   f'{escape(g.name)} ({g.currency})</option>' for g in (cfg.goals if cfg else []))
    first = plan["goals"][0] if plan["goals"] else None
    rate_hint = ""
    if first:
        rate_hint = f'{first["rate"] * (100 if first["currency"] == "JPY" else 1):.2f}'
    def rec(p: dict) -> str:
        c = p["currency"]
        amt = f'${p["foreign"]:,.2f}' if c == "USD" else f'¥{p["foreign"]:,.0f}'
        return (f'<div class="rec" data-cur="{c}"><div><b>{amt}</b> <span class="rec-krw">{p["krw"]:,.0f}원</span>'
                f'<div class="small" style="white-space:nowrap">{escape(p["date"][5:].replace("-", "/"))} · {escape(fmt(c, p["rate"]))}</div></div>'
                f'<form method="post" action="/plan/delete" onsubmit="return confirm(\'이 기록을 지울까요?\')">'
                f'<input type="hidden" name="date" value="{escape(p["date"])}"><input type="hidden" name="cur" value="{c}">'
                f'<input type="hidden" name="foreign" value="{p["foreign"]}"><input type="hidden" name="rate" value="{p["rate"]}">'
                f'<button class="ghost">삭제</button></form></div>')

    purchases = list(reversed(plan["purchases"]))
    recs = "".join(rec(p) for p in purchases)
    recs += "".join(f'<div class="empty" data-cur="{c}">{"달러" if c == "USD" else "엔화"} 환전 기록이 아직 없어요.</div>'
                    for c in ("USD", "JPY") if purchases and not any(p["currency"] == c for p in purchases))
    table = ('<section class="card" id="history"><p class="card-title">📝 환전 기록</p>'
             '<p class="card-sub">최근 50건 · 텔레그램에 토스 캡처를 보내거나 \'30000엔 샀어\'처럼 보내면 기록돼요</p>'
             + (f'<div class="recs">{recs}</div>' if purchases else '<div class="empty">아직 기록이 없습니다.</div>')
             + "</section>")
    auto = _auto_card(ext) if ext else ""
    return head + top + goals + news_card + _tools(ext) + table + auto + tail + "</main></body></html>"
