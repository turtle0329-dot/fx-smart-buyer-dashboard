"""/plan 페이지 (비밀번호 보호): 이번 주 환전 계획 · 원금 사용 현황 · 뉴스 판단 · 구매 기록."""
from __future__ import annotations

import datetime as dt
import json
import re
from html import escape

from fxbuyer import freeview, livemarket, market

KST = dt.timezone(dt.timedelta(hours=9))

CSS = """
:root { --bg:#f2f4f6; --card:#fff; --text:#191f28; --muted:#8b95a1; --line:#e5e8eb; --accent:#3182f6;
        --accent-2:#90c2ff; --accent-soft:#e8f3ff; --track:#e5e8eb; --up:#f04452; --down:#3182f6; --gray-2:#6b7684; --pill:#f2f4f6; }
:root[data-theme="dark"] { --bg:#101013; --card:#1c1c21; --text:#edeef0; --muted:#8b8f98; --line:#2a2a31;
        --accent:#4c8df6; --accent-2:#2f5faf; --accent-soft:#1b2a44; --track:#2a2a31; --up:#f2555f; --down:#5a9bf8; --gray-2:#9ea3ad; --pill:#2c2c35; }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--text); font:15px/1.55 "Pretendard Variable",Pretendard,-apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Noto Sans KR",sans-serif;
       letter-spacing:-.2px; }
.band { display:none; }
main { max-width:960px; margin:0 auto; padding:22px 16px 48px; }
header { text-align:center; margin-bottom:18px; }
h1 { margin:0; font-size:24px; font-weight:800; }
.sub { color:var(--muted); font-size:12px; margin-top:4px; }
a { color:var(--accent); }
.modes { text-align:center; margin:-4px 0 20px; }
.pills { display:inline-flex; gap:2px; background:var(--card); border:1px solid var(--line); border-radius:999px; padding:4px; }
.pills a { color:var(--muted); font-weight:700; padding:6px 18px; border-radius:999px; text-decoration:none; font-size:14px; }
.pills a.on { background:var(--accent); color:#fff; }
:root[data-theme="dark"] .pills a.on { box-shadow:0 0 6px rgba(76,141,246,.22); }
.card { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:22px; margin-bottom:16px; }
.card-title { font-weight:800; font-size:16px; margin:0 0 2px; }
.card-sub { color:var(--muted); font-size:12px; margin:0 0 14px; }
.goals { display:grid; grid-template-columns:repeat(auto-fit,minmax(280px,1fr)); gap:16px; }
.goals .card { margin:0; }
.goal-top { display:flex; gap:16px; align-items:center; }
.ring { width:110px; flex:none; }
.ring .v { font-size:18px; font-weight:800; fill:var(--text); }
.ring .l { font-size:8px; fill:var(--muted); }
:root[data-theme="dark"] .ring .arc { filter:drop-shadow(0 0 3px rgba(76,141,246,.35)); }
.pill { display:inline-flex; align-items:center; gap:5px; padding:3px 9px 3px 8px; border-radius:999px; font-size:12px; font-weight:700;
        line-height:1.3; color:var(--accent); background:var(--accent-soft); vertical-align:3px; margin-left:6px; letter-spacing:-.2px; }
.pill::before { content:""; width:6px; height:6px; border-radius:50%; background:currentColor; flex:none; }
.pill.STRONG_BUY { color:#0b9b62; background:#e5f6ee; }
.pill.NORMAL { color:var(--gray-2); background:var(--track); }
.pill.WAIT { color:#d9700f; background:#fff1e3; }
[data-theme="dark"] .pill.STRONG_BUY { color:#41cf8f; background:#163028; }
[data-theme="dark"] .pill.WAIT { color:#f2a04e; background:#352617; }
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
.msg { background:var(--accent-soft); border-radius:10px; padding:10px 14px; margin-bottom:16px; font-size:14px; }
.empty { color:var(--muted); text-align:center; padding:18px 0; }
@media (max-width:640px) { form { grid-template-columns:1fr 1fr; } form button { grid-column:span 2; }
  header { padding-top:30px; } .theme { top:10px; } }
.jump { display:flex; flex-wrap:wrap; justify-content:center; gap:6px; margin:-6px 0 18px; }
.jump a { font-size:13px; font-weight:700; color:var(--text); text-decoration:none; background:var(--card);
          border:1px solid var(--line); border-radius:8px; padding:6px 12px; }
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
.up { color:var(--up); } .down { color:var(--down); }
.save { font-size:24px; font-weight:800; font-variant-numeric:tabular-nums; }
.cum { display:flex; flex-direction:column; gap:2px; padding:12px 14px; margin:4px 0 12px; border-radius:14px; background:var(--track); }
.cum b { font-size:20px; font-weight:800; font-variant-numeric:tabular-nums; }
.pl { font-size:22px; font-weight:700; letter-spacing:-.4px; font-variant-numeric:tabular-nums; margin:2px 0; }
.pl-s { font-size:13px; font-variant-numeric:tabular-nums; }
.gain { color:var(--up) !important; }
.loss { color:var(--accent) !important; }
.advice { white-space:pre-line; font-size:14px; background:var(--accent-soft); border-radius:10px; padding:12px 14px; margin-top:12px; }
.scroll { overflow-x:auto; -webkit-overflow-scrolling:touch; }
.scroll table { min-width:560px; }
.recs { display:grid; }
.rec { display:flex; justify-content:space-between; align-items:center; gap:10px; padding:10px 0; border-bottom:1px dashed var(--line); }
.rec b { font-size:16px; font-variant-numeric:tabular-nums; }
.rec-krw { color:var(--muted); font-size:14px; margin-left:4px; font-variant-numeric:tabular-nums; }
.rec form { display:block; flex:none; }
.rec button.ghost { padding:5px 10px; }
.theme { position:absolute; top:18px; right:16px; background:var(--card); color:var(--text); border:1px solid var(--line);
         padding:6px 10px; font-size:13px; border-radius:8px; display:inline-flex; align-items:center; gap:5px; }
.theme svg { width:16px; height:16px; }
main { position:relative; }
.tabbar { display:none; }
.goal-top .big { white-space:nowrap; font-size:clamp(22px, 6.4vw, 28px); }
.goal-top > div:last-child { min-width:0; }
@media (max-width:640px) { .ring { width:92px; } .goal-top { gap:12px; } }
.hero { background:var(--accent-soft); border-radius:16px; padding:16px; margin-top:12px; }
.hero.done { background:var(--track); }
.hero-rate { font-size:clamp(26px, 8vw, 32px); font-weight:800; letter-spacing:-.6px; font-variant-numeric:tabular-nums; margin:4px 0 2px; color:var(--text); }
.hero-rate span { font-size:18px; font-weight:700; color:var(--gray-2); }
.hero-sub { font-size:15px; margin-bottom:2px; font-variant-numeric:tabular-nums; }
.stats { display:grid; grid-template-columns:repeat(auto-fit, minmax(0, 1fr)); gap:8px; margin-top:12px; }
.stat { display:flex; flex-direction:column; gap:2px; padding:10px 12px; border-radius:12px; background:var(--bg); min-width:0; }
.stat b { font-size:17px; font-weight:800; font-variant-numeric:tabular-nums; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.stat .small { white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.why { margin-top:10px; display:flex; justify-content:space-between; gap:8px; }
.week { display:flex; flex-wrap:wrap; gap:10px; align-items:center; justify-content:space-between;
        background:var(--accent-soft); border-radius:10px; padding:12px 14px; margin-top:14px; }
.week-amt { font-size:20px; font-weight:800; font-variant-numeric:tabular-nums; margin:2px 0; }
.week .toss-btn { margin-top:0; }
.toss-btn { display:inline-flex; align-items:center; gap:6px; margin-top:12px; background:#3182f6; color:#fff !important;
            font-weight:700; font-size:15px; text-decoration:none; padding:11px 18px; border-radius:10px; letter-spacing:-.2px; }
.toss-btn:active { transform:scale(.97); background:#1b64da; }
.tp { max-width:420px; margin:0 auto; padding:28px 4px calc(110px + env(safe-area-inset-bottom)); }
.tp-cap { color:var(--muted); font-size:14px; font-weight:600; }
.tp-h { font-size:24px; font-weight:800; letter-spacing:-.6px; margin:6px 0 26px; line-height:1.35; }
.tp-card { background:var(--card); border-radius:22px; padding:22px 20px; }
.tp-card + .tp-card { margin-top:12px; }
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
.curtog { display:none; }
.gh { display:flex; align-items:center; justify-content:space-between; gap:8px; }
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
  .tabbar a svg { width:23px; height:23px; }
  .tabbar a.on { color:var(--accent); }
}
@media (max-width:640px) {
  body.tabbed [data-sec]:not(.tab-on), body.tabbed #tools { display:none !important; }
  body.tabbed { overflow-x:hidden; }
  .pager { overflow:hidden; margin:0 -16px; padding:0 16px; box-sizing:content-box; }
  .track { display:flex; gap:16px; align-items:flex-start; will-change:transform; }
  .page { flex:0 0 100%; min-width:0; }
  .page > .card, .page > section, .page > div { margin-bottom:16px; }
  .page > :first-child { margin-top:0 !important; }
  body.tabbed .tools { margin-top:16px; }
  body.tabbed header { margin-bottom:10px; padding-top:4px; }
  body.tabbed .curtog { cursor:pointer; -webkit-tap-highlight-color:transparent; display:inline-flex; gap:2px; padding:2px; border-radius:999px; background:var(--pill); flex:none; }
  body.tabbed .curtog button { width:30px; height:26px; padding:0; border-radius:999px; background:transparent; color:var(--muted);
    font-size:13px; font-weight:700; }
  body.tabbed .curtog button[aria-selected="true"] { background:var(--accent); color:#fff; }
  body.tabbed.cur-filter [data-cur]:not(.cur-on) { display:none !important; }
  body.tabbed header h1 { font-size:19px; }
  body.tabbed header .sub { display:none; }
  body.tabbed .modes { margin:0 0 12px; }
  body.tabbed .modes .pills { padding:3px; }
  body.tabbed .modes .pills a { padding:6px 18px; font-size:14px; }
  body.tabbed .theme { top:8px; padding:4px 10px; font-size:12px; }
  body.tabbed main { min-height:calc(100vh - 80px); }
}
@media (display-mode: standalone) { main { padding-top:calc(22px + env(safe-area-inset-top)); } .band { display:none; } }
.login { max-width:360px; margin:12vh auto 0; text-align:center; }
.login img { width:84px; height:84px; border-radius:20px; }
.login form { display:grid; grid-template-columns:1fr; gap:10px; margin-top:20px; }
.login input { font-size:17px; padding:12px 14px; text-align:center; }
.login button { padding:13px; font-size:16px; }
.err { color:var(--up); font-size:13px; margin-top:10px; }
.brief { border-left:3px solid var(--accent); padding:4px 0 4px 12px; margin:8px 0 14px; }
.brief-h { font-weight:800; font-size:14px; margin-bottom:6px; }
.brief-t { font-size:14px; line-height:1.7; }
.tiles { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:10px; margin:10px 0 4px; }
.tile { background:var(--bg); border-radius:12px; padding:10px 12px; }
.tile b { display:block; font-size:18px; font-variant-numeric:tabular-nums; }
.tile .small { display:block; }
.live-tiles .tile { display:flex; flex-direction:column; gap:2px; min-width:0; }
.live-tiles .r2 { display:flex; align-items:center; justify-content:space-between; gap:6px; }
.live-tiles .r2 b { font-size:18px; }
.live-tiles .spark { flex:0 1 52px; min-width:24px; width:52px; height:24px; }
.live-tiles .chg { font-size:13px; font-weight:700; font-variant-numeric:tabular-nums; white-space:nowrap; }
.live-tiles .small { white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.spark polyline { fill:none; stroke:var(--accent); stroke-width:1.6; stroke-linejoin:round; stroke-linecap:round; }
.verdict { display:grid; gap:10px; margin:6px 0 4px; }
.verdict > div { background:var(--accent-soft); border-radius:10px; padding:10px 12px; font-size:14px; }
.events { list-style:none; padding:0; margin:6px 0 0; }
.events li { display:flex; gap:10px; align-items:center; padding:6px 0; border-bottom:1px dashed var(--line); font-size:14px; }
.dday { flex:none; min-width:44px; text-align:center; font-size:12px; font-weight:800; color:var(--down); background:var(--accent-soft);
        border-radius:6px; padding:2px 6px; font-variant-numeric:tabular-nums; }
.dday.hot { color:var(--up); background:color-mix(in srgb, var(--up) 15%, transparent); }
.heads { display:grid; grid-template-columns:repeat(auto-fit,minmax(280px,1fr)); gap:14px; margin-top:6px; }
.heads ul { list-style:none; padding:0; margin:6px 0 0; }
.heads li { padding:5px 0; border-bottom:1px dashed var(--line); font-size:13px; line-height:1.45; }
.heads a { color:var(--text); text-decoration:none; } .heads a:hover { color:var(--accent); }
.sub-h { font-weight:800; font-size:14px; margin:16px 0 2px; }
.note { font-size:12px; color:var(--muted); margin-top:8px; }
/* 사람 손으로 다듬은 듯한 정리: 테두리 없는 카드, 왼쪽 정렬 머리, 할 일 먼저 */
.card { border:0; border-radius:22px; }
header { text-align:left; display:flex; align-items:center; justify-content:space-between; }
header h1 { font-size:22px; letter-spacing:-.4px; }
main .theme, body.tabbed .theme { position:static; width:40px; height:40px; padding:0; justify-content:center; border:0;
         background:transparent; color:var(--muted); margin-right:-8px; }
.theme svg { width:21px; height:21px; }
.goal { padding:22px 20px 18px; }
.g-head { display:flex; align-items:center; gap:6px; margin-bottom:18px; }
.g-head b { font-size:17px; }
.g-head .pill { margin-left:0; }
.g-meta { margin-left:auto; color:var(--muted); font-size:13px; }
.g-lbl { color:var(--muted); font-size:14px; }
.g-amt { font-size:32px; font-weight:800; letter-spacing:-1px; font-variant-numeric:tabular-nums; line-height:1.25; margin:2px 0; }
.g-amt.done { font-size:24px; color:var(--muted); }
.g-sub { color:var(--muted); font-size:13px; }
.toss-btn.block { display:flex; justify-content:center; width:100%; margin-top:16px; padding:14px; font-size:16px; border-radius:12px; }
.g-why { font-size:13px; color:var(--muted); margin:12px 0 0; line-height:1.6; }
.g-stat { margin-top:18px; padding-top:14px; border-top:1px solid var(--line); }
.g-row { display:flex; justify-content:space-between; gap:12px; font-size:14px; padding:5px 0; }
.g-row span { color:var(--muted); }
.g-row b { font-weight:700; font-variant-numeric:tabular-nums; text-align:right; }
.g-bar { margin-bottom:6px; }
.g-bar .bar { height:6px; margin-top:2px; }
.g-more { margin-top:6px; font-size:14px; }
.g-more summary { color:var(--muted); font-size:13px; cursor:pointer; padding:6px 0; list-style:none; }
.g-more summary::-webkit-details-marker { display:none; }
.g-more summary::after { content:" ›"; }
.g-more[open] summary::after { content:" ‹"; }
.tx-day { font-size:14px; color:var(--muted); font-weight:600; margin:22px 0 4px; }
.tx-day:first-child { margin-top:4px; }
.tx-sum { display:flex; flex-direction:column; gap:2px; margin:10px 0 8px; }
.tx-sum b { font-size:26px; font-weight:800; letter-spacing:-.6px; font-variant-numeric:tabular-nums; }
.tx { display:flex; align-items:center; gap:14px; padding:12px 0; }
.tx-ic { flex:none; width:44px; height:44px; border-radius:14px; display:grid; place-items:center; font-weight:800; font-size:18px;
         background:var(--accent-soft); color:var(--accent); }
.tx-ic.JPY { background:rgba(0,180,140,.13); color:#00a37a; }
:root[data-theme="dark"] .tx-ic.JPY { background:#173029; color:#2fcf9f; }
.tx-ic.sale, :root[data-theme="dark"] .tx-ic.sale { background:rgba(240,68,82,.13); color:var(--up); }
.tx-l, .tx-r { display:flex; flex-direction:column; }
.tx-l { flex:1; min-width:0; gap:3px; }
.tx-l b { font-size:16px; font-weight:700; letter-spacing:-.2px; }
.tx-l .small { font-size:13px; }
.tx-r { flex-direction:row; align-items:center; gap:10px; }
.monthbar { display:flex; align-items:center; justify-content:center; gap:18px; margin:6px 0 4px; font-size:17px; }
.mnav { display:grid; place-items:center; width:34px; height:34px; border-radius:50%; color:var(--text); }
.mnav svg { width:20px; height:20px; }
.mnav.off { color:var(--line); }
.tx-r.col { flex-direction:column; align-items:flex-end; gap:3px; }
.tx-won { font-size:16px; font-weight:600; font-variant-numeric:tabular-nums; }
.tx form { display:block; flex:none; }
.pill-btn, button.ghost, .btnlike { background:var(--pill); color:var(--text) !important; border:0; border-radius:10px; padding:8px 13px;
         font-size:14px; font-weight:600; }
.list-foot { display:flex; width:calc(100% + 44px); margin:10px -22px -22px; padding:17px 22px 19px; background:transparent; color:var(--text);
         border-top:1px solid var(--line); border-radius:0 0 22px 22px; justify-content:space-between; align-items:center; font-size:15px; font-weight:600; }
.list-foot span:first-child { color:var(--muted); font-weight:500; }
.list-foot span:last-child { display:inline-flex; align-items:center; gap:2px; }
.list-foot svg { width:16px; height:16px; }
.sheet { position:fixed; inset:0; z-index:60; background:var(--card); overflow-y:auto; -webkit-overflow-scrolling:touch; }
.sheet-h { position:sticky; top:0; z-index:1; display:grid; grid-template-columns:48px 1fr 48px; align-items:center; height:56px;
         padding:env(safe-area-inset-top) 4px 0; background:var(--card); font-size:17px; text-align:center; }
.sheet-h .back { background:transparent; color:var(--text); padding:10px; display:grid; place-items:center; }
.sheet-h .back svg { width:24px; height:24px; }
.sheet-b { padding:4px 22px calc(40px + env(safe-area-inset-bottom)); max-width:640px; margin:0 auto; }
.sheet-h .edit { background:transparent; color:var(--accent); font-size:15px; font-weight:600; padding:10px 6px; }
.sheet-h { grid-template-columns:56px 1fr 56px; }
.sheet:not(.editing) .tx form { display:none; }
body.sheet-open { overflow:hidden; }
body.sheet-open .fab, body.sheet-open .tabbar { display:none !important; }
.tx-del { background:transparent; color:var(--muted); padding:2px 0 0; font-size:12px; font-weight:600; }
button.link { background:transparent; color:var(--muted); font-size:13px; font-weight:600; padding:8px; }
.logout { margin-top:4px; }
/* 채팅 (텔레그램 대신 앱에서) — 최소한으로 */
.fab { position:fixed; right:16px; bottom:calc(20px + env(safe-area-inset-bottom)); z-index:40; width:52px; height:52px; padding:0;
       border-radius:17px; background:var(--accent-soft); color:var(--accent); display:flex; align-items:center; justify-content:center;
       box-shadow:0 6px 18px rgba(25,31,40,.14), 0 1px 3px rgba(25,31,40,.08); transition:transform .15s; }
.fab:active { transform:scale(.94); }
.fab svg { width:28px; height:28px; stroke-width:2.2; }
.fab .fab-x { display:none; }
.fab[aria-expanded="true"] { display:none; }  /* 채팅이 열리면 버튼은 숨김 → 바깥을 누르면 닫히고 다시 보임 */
.fab[aria-expanded="true"] .fab-chat { display:none; }
.fab[aria-expanded="true"] .fab-x { display:flex; }
.fab[aria-expanded="true"] .fab-x svg { width:22px; height:22px; }
[data-theme="dark"] .fab { box-shadow:0 6px 18px rgba(0,0,0,.5); }
.assist { position:fixed; right:16px; bottom:calc(20px + env(safe-area-inset-bottom)); z-index:41; width:min(340px, calc(100vw - 24px));
          max-height:min(500px, calc(100dvh - 180px)); background:var(--card); border-radius:20px; display:flex; flex-direction:column;
          box-shadow:0 12px 40px rgba(25,31,40,.2); padding:12px 12px 12px; transform-origin:bottom right; animation:pop .16s ease-out; }
.assist[hidden] { display:none; }
[data-theme="dark"] .assist { box-shadow:0 12px 40px rgba(0,0,0,.6); border:1px solid var(--line); }
@keyframes pop { from { opacity:0; transform:scale(.94) translateY(6px); } to { opacity:1; transform:none; } }
.assist-h { padding:2px 4px 8px; }
.assist-h b { font-size:15px; }
.chat { flex:1 1 auto; min-height:48px; display:flex; flex-direction:column; gap:6px; overflow-y:auto; margin:0 -2px 8px; padding:0 2px; }
.chat-tip { margin:6px 0 4px; text-align:center; color:var(--muted); font-size:12px; line-height:1.7; }
.chat-tip:not(:only-child) { display:none; }
.assist form.say { display:flex; gap:6px; align-items:center; background:var(--bg); border-radius:14px; padding:4px; }
.assist form.say input { flex:1; min-width:0; height:36px; border:0; background:transparent; padding:0 4px; font-size:14px; }
.assist form.say input:focus { outline:none; }
.assist form.say > button { flex:none; width:36px; height:36px; padding:0; border-radius:11px; display:flex; align-items:center; justify-content:center; }
.assist form.say > button svg { width:18px; height:18px; }
@media (max-width:640px) {
  .fab { right:14px; bottom:calc(78px + env(safe-area-inset-bottom)); }
  .assist { right:12px; bottom:calc(78px + env(safe-area-inset-bottom)); max-height:min(480px, calc(100dvh - 160px)); }
}
.bub { max-width:86%; padding:7px 11px; border-radius:14px; font-size:13.5px; line-height:1.5; white-space:pre-line; word-break:keep-all; overflow-wrap:anywhere; }
.bub.me { align-self:flex-end; background:var(--accent); color:#fff; border-bottom-right-radius:5px; }
.bub.bot { align-self:flex-start; background:var(--track); border-bottom-left-radius:5px; }
.bub.wait { color:var(--muted); }
.bub .acts { display:flex; gap:6px; flex-wrap:wrap; margin-top:6px; }
.bub .acts button, .bub .acts a { font-size:12px; padding:5px 10px; border-radius:999px; text-decoration:none; }
.bub .acts a { background:var(--card); color:var(--accent); font-weight:700; }
.assist > :not(.chat) { flex:none; }
.chips { display:flex; gap:4px; overflow-x:auto; margin-bottom:8px; scrollbar-width:none; }
.chips::-webkit-scrollbar { display:none; }
.calc-hint { font-size:12px; color:var(--accent); font-weight:700; margin:-2px 4px 6px; font-variant-numeric:tabular-nums; }
.chips button { flex:none; background:var(--bg); color:var(--muted); border:0; border-radius:999px; padding:5px 10px; font-size:12px; font-weight:600; }
.say .cam { flex:none; display:inline-flex; align-items:center; justify-content:center; width:32px; height:36px; color:var(--muted); cursor:pointer; }
.say .cam svg { width:20px; height:20px; }
.actbar { display:flex; flex-direction:column; gap:10px; }
.actbar .row2 { display:flex; gap:8px; flex-wrap:wrap; }
.actbar .row2 a { padding:9px 16px; border-radius:10px; border:1px solid var(--line); color:var(--text); text-decoration:none; font-weight:700; }
.pushst { font-size:14px; margin:2px 0 12px; }
.pushst b { color:var(--accent); }
.btns { display:flex; gap:8px; flex-wrap:wrap; }
a.btnlike { display:inline-block; padding:9px 16px; border-radius:10px; border:0; background:var(--pill); color:var(--text); text-decoration:none; font-weight:700; font-size:14px; }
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

def _svg(d: str) -> str:
    return (f'<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" '
            f'stroke-linecap="round" stroke-linejoin="round">{d}</svg>')


SHEET_JS = """<script>(function(){
  var sh = document.getElementById("hist-all"); if (!sh) return;
  function open(){ sh.hidden = false; document.body.classList.add("sheet-open"); sh.scrollTop = 0; history.pushState({sheet:1}, ""); }
  function close(){ if (!sh.hidden) { sh.hidden = true; document.body.classList.remove("sheet-open"); } }
  document.querySelectorAll('[data-open="hist-all"]').forEach(function(b){ b.onclick = open; });
  sh.querySelector("[data-close]").onclick = function(){ history.back(); };
  var ed = sh.querySelector("[data-edit]");
  ed.onclick = function(){ var on = sh.classList.toggle("editing"); ed.textContent = on ? "완료" : "편집"; };
  addEventListener("popstate", close);  // 안드로이드 뒤로 가기로 닫힘
})();</script>"""

ICON = {
    "plan": _svg('<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/>'),
    "world": _svg('<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.5 2.6 2.5 14.4 0 17M12 3.5c-2.5 2.6-2.5 14.4 0 17"/>'),
    "calc": _svg('<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M8 7h8M8.5 12h.01M12 12h.01M15.5 12h.01M8.5 16h.01M12 16h.01M15.5 16h.01"/>'),
    "alerts": _svg('<path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>'),
    "report": _svg('<path d="M4 20h16M7 16v-5M12 16V7M17 16v-8"/>'),
    "chat": _svg('<path d="M12 3.5a8.5 8.5 0 1 0 4.2 15.9l3.8 1.1-1.1-3.6A8.5 8.5 0 0 0 12 3.5z"/><path d="M8.6 12.6a4 4 0 0 0 6.8 0" stroke-width="2.4"/>'),
    "close": _svg('<path d="M6 6l12 12M18 6L6 18"/>'),
    "send": _svg('<path d="M4 12l16-8-6 16-2.5-6.5z"/><path d="M11.5 13.5L20 4"/>'),
    "camera": _svg('<path d="M4 8h3l1.5-2h7L17 8h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>'),
    "moon": _svg('<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>'),
    "chev": _svg('<path d="M9.5 6l6 6-6 6"/>'),
    "back": _svg('<path d="M15 5l-7 7 7 7"/>'),
    "sun": _svg('<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>'),
}


def _short_rate(cur: str, r: float) -> str:
    """한눈에 보기용: 1,449원 / 922.2원(100엔)."""
    return f"{r:,.0f}원" if cur == "USD" else f"{r * 100:,.1f}원"


def _man(krw: float) -> str:
    return f"{krw / 10000:,.1f}만원".replace(".0만", "만") if krw >= 10000 else f"{krw:,.0f}원"


def _goal_card(g: dict, curs: tuple = ()) -> str:
    """목표 카드: 맨 위 '이번 주 토스에 걸어 둘 환율' → 아래 숫자 3칸 (한눈에)."""
    cur = g["currency"]
    budget, spent = g.get("budget_krw"), g.get("spent_krw") or 0
    frac = spent / budget if budget else 0
    fx = (lambda v: f"${v:,.2f}") if cur == "USD" else (lambda v: f"¥{v:,.0f}")
    bought = g["bought_foreign"] or 0
    held, cost = g.get("held", (bought, bought * (g.get("avg_rate") or 0)))
    # 1) 이번 주 할 일
    if g["buy_krw"] and g["buy_krw"] >= 1000:
        tr = g.get("target_rate") or g["rate"]
        gap = (tr / g["rate"] - 1) * 100
        q = f'cur={cur}&f={g["buy_foreign"]:.2f}&krw={g["buy_krw"]:.0f}&t={tr:.6f}'
        hero = (f'<div class="hero"><div class="small">이번 주 토스 자동 환전</div>'
                f'<div class="hero-rate">{escape(_short_rate(cur, tr))} <span>{"(100엔) " if cur == "JPY" else ""}이하</span></div>'
                f'<div class="hero-sub"><b>{g["buy_krw"]:,.0f}원</b> ≈ {fx(g["buy_foreign"])} · 일요일까지</div>'
                f'<div class="small">지금 {escape(_short_rate(cur, g["rate"]))}'
                + (f' · {abs(gap):.1f}% 내려오면 환전' if gap < -0.05 else ' · 바로 환전') + '</div>'
                f'<a class="toss-btn block" href="/go/toss?{q}">토스에서 설정</a></div>')
    elif g["buy_krw"] is not None:
        hero = ('<div class="hero done"><div class="hero-rate" style="font-size:20px">이번 주 몫은 다 샀어요</div>'
                f'<div class="small">지금 {escape(_short_rate(cur, g["rate"]))} · 토스 자동 환전은 꺼 두세요</div></div>')
    else:
        hero = '<div class="hero done"><div class="small">목표 금액이 없어요</div></div>'
    # 2) 숫자 3칸: 지금까지 · 원금 사용 · 지금 팔면
    stats = [("지금까지", fx(held if held < bought - 1e-9 else bought), f'평균 {_short_rate(cur, g["avg_rate"])}' if g.get("avg_rate") else "기록 없음", "")]
    if budget:
        stats.append(("원금 사용", f"{frac * 100:.0f}%", f"남은 {_man(max(0, budget - spent))}", ""))
    if held > 0 and cost > 0:
        gain = held * g["rate"] - cost
        stats.append(("지금 팔면", f"{gain:+,.0f}원", f"{(held * g['rate'] / cost - 1) * 100:+.1f}%", "up" if gain >= 0 else "down"))
    if g.get("realized") is not None:
        r = g["realized"]
        stats.append(("판 것 손익", f"{r:+,.0f}원", "", "up" if r >= 0 else "down"))
    st = "".join(f'<div class="stat"><span class="small">{escape(k)}</span><b class="{c}">{escape(v)}</b>'
                 f'<span class="small">{escape(sub)}</span></div>' for k, v, sub, c in stats[:3])
    kind = (f'월 {g["monthly_krw"] // 10000:,.0f}만원' if g["type"] == "invest" and g.get("monthly_krw")
            else f'출발 {g.get("deadline") or "미정"}')
    why = f'최근 120일 중 하위 {g["percentile"] * 100:.0f}%'
    tog = ('<span class="curtog" role="tablist">' + "".join(
        f'<button type="button" role="tab" data-cur-btn="{c}" aria-label="{"달러" if c == "USD" else "엔화"}">{"$" if c == "USD" else "¥"}</button>'
        for c in curs) + '</span>') if len(curs) > 1 else ""
    return f"""<section class="card" data-cur="{escape(cur)}">
      <p class="card-title gh"><span>{escape(g["goal"])} <span class="pill {escape(g["level"])}">{escape(_strip_emoji(g["label"]))}</span></span>{tog}</p>
      {hero}
      <div class="stats">{st}</div>
      <div class="small why"><span>{escape(_strip_emoji(why))}</span><span>{escape(kind)}</span></div>
    </section>"""


JUMP = [("plan", "계획"), ("world", "정세"), ("appnoti", "앱 알림"),
        ("report", "월간 리포트"), ("leftover", "남은 엔화"), ("history", "기록")]
CUR_KO = {"USD": "달러", "JPY": "엔"}


def _assist_fab(x: dict | None = None) -> str:
    """오른쪽 아래 작은 대화 버튼 → 눌러서 여는 채팅 (텔레그램에서 하던 기록·캡처·계산·명령)."""
    chips = "".join(f'<button type="button" data-say="{c}">{c}</button>'
                    for c in ("토스", "뉴스", "금리", "리포트", "도움말"))
    rates = json.dumps({"rates": (x or {}).get("current") or {}, "avg": (x or {}).get("avg") or {}}).replace("</", "<\\/")
    return f"""<script>window.FXR={rates};</script><button type="button" class="fab" id="fab" aria-label="채팅 열기" aria-expanded="false" aria-controls="assist">
      <span class="fab-chat">{ICON["chat"]}</span><span class="fab-x">{ICON["close"]}</span></button>
    <section class="assist" id="assist" role="dialog" aria-label="채팅" hidden>
      <div class="assist-h"><b>채팅</b></div>
      <div class="chat" id="chat" aria-live="polite"><div class="chat-tip">3500엔 · 3만엔 샀어 · 토스 캡처</div></div>
      <div class="chips">{chips}</div>
      <div class="calc-hint" id="calc-hint" hidden></div>
      <form class="say" id="say-f"><label class="cam" aria-label="캡처 올리기">{ICON["camera"]}<input type="file" accept="image/*" id="cap" hidden></label>
        <input id="say" placeholder="메시지" autocomplete="off" enterkeyhint="send">
        <button aria-label="보내기">{ICON["send"]}</button></form>
      <script>{ASSIST_JS}</script></section>"""


def _app_card(x: dict) -> str:
    n = x.get("push_devices", 0)
    tg = " · 텔레그램" if x["telegram"] else ""
    off = "" if x.get("push") else '<div class="note">서버 업데이트가 필요해요</div>'
    return f"""<section class="card" id="appnoti"><p class="card-title">앱 알림</p>
      <p class="card-sub">기기 {n}대{tg}</p>
      <div class="pushst" id="push-st">확인 중…</div>
      <div class="btns"><button type="button" id="push-on" hidden>이 기기에서 알림 받기</button>
        <button type="button" class="ghost" id="push-test" hidden style="padding:9px 14px;font-size:14px">테스트</button>
        <button type="button" class="ghost" id="push-off" hidden style="padding:9px 14px;font-size:14px">끄기</button>
        <a class="btnlike" href="/plan/backup" download>백업 받기</a></div>{off}
      <script>{PUSH_JS}</script></section>"""


def _act_banner(x: dict | None) -> str:
    """앱 알림을 눌러 열었을 때(아이폰은 알림에 버튼이 없음): 기록/되돌리기 확인."""
    a = (x or {}).get("act")
    if not a:
        return ""
    label = "되돌리기" if a["data"].startswith(("undo:", "unsell:")) else "환전했어요 (기록)"
    toss = f'<a href="{escape(a["toss"])}">토스 열기</a>' if a.get("toss") else ""
    return (f'<section class="card actbar" id="act"><b>{escape(a["desc"])}</b><div class="row2">{toss}'
            f'<form method="post" action="/plan/act" style="display:inline"><input type="hidden" name="data" value="{escape(a["data"])}">'
            f'<button>{label}</button></form></div></section>')


def _gl(v: float) -> str:
    """아낌(이득) = 파랑, 더 씀(손해) = 빨강, 차이 없음 = 기본색."""
    return "gain" if v >= 1 else "loss" if v <= -1 else ""


def _pl(v: float, base: float) -> str:
    """토스처럼 '+1,234원 (0.52%)' / '-904원 (0.61%)'. + 빨강, - 파랑 (주식 앱 방식)."""
    if abs(v) < 1:
        return '<span>0원</span>'
    pct = f" ({abs(v) / base * 100:.2f}%)" if base else ""
    return f'<span class="{_gl(v)}">{v:+,.0f}원{pct}</span>'


def _report_card(x: dict) -> str:
    r = x["report"]
    ms = sorted(x["months"])
    i = ms.index(x["month"]) if x["month"] in ms else len(ms) - 1
    def mlink(j, icon, label):
        if 0 <= j < len(ms):
            return f'<a class="mnav" href="/plan?month={ms[j]}#report" aria-label="{label}">{ICON[icon]}</a>'
        return f'<span class="mnav off">{ICON[icon]}</span>'
    y, m = x["month"][:4], int(x["month"][5:7])
    sel = (f'<div class="monthbar">{mlink(i - 1, "back", "이전 달")}<b>{y}년 {m}월</b>{mlink(i + 1, "chev", "다음 달")}</div>')
    if not r["items"]:
        body = '<div class="empty">이 달은 기록이 없어요</div>'
    else:
        lis = ""
        for it in r["items"]:
            c = it["cur"]
            fx = f'${it["foreign"]:,.2f}' if c == "USD" else f'¥{it["foreign"]:,.0f}'
            vs = _pl(it["save_mean"], it["krw"]) if it["mean"] is not None else ""
            lis += (f'<div class="tx" data-cur="{c}"><span class="tx-ic {c}">{"$" if c == "USD" else "¥"}</span>'
                    f'<div class="tx-l"><b>{fx}</b><span class="small">{it["count"]}번 · 평균 {escape(_short_rate(c, it["avg"]))}</span></div>'
                    f'<div class="tx-r col"><span class="tx-won">{it["krw"]:,.0f}원</span>' + (f'<span class="pl-s">{vs}</span>' if vs else "") + '</div></div>')
        krw = sum(it["krw"] for it in r["items"] if it["first"] is not None)
        has = krw > 0
        total = (f'<div class="small">1일에 몰아 샀을 때보다</div><div class="pl">{_pl(r["save_first"], krw)}</div>') if has else ""
        body = total + lis
    tot = x.get("report_total") or {}
    cum = ""
    if tot.get("months"):
        cum = (f'<div class="cum"><span class="small">지금까지 월평균 환율 대비 · {len(tot["months"])}개월</span>'
               f'<div class="pl">{_pl(tot["save_mean"], tot.get("krw") or 0)}</div>'
               f'<span class="small">환전 {tot["krw"]:,.0f}원</span></div>')
    return f"""<section class="card wide" id="report"><p class="card-title">월별 환전</p>
      {cum}{sel}<div style="margin-top:12px">{body}</div></section>"""


def _leftover_card(x: dict) -> str:
    lo = x.get("leftover") or {}
    amt = f'{lo["amount"]:.0f}' if lo.get("amount") else ""
    adv = f'<div class="advice">{escape(x["leftover_advice"])}</div>' if x.get("leftover_advice") else ""
    clear = ('<form method="post" action="/plan/leftover" style="margin-top:8px"><input type="hidden" name="amount" value="0">'
             '<button class="ghost">다 썼어요</button></form>') if amt else ""
    return f"""<section class="card" id="leftover" data-cur="JPY"><p class="card-title">여행 후 남은 엔화</p>
      <form method="post" action="/plan/leftover"><input name="amount" inputmode="numeric" required placeholder="남은 엔화 (예: 30000)" value="{amt}">
        <button>확인</button></form>{adv}{clear}</section>"""


_EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]+\\s*")


def _strip_emoji(t: str) -> str:
    return _EMOJI.sub("", t).strip()


def _brief_line(line: str) -> str:
    """💵 줄은 달러, 💴 줄은 엔화 화면에만, 나머지는 둘 다. 화면에는 이모지를 빼고 표시."""
    cur = "USD" if line.startswith("💵") else ("JPY" if line.startswith("💴") else "USD JPY")
    return f'<div data-cur="{cur}">{escape(_strip_emoji(line))}</div>'


def _briefing(plan: dict) -> str:
    b = plan.get("briefing") or {}
    if not b.get("text"):
        return ""
    return (f'<div class="brief"><div class="brief-h">오늘의 브리핑</div>'
            f'<div class="brief-t">{"".join(_brief_line(l) for l in b["text"].splitlines())}</div></div>')


def _spark(vals: list[float]) -> str:
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    rng = (hi - lo) or 1
    pts = " ".join(f"{i * 64 / (len(vals) - 1):.1f},{26 - (v - lo) / rng * 24:.1f}" for i, v in enumerate(vals))
    return f'<svg class="spark" viewBox="0 0 64 28" aria-hidden="true"><polyline points="{pts}"/></svg>'


def _live_tiles(macro: dict | None) -> str:
    """실시간 해외 지표 (2분마다): 값 · 오늘 변화 · 1시간 변화 · 최근 3시간 흐름."""
    items = (macro or {}).get("items") or {}
    if not items:
        return '<div class="small">불러오는 중</div>'
    t = ""
    for it in items.values():
        cls = "up" if (it.get("day") or 0) > 0 else "down"
        val = f'{it["last"]:,.3f}' if it["kind"] == "bp" else f'{it["last"]:,.2f}'
        when = dt.datetime.fromtimestamp(it["ts"], KST).strftime("%H:%M")
        t += (f'<div class="tile" data-cur="{it["cur"]}" title="{escape(it["desc"])}"><span class="small">{escape(it["name"])}</span>'
              f'<div class="r2"><b>{val}</b>{_spark(it.get("spark") or [])}</div>'
              f'<span class="chg {cls}">오늘 {escape(livemarket.fmt(it, "day"))}</span>'
              f'<span class="small">1시간 {escape(livemarket.fmt(it, "hour"))} · {when}</span>'
              f'<span class="small">{escape(it["desc"])}</span></div>')
    return f'<div class="tiles live-tiles">{t}</div>'


def _world_card(plan: dict, upd: str, macro: dict | None = None) -> str:
    """🌏 국제 정세: 종합 판단 · 시장 지표 · 금리 일정 · 헤드라인."""
    verdict = ""
    for c, o in plan["outlooks"].items():
        drivers = " · ".join(escape(d) for d in o.get("drivers", []))
        v = o["score"] * (0.5 + o["confidence"] / 2)
        word = ("오를 듯" if v >= 0.3 else "조금 오를 듯" if v >= 0.08 else "보합" if v > -0.08
                else "조금 내릴 듯" if v > -0.3 else "내릴 듯")
        verdict += (f'<div data-cur="{c}"><b>{"달러" if c == "USD" else "엔화"} {word}</b><br>{escape(o["summary"])}'
                    + (f'<div class="small">{drivers}</div>' if drivers else "") + "</div>")
    w = plan.get("world") or {}
    tiles = ""
    for key, it in (w.get("market") or {}).items():
        cls = "up" if it["chg5"] > 0 else "down"
        rel = " ".join(c for c, ws in freeview.MARKET_WEIGHTS.items() if any(k == key for k, _ in ws)) or "USD JPY"
        tiles += (f'<div class="tile" data-cur="{rel}"><span class="small">{escape(it["name"])}</span><b>{it["last"]:,.2f}</b>'
                  f'<span class="{cls}" style="font-weight:700">5일 {escape(market.fmt_change(it))}</span>'
                  f'<span class="small">{escape(it["desc"])}</span></div>')
    tiles = f'<div class="tiles">{tiles}</div>' if tiles else '<div class="small">불러오는 중</div>'
    evs = w.get("events") or []
    if evs:
        ev = "".join(f'<li data-cur="{" ".join(e["currencies"])}"><span class="dday{" hot" if e["days"] <= 1 else ""}">{freeview.dday(e["days"])}</span>'
                     f'<span>{escape(e["date"])} <b>{escape(e["name"])}</b>'
                     f'{" · " + escape(e["note"]) if e["note"] else ""}</span></li>' for e in evs)
        ev += "".join(f'<li data-cur="{c}" class="small">{"달러" if c == "USD" else "엔화"} 관련 일정 없음</li>'
                      for c in ("USD", "JPY") if not any(c in e["currencies"] for e in evs))
        ev = f'<ul class="events">{ev}</ul>'
    elif w.get("calendar_count"):
        ev = '<div class="small">일정 없음</div>'
    else:
        ev = '<div class="small">일정 없음</div>'
    heads = ""
    for c in ("USD", "JPY"):
        h = (w.get("headlines") or {}).get(c) or {}
        lis = ""
        for i in h.get("items", [])[:5]:
            t = escape(i["title"])
            lis += (f'<li><a href="{escape(i["link"])}" target="_blank" rel="noopener noreferrer">{t}</a></li>'
                    if i.get("link") else f"<li>{t}</li>")
        heads += (f'<div data-cur="{c}"><b>{"달러" if c == "USD" else "엔화"}</b>'
                  f'<ul>{lis or "<li class=small>뉴스 없음</li>"}</ul></div>')
    return (f'<section class="card" id="world" style="margin-top:16px;scroll-margin-top:12px">'
            f'<p class="card-title">국제 정세</p>'
            f'<p class="card-sub">{upd} 기준</p>'
            f'{_briefing(plan)}<div class="verdict">{verdict}</div>'
            f'<p class="sub-h">실시간 지표</p>{_live_tiles(macro)}'
            f'<p class="sub-h">5일 흐름</p>{tiles}'
            f'<p class="sub-h">금리 결정 일정</p>{ev}'
            f'<p class="sub-h">뉴스</p><div class="heads">{heads}</div></section>')


def _tools(x: dict | None) -> str:
    if not x:
        return ""
    return ('<h2 class="section-h" id="tools">생활 도구</h2><div class="tools">'
            + _app_card(x)
            + _leftover_card(x) + _report_card(x) + "</div>")


ASSIST_JS = r"""(function(){
  var chat=document.getElementById("chat"),f=document.getElementById("say-f"),inp=document.getElementById("say"),cap=document.getElementById("cap");
  var fab=document.getElementById("fab"),box=document.getElementById("assist");
  function openBox(o){box.hidden=!o;fab.setAttribute("aria-expanded",o?"true":"false");fab.setAttribute("aria-label",o?"채팅 닫기":"채팅 열기");
    try{sessionStorage.setItem("fx-chat-open",o?"1":"");}catch(e){}if(o){chat.scrollTop=chat.scrollHeight;if(innerWidth>640)inp.focus();}}
  fab.onclick=function(){openBox(box.hidden);};
  document.addEventListener("keydown",function(e){if(e.key==="Escape"&&!box.hidden)openBox(false);});
  // 채팅 바깥을 누르면 닫힘 (그 터치는 아래 화면에 전달하지 않음). 채팅 안·버튼 터치는 그대로
  document.addEventListener("click",function(e){if(box.hidden||box.contains(e.target)||fab.contains(e.target))return;
    openBox(false);e.preventDefault();e.stopPropagation();},true);
  var KEY="fx-chat",log=[];try{log=JSON.parse(sessionStorage.getItem(KEY)||"[]");}catch(e){}
  function save(){try{sessionStorage.setItem(KEY,JSON.stringify(log.slice(-30)));}catch(e){}}
  function el(t,c,x){var e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e;}
  function bubble(m,store){
    var b=el("div","bub "+(m.me?"me":"bot")+(m.wait?" wait":""),m.text);
    if(m.button||m.link){var a=el("div","acts");
      if(m.link){var l=el("a","",m.link.label);l.href=m.link.url;if(/^https?:/.test(m.link.url))l.target="_blank";if(m.link.url.indexOf("/plan/backup")===0)l.setAttribute("download","");
        var hm=/^\/plan#(\w+)$/.exec(m.link.url);if(hm)l.onclick=function(e){var t=document.querySelector('.tabbar a[data-tab="'+hm[1]+'"]');
          openBox(false);if(t&&getComputedStyle(t.parentNode).display!=="none"){e.preventDefault();t.click();}};a.appendChild(l);}
      if(m.button&&!m.done){var k=el("button","",m.button.label);k.type="button";k.onclick=function(){act(m,k);};a.appendChild(k);}
      b.appendChild(a);}
    chat.appendChild(b);chat.scrollTop=chat.scrollHeight;
    if(store){log.push(m);save();}
    return b;
  }
  log.forEach(function(m){bubble(m,false);});
  try{if(sessionStorage.getItem("fx-chat-open")==="1")openBox(true);}catch(e){}  // 기록 후 새로고침해도 열린 채로
  function post(url,body,type){return fetch(url,{method:"POST",credentials:"same-origin",headers:{"Content-Type":type||"application/json","Accept":"application/json"},body:body})
    .then(function(r){if(r.status===401){location.reload();throw new Error("login");}return r.json();});}
  function done(replies,w){w.remove();var changed=false;
    (replies||[]).forEach(function(m){bubble(m,true);if(m.button&&/^(undo|unsell):/.test(m.button.data))changed=true;});
    if(changed)setTimeout(function(){location.reload();},1500);}  // 기록이 바뀌면 화면 새로고침 (대화는 유지)
  function fail(w,e){w.remove();if(e.message!=="login")bubble({text:"보내지 못했어요. 인터넷 연결을 확인해 주세요."},true);}
  function say(t){t=(t||"").trim();if(!t)return;bubble({me:1,text:t},true);
    var w=bubble({text:"…",wait:1});post("/plan/say",JSON.stringify({text:t})).then(function(j){done(j.replies||[{text:j.error}],w);}).catch(function(e){fail(w,e);});}
  function act(m,k){k.disabled=true;post("/plan/act",JSON.stringify({data:m.button.data})).then(function(j){
      m.done=1;save();k.remove();bubble({text:j.text||j.error},true);setTimeout(function(){location.reload();},1500);}).catch(function(e){k.disabled=false;});}
  // 계산기: 금액만 보내면 서버를 거치지 않고 바로 환산 (입력하는 동안 미리보기)
  var R=window.FXR||{rates:{},avg:{}},hint=document.getElementById("calc-hint");
  var PRE={"$":"USD","¥":"JPY","￥":"JPY","₩":"KRW"},SUF={"엔":"JPY","円":"JPY","jpy":"JPY","yen":"JPY","달러":"USD","불":"USD","usd":"USD","dollar":"USD","dollars":"USD","원":"KRW","krw":"KRW"};
  function parse(t){var m=/^\s*([$¥￥₩])?\s*([\d,]+(?:\.\d+)?)\s*(만|천)?\s*(엔|円|jpy|yen|달러|불|usd|dollars?|원|krw)?\s*$/i.exec(t||"");if(!m)return null;
    var cur=PRE[m[1]||""]||SUF[(m[4]||"").toLowerCase()]||"";var v=parseFloat(m[2].replace(/,/g,""))*({"만":1e4,"천":1e3}[m[3]||""]||1);return v>0?{cur:cur,v:v}:null;}
  function n(v,d){return v.toLocaleString("ko-KR",{maximumFractionDigits:d,minimumFractionDigits:d});}
  function fx(c,v){return c==="USD"?"$"+n(v,2):"¥"+n(v,0);}
  function rt(c,r){return c==="JPY"?n(r*100,2)+"원/100엔":n(r,2)+"원/달러";}
  function calc(a,short){var out=[];
    if(a.cur==="KRW"){["USD","JPY"].forEach(function(c){var r=R.rates[c];if(r)out.push(short?fx(c,a.v/r):"  ≈ "+fx(c,a.v/r)+"  (지금 "+rt(c,r)+")");});
      return short?n(a.v,0)+"원 ≈ "+out.join(" · "):n(a.v,0)+"원은\n"+out.join("\n");}
    var cs=a.cur?[a.cur]:["JPY","USD"];  // 단위 없이 숫자만: 엔·달러 둘 다
    cs.forEach(function(c){var r=R.rates[c];if(!r)return;
      if(short){out.push(fx(c,a.v)+" ≈ "+n(a.v*r,0)+"원");return;}
      out.push(fx(c,a.v)+" ≈ "+n(a.v*r,0)+"원\n  지금 환율 "+rt(c,r)+(R.avg[c]?"\n  내가 산 평균가 "+rt(c,R.avg[c])+" 기준 "+n(a.v*R.avg[c],0)+"원":""));});
    return out.join(short?" · ":"\n\n");}
  inp.addEventListener("input",function(){var a=parse(inp.value),t=a&&calc(a,true);var end=chat.scrollTop+chat.clientHeight>=chat.scrollHeight-4;hint.hidden=!t;hint.textContent=t||"";if(end)chat.scrollTop=chat.scrollHeight;});
  f.addEventListener("submit",function(e){e.preventDefault();var t=inp.value;inp.value="";hint.hidden=true;
    var a=parse(t),c=a&&calc(a,false);
    if(c){bubble({me:1,text:t.trim()},true);bubble({text:c},true);return;}
    say(t);});  // 그 밖(기록·명령, 환율을 아직 못 받은 경우)은 서버로
  document.querySelectorAll("[data-say]").forEach(function(b){b.onclick=function(){say(b.getAttribute("data-say"));};});
  // 캡처: 큰 사진은 폰에서 줄여서 보냄 (글자는 읽을 수 있게 긴 변 2000px)
  function shrink(file){return new Promise(function(ok){var img=new Image(),u=URL.createObjectURL(file);
    img.onload=function(){var s=Math.min(1,2000/Math.max(img.width,img.height));if(s>=1&&file.size<3e6){URL.revokeObjectURL(u);return ok(file);}
      var c=document.createElement("canvas");c.width=Math.round(img.width*s);c.height=Math.round(img.height*s);c.getContext("2d").drawImage(img,0,0,c.width,c.height);
      URL.revokeObjectURL(u);c.toBlob(function(b){ok(b||file);},"image/jpeg",0.9);};
    img.onerror=function(){URL.revokeObjectURL(u);ok(file);};img.src=u;});}
  cap.addEventListener("change",function(){var file=cap.files[0];cap.value="";if(!file)return;
    bubble({me:1,text:"캡처 1장"},true);var w=bubble({text:"캡처를 읽는 중이에요… (보통 10~30초)",wait:1});
    shrink(file).then(function(b){return post("/plan/capture",b,b.type||"image/jpeg");}).then(function(j){done(j.replies||[{text:j.error}],w);}).catch(function(e){fail(w,e);});});
})();"""

PUSH_JS = r"""(function(){
  var st=document.getElementById("push-st"),on=document.getElementById("push-on"),off=document.getElementById("push-off"),tst=document.getElementById("push-test");
  var ios=/iphone|ipad|ipod/i.test(navigator.userAgent),standalone=matchMedia("(display-mode: standalone)").matches||navigator.standalone;
  function show(t,a,b){st.innerHTML=t;on.hidden=!a;off.hidden=!b;tst.hidden=!b;}
  function j(url,body){return fetch(url,{method:body?"POST":"GET",credentials:"same-origin",headers:{"Content-Type":"application/json"},body:body?JSON.stringify(body):undefined}).then(function(r){return r.json();});}
  function key(s){s=s.replace(/-/g,"+").replace(/_/g,"/");s+="===".slice((s.length+3)%4);var r=atob(s),a=new Uint8Array(r.length);for(var i=0;i<r.length;i++)a[i]=r.charCodeAt(i);return a;}
  if(!("serviceWorker" in navigator)||!("PushManager" in window)||!("Notification" in window)){
    show(ios&&!standalone?"아이폰은 <b>홈 화면에 추가</b>한 앱에서 켤 수 있어요 (iOS 16.4 이상). Safari 공유 버튼 → 홈 화면에 추가":"이 브라우저는 앱 알림을 지원하지 않아요. 크롬이나 홈 화면 앱에서 열어 주세요.",0,0);return;}
  if(Notification.permission==="denied"){show("알림이 차단돼 있어요. 폰 설정 → 알림에서 이 앱(또는 브라우저)을 허용해 주세요.",0,0);return;}
  var slow=setTimeout(function(){show("앱 준비 중이에요. 잠시 뒤 새로고침해 주세요.",0,0);},5000);
  navigator.serviceWorker.ready.then(function(reg){clearTimeout(slow);
    function refresh(){reg.pushManager.getSubscription().then(function(s){s?show("<b>이 기기 알림 켜짐</b>",0,1):show("이 기기는 알림이 꺼져 있어요.",1,0);});}
    function same(a,b){if(!a||!b)return false;a=new Uint8Array(a);if(a.length!==b.length)return false;for(var i=0;i<a.length;i++)if(a[i]!==b[i])return false;return true;}
    function label(){return (navigator.userAgentData&&navigator.userAgentData.platform)||(ios?"iPhone":navigator.platform)||"";}
    // 열 때마다: 이 기기 등록을 서버에 다시 알림 (서버가 잊었거나 서버 열쇠가 바뀌었으면 자동으로 다시 등록)
    function heal(){return reg.pushManager.getSubscription().then(function(s){if(!s||Notification.permission!=="granted")return;
      return j("/plan/push/key").then(function(k){if(!k.key)return;var sk=key(k.key);
        if(same(s.options&&s.options.applicationServerKey,sk))return s;
        return s.unsubscribe().then(function(){return reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:sk});});
      }).then(function(n){if(n)return j("/plan/push/sub",{sub:n.toJSON(),label:label()});});}).catch(function(){});}
    refresh();heal();
    on.onclick=function(){on.disabled=true;Notification.requestPermission().then(function(p){
      if(p!=="granted")throw new Error("허용하지 않았어요");return j("/plan/push/key");}).then(function(k){
      if(!k.key)throw new Error("서버에 알림 기능이 아직 없어요 (update.sh 실행)");
      return reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:key(k.key)});}).then(function(s){
      return j("/plan/push/sub",{sub:s.toJSON(),label:label()});}).then(function(r){
      if(r.error)throw new Error(r.error);refresh();return j("/plan/push/test",{});}).catch(function(e){show("켜지 못했어요: "+e.message,1,0);}).then(function(){on.disabled=false;});};
    off.onclick=function(){reg.pushManager.getSubscription().then(function(s){if(!s)return;return j("/plan/push/unsub",{endpoint:s.endpoint}).then(function(){return s.unsubscribe();});}).then(refresh);};
    tst.onclick=function(){tst.disabled=true;heal().then(function(){return j("/plan/push/test",{});}).then(function(r){
      st.innerHTML=r.ok?"<b>테스트 알림을 보냈어요</b> (기기 "+r.devices+"대). 안 오면 폰 설정에서 이 앱의 알림·배터리 확인":"보내지 못했어요: "+(r.error||"알 수 없음")+". 끄기 → 다시 켜기를 해 보세요.";
    }).catch(function(e){st.textContent="보내지 못했어요: "+e.message;}).then(function(){tst.disabled=false;});};
  });
})();"""

TABS = [("plan", "계획"), ("world", "정세"), ("alerts", "알림"), ("report", "리포트")]

APP_JS = """<script>
(function(){
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(function(){});
  var r = document.documentElement, meta = document.querySelector('meta[name="theme-color"]');
  function tc(){ if (meta) meta.content = r.dataset.theme === "dark" ? "#1c1c21" : "#ffffff"; }
  tc(); new MutationObserver(tc).observe(r, {attributes:true, attributeFilter:["data-theme"]});
  var standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone;
  // 앱을 다시 열면(1분 이상 지난 뒤) 최신 환율로 새로고침
  var hid = 0;
  document.addEventListener("visibilitychange", function(){
    if (document.hidden) hid = Date.now();
    else if (hid && Date.now() - hid > 60000 && !document.activeElement.matches("input")) location.replace(location.pathname + location.search);
    else if (hid && Date.now() - hid > 5000 && window.fxHome) window.fxHome();  // 잠깐 나갔다 와도 환전 계획으로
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
  var MAP = {plan:"plan", leftover:"plan", autorec:"plan", record:"plan", history:"plan", logout:"plan", world:"world",
             calc:"plan", alerts:"alerts", appnoti:"alerts", act:"plan", report:"report"};
  var mq = matchMedia("(max-width: 640px)"), cur = "plan";
  Object.keys(MAP).forEach(function(id){ var el = document.getElementById(id); if (el) el.setAttribute("data-sec", MAP[id]); });
  // 폰: 네 탭을 옆으로 나란히 놓고(웹툰처럼 손가락을 따라 넘어감), PC는 그대로 한 화면
  var ORDER = ["plan", "world", "alerts", "report"], pager = null;
  if (mq.matches) {
    var wrap = document.createElement("div"), track = document.createElement("div"), pages = {};
    wrap.className = "pager"; track.className = "track"; wrap.appendChild(track);
    ORDER.forEach(function(k){ var pg = document.createElement("div"); pg.className = "page"; pg.dataset.page = k; pages[k] = pg; track.appendChild(pg); });
    var els = Array.prototype.slice.call(document.querySelectorAll("[data-sec]")).filter(function(el){ return el.getAttribute("data-sec").indexOf(" ") < 0; });
    if (els.length) {
      els[0].parentNode.insertBefore(wrap, els[0].closest("main > *") || els[0]);
      els.forEach(function(el){ pages[el.getAttribute("data-sec")].appendChild(el); el.classList.add("tab-on"); });
      pager = {wrap: wrap, track: track, pages: pages, idx: 0};
    }
  }
  function gap(){ return 16; }
  function place(x, anim){ pager.track.style.transition = anim ? "transform .26s cubic-bezier(.2,.8,.3,1)" : "none";
    pager.track.style.transform = "translateX(" + (-pager.idx * (pager.track.clientWidth + gap()) + x) + "px)"; }
  function fitHeight(){ pager.wrap.style.height = pager.pages[ORDER[pager.idx]].offsetHeight + "px"; }
  function show(tab, top){
    cur = MAP[tab] || "plan";
    if (pager) {
      document.body.classList.add("tabbed", "paged");
      pager.idx = ORDER.indexOf(cur);
      tabs.forEach(function(a){ a.classList.toggle("on", a.dataset.tab === cur); });
      var hh = document.querySelector("header h1"); if (hh) hh.textContent = ({plan:"환전 계획", world:"정세", alerts:"알림", report:"리포트"})[cur];
      place(0, false); fitHeight();
      if (top) scrollTo(0, 0);
      return;
    }
    tabs.forEach(function(a){ a.classList.toggle("on", a.dataset.tab === cur); });
    var h1 = document.querySelector("header h1");
    if (h1) h1.textContent = mq.matches ? ({plan:"환전 계획", world:"정세", alerts:"알림", report:"리포트"})[cur] : "환전 계획";
    if (!mq.matches) { document.body.classList.remove("tabbed"); return; }
    document.body.classList.add("tabbed");
    document.querySelectorAll("[data-sec]").forEach(function(el){ el.classList.toggle("tab-on", el.getAttribute("data-sec").split(" ").indexOf(cur) >= 0); });
    if (top) scrollTo(0, 0);
  }
  if (tabs.length) {
    tabs.forEach(function(a){ a.addEventListener("click", function(e){
      if (!mq.matches) return;            // PC: 원래처럼 해당 위치로 이동
      e.preventDefault(); show(a.dataset.tab, true);
    }); });
    // 폰: 앱을 열면 항상 환전 계획부터. 알림·리포트 링크처럼 #탭이 붙어 온 경우만 그 탭을 열고, 주소에서는 지움
    var h = location.hash.slice(1);
    show(MAP[h] ? h : "plan", false);
    if (h && mq.matches) history.replaceState(history.state, "", location.pathname + location.search);
    if (MAP[h] && mq.matches) { var el = document.getElementById(h); if (el) setTimeout(function(){ el.scrollIntoView(); }, 0); }
    window.fxHome = function(){ if (mq.matches && !document.body.classList.contains("sheet-open") && cur !== "plan") show("plan", true); };
    (mq.addEventListener ? mq.addEventListener("change", function(){ show(cur, false); }) : mq.addListener(function(){ show(cur, false); }));
    // 폰: 손가락을 따라 옆 탭이 같이 들어오고, 충분히 밀면 그 탭에서 멈춤
    var sx = 0, sy = 0, st = 0, skip = true, lock = null, dxNow = 0, off = 0, nb = null;
    if (pager) {
      addEventListener("resize", function(){ place(0, false); fitHeight(); });
      if ("ResizeObserver" in window) ORDER.forEach(function(k){ new ResizeObserver(function(){ if (ORDER[pager.idx] === k && !lock) fitHeight(); }).observe(pager.pages[k]); });
      document.addEventListener("touchstart", function(e){
        var t = e.touches[0], el = e.target;
        skip = e.touches.length > 1 || document.body.classList.contains("sheet-open")
          || (document.getElementById("assist") && !document.getElementById("assist").hidden)
          || !!(el.closest && el.closest("input, textarea, select, .curtog, .tabbar"));
        var sc = el.closest && el.closest(".scroll, .chips");  // 가로로 실제 넘칠 때만 그 안에서 스크롤
        if (sc && sc.scrollWidth > sc.clientWidth + 2) skip = true;
        sx = t.clientX; sy = t.clientY; st = Date.now(); lock = null; dxNow = 0;
      }, {passive: true});
      document.addEventListener("touchmove", function(e){
        if (skip) return;
        var t = e.touches[0], dx = t.clientX - sx, dy = t.clientY - sy;
        if (lock === null && (Math.abs(dx) > 10 || Math.abs(dy) > 10)) {
          lock = Math.abs(dx) > Math.abs(dy) * 1.2 ? "x" : "y";
          if (lock === "x") {  // 옆 탭은 지금 보고 있는 높이에 맞춰 위쪽부터 보이게
            off = Math.max(0, scrollY - (pager.wrap.getBoundingClientRect().top + scrollY));
            ORDER.forEach(function(k, i){ if (i !== pager.idx) pager.pages[k].style.transform = off ? "translateY(" + off + "px)" : ""; });
            pager.wrap.style.height = Math.max.apply(null, ORDER.map(function(k){ return pager.pages[k].offsetHeight; })) + off + "px";
          }
        }
        if (lock !== "x") return;
        e.preventDefault();
        var i = pager.idx + (dx < 0 ? 1 : -1);
        dxNow = (i < 0 || i >= ORDER.length) ? dx / 4 : dx;   // 끝 탭에서는 조금만 따라옴
        place(dxNow, false);
      }, {passive: false});
      document.addEventListener("touchend", function(){
        if (skip || lock !== "x") return;
        lock = "done";
        var w = pager.track.clientWidth, dx = dxNow, fast = Math.abs(dx) / Math.max(1, Date.now() - st) > 0.45 && Math.abs(dx) > 40;
        var i = pager.idx + (dx < 0 ? 1 : -1), go = i >= 0 && i < ORDER.length && (Math.abs(dx) > w * 0.25 || fast);
        if (go) pager.idx = i;
        place(0, true);
        setTimeout(function(){
          ORDER.forEach(function(k){ pager.pages[k].style.transform = ""; });
          if (go) { if (off) scrollTo(0, scrollY - off); show(ORDER[i], false); }
          else fitHeight();
          lock = null;
        }, 270);
      }, {passive: true});
    }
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
    // 다크 모드 버튼처럼 어디를 눌러도 다른 통화로 바뀜
    document.querySelectorAll(".curtog").forEach(function(t){ t.addEventListener("click", function(){
      var bs = t.querySelectorAll("[data-cur-btn]"), on = t.querySelector('[aria-selected="true"]') || bs[0];
      var next = bs[(Array.prototype.indexOf.call(bs, on) + 1) % bs.length];
      pickCur(next.getAttribute("data-cur-btn"));
    }); });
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
            '<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.css">'
            '<link rel="manifest" href="/manifest.webmanifest">'
            '<link rel="icon" href="/icons/icon-192.png?v=2">'
            '<link rel="apple-touch-icon" href="/icons/apple-touch-icon.png?v=2">'
            '<meta name="apple-mobile-web-app-capable" content="yes">'
            '<meta name="mobile-web-app-capable" content="yes">'
            '<meta name="apple-mobile-web-app-title" content="환전">'
            '<meta name="apple-mobile-web-app-status-bar-style" content="default">'
            '<meta name="theme-color" content="#ffffff">'
            '<script>try{var t=localStorage.getItem("fx-theme2");if(t)document.documentElement.dataset.theme=t;}catch(e){}</script>'
            f"<style>{CSS}</style></head><body><div class=band></div><main>")


def toss_page(cur: str, foreign: str, krw: str, target: str = "") -> str:
    """토스 앱을 열고, 자동 환전에 넣을 목표 환율·금액을 크게 보여주며 복사 버튼 제공. 값은 링크에 담긴 것만 사용."""
    cur = cur if cur in ("USD", "JPY") else ""
    try:
        f = float(foreign)
        k = int(float(krw))
    except ValueError:
        f, k = 0.0, 0
    try:
        t = float(target) if cur else 0.0
    except ValueError:
        t = 0.0
    name = {"USD": "달러", "JPY": "엔화"}.get(cur, "외화")
    amt = (f"{f:,.2f} USD" if cur == "USD" else f"{f:,.0f}엔") if f else ""
    body = (f'<div class="tp"><div class="tp-cap">환전 도우미</div>'
            f'<div class="tp-h">토스에서<br>{name} 자동 환전을 걸어 둘 차례예요</div>')
    if t > 0:
        tv = f"{t * (100 if cur == 'JPY' else 1):.2f}".rstrip("0").rstrip(".")
        body += (f'<div class="tp-card"><div class="tp-lbl">목표 환율 ({"100엔" if cur == "JPY" else "1달러"} 기준)</div>'
                 f'<div class="tp-amt">{escape(_short_rate(cur, t))} <span class="tp-sub">이하</span></div>'
                 f'<button class="tp-copy" data-v="{escape(tv)}">환율 복사</button></div>')
    if k:
        body += (f'<div class="tp-card"><div class="tp-lbl">환전 금액</div>'
                 f'<div class="tp-amt">{k:,}원</div><div class="tp-sub">≈ {escape(amt)}</div>'
                 f'<button class="tp-copy" data-v="{k}">금액 복사</button></div>')
    body += ('<ol class="tp-steps"><li><span>토스 외화통장에서 <b>원하는 환율에 환전하기</b>를 열어요</span></li>'
             '<li><span>목표 환율과 금액을 붙여넣고, 기간은 이번 주 일요일까지로 해요</span></li>'
             '<li><span>환전되면 완료 화면 캡처를 채팅에 올려 기록해요</span></li></ol></div>'
             '<div class="tp-bottom"><a class="tp-go" id="open" href="supertoss://">토스 앱 열기</a>'
             '<div class="tp-alt">앱이 안 열리면 <a href="https://toss.im">toss.im</a></div></div>')
    js = """<script>(function(){
  var a = document.getElementById("open");
  if (/android/i.test(navigator.userAgent)) a.href = "intent://#Intent;scheme=supertoss;package=viva.republica.toss;end";
  document.querySelectorAll(".tp-copy").forEach(function(c){ c.onclick = function(){
    var v = c.getAttribute("data-v");
    (navigator.clipboard ? navigator.clipboard.writeText(v) : Promise.reject()).then(function(){ c.textContent = "복사했어요"; },
      function(){ prompt("길게 눌러 복사하세요", v); });
  }; });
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


def _app_chrome(ext: dict | None = None) -> str:
    install = ('<div class="install" id="install"><img src="/icons/icon-192.png" alt="">'
               '<span id="install-txt"></span>'
               '<button id="install-go" style="display:none;padding:7px 12px">설치</button>'
               '<button class="x" id="install-x" aria-label="닫기">✕</button></div>')
    tabbar = ('<nav class="tabbar">' + "".join(f'<a href="#{k}" data-tab="{k}">{ICON[k]}{t}</a>' for k, t in TABS) + "</nav>")
    logout = ('<form class="logout" id="logout" method="post" action="/plan/logout">'
              '<button class="link">로그아웃</button></form>')
    return install, tabbar + logout + _assist_fab(ext) + APP_JS


def render(plan: dict | None, cfg, error: str | None, msg: str, ext: dict | None = None) -> str:
    head = _head("내 환전 계획")
    install, tail = _app_chrome(ext)
    top = ('<header><h1>환전 계획</h1><button class="theme" id="themeBtn" type="button"></button></header>'
           '<script>(function(){var b=document.getElementById("themeBtn"),r=document.documentElement;'
           f'var S={json.dumps(ICON["sun"])},M={json.dumps(ICON["moon"])};'
           'function p(){var d=r.dataset.theme==="dark";b.innerHTML=d?S:M;b.setAttribute("aria-label",d?"라이트 모드":"다크 모드");}p();'
           'b.onclick=function(){r.dataset.theme=r.dataset.theme==="dark"?"light":"dark";'
           'try{localStorage.setItem("fx-theme2",r.dataset.theme);}catch(e){}p();};})();</script>'
           '')
    top += '<nav class="jump">' + "".join(f'<a href="#{k}">{v}</a>' for k, v in JUMP) + "</nav>" + install
    if msg:
        top += f'<div class="msg">{escape(msg)}</div>'
    top += _act_banner(ext)
    if not plan:
        why = escape(error) if error else "예산 설정(/var/lib/fx-live/config.yaml)이 없거나 아직 환율을 받는 중입니다. 1분 뒤 새로고침하세요."
        return (head + top + f'<section class="card" id="plan"><div class="empty">{why}</div></section>'
                + _tools(ext) + tail + "</main></body></html>")

    upd = dt.datetime.fromtimestamp(plan["updated"], KST).strftime("%m/%d %H:%M")
    curs = [c for c in ("USD", "JPY") if any(g["currency"] == c for g in plan["goals"])]
    hold, real = plan.get("holdings"), plan.get("realized") or {}

    def enrich(g: dict) -> dict:  # 판매 기록 반영 (같은 통화 목표가 하나일 때만)
        if hold is None or sum(x["currency"] == g["currency"] for x in plan["goals"]) != 1:
            return g
        return dict(g, held=tuple(hold.get(g["currency"], (0.0, 0.0))), realized=real.get(g["currency"]))
    goals = '<div class="goals" id="plan">' + "".join(_goal_card(enrich(g), tuple(curs)) for g in plan["goals"]) + "</div>"

    news_card = _world_card(plan, upd, (ext or {}).get("macro"))

    rates = {g["goal"]: g["rate"] * (100 if g["currency"] == "JPY" else 1) for g in plan["goals"]}
    opts = "".join(f'<option value="{escape(g.name)}" data-cur="{g.currency}" data-rate="{rates.get(g.name, 0):.2f}">'
                   f'{escape(g.name)} ({g.currency})</option>' for g in (cfg.goals if cfg else []))
    first = plan["goals"][0] if plan["goals"] else None
    rate_hint = ""
    if first:
        rate_hint = f'{first["rate"] * (100 if first["currency"] == "JPY" else 1):.2f}'
    def line(kind: str, x: dict, full: bool) -> str:
        c = x["currency"]
        amt = (f'{x["foreign"]:,.2f}'.removesuffix(".00") + "달러") if c == "USD" else f'{x["foreign"]:,.0f}엔'
        rate = _short_rate(c, x["rate"])
        sub = f'{int(x["date"][5:7])}월 {int(x["date"][8:10])}일 · {"100엔 " if c == "JPY" else ""}{rate}'
        won = f'{x["krw"]:,.0f}원'
        right = f'<span class="tx-won">{won}</span>'
        if full:  # 전체보기에서만 삭제
            act = "/plan/delete_sale" if kind == "sale" else "/plan/delete"
            right += (f'<form method="post" action="{act}" onsubmit="return confirm(\'이 기록을 지울까요?\')">'
                      f'<input type="hidden" name="date" value="{escape(x["date"])}"><input type="hidden" name="cur" value="{c}">'
                      f'<input type="hidden" name="foreign" value="{x["foreign"]}"><input type="hidden" name="rate" value="{x["rate"]}">'
                      f'<button class="pill-btn">삭제</button></form>')
        return (f'<div class="tx" data-cur="{c}"><span class="tx-ic {c}{" sale" if kind == "sale" else ""}">{"$" if c == "USD" else "¥"}</span>'
                f'<div class="tx-l"><b>{amt} {"판매" if kind == "sale" else "구매"}</b><span class="small">{escape(sub)}</span></div>'
                f'<div class="tx-r">{right}</div></div>')

    # 최신순: 날짜 → 같은 날은 판매가 위 → 같은 날 같은 종류는 나중에 적은 기록이 위 (파일에 적힌 순서)
    rows = [(p["date"], 0, i, "buy", p) for i, p in enumerate(plan["purchases"])] + \
           [(x["date"], 1, i, "sale", x) for i, x in enumerate(plan.get("sales", []))]
    rows.sort(key=lambda r: (r[0], r[1], r[2]), reverse=True)
    rows = [(r[0], r[1], r[3], r[4]) for r in rows]
    SHOW = 4
    card, sheet, foot = "", "", ""
    for c in ("USD", "JPY"):
        mine = [r for r in rows if r[3]["currency"] == c]
        name = "달러" if c == "USD" else "엔화"
        if not mine:
            card += f'<div class="empty" data-cur="{c}">{name} 기록이 아직 없어요</div>'
            continue
        buys = [r[3] for r in mine if r[2] == "buy"]
        f = sum(p["foreign"] for p in buys)
        k = sum(p["krw"] for p in buys)
        fx = f"${f:,.2f}" if c == "USD" else f"¥{f:,.0f}"
        card += (f'<div class="tx-sum" data-cur="{c}"><span class="small">모은 {name}</span><b>{fx}</b>'
                 f'<span class="small">{k:,.0f}원 · {len(buys)}번</span></div>')
        card += "".join(line(r[2], r[3], False) for r in mine[:SHOW])
        month = None
        for r in mine:
            if r[0][:7] != month:
                month = r[0][:7]
                sheet += f'<div class="tx-day" data-cur="{c}">{int(month[:4])}년 {int(month[5:7])}월</div>'
            sheet += line(r[2], r[3], True)
        foot += (f'<button type="button" class="list-foot" data-cur="{c}" data-open="hist-all">'
                 f'<span>{len(mine)}건</span><span>전체보기{ICON["chev"]}</span></button>')
    table = ('<section class="card" id="history" style="margin-top:16px"><p class="card-title">환전 기록</p>'
             + (f'<div class="recs">{card}</div>{foot}' if rows else '<div class="empty">아직 기록이 없어요</div>')
             + "</section>")
    if rows:
        table += (f'<div class="sheet" id="hist-all" hidden role="dialog" aria-label="환전 기록 전체">'
                  f'<div class="sheet-h"><button type="button" class="back" data-close aria-label="뒤로">{ICON["back"]}</button>'
                  f'<b>환전 기록</b><button type="button" class="edit" data-edit>편집</button></div><div class="sheet-b">{sheet}</div></div>' + SHEET_JS)
    # 계획 탭 순서: 목표 카드 → 환전 기록 → (생활 도구 안의) 여행 후 남은 엔화
    return head + top + goals + table + news_card + _tools(ext) + tail + "</main></body></html>"
