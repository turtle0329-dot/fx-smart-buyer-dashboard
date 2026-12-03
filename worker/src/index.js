// fx-live: 하나은행 고시 매매기준율 실시간 중계 + 오늘 최저가 텔레그램 알림
// - GET /rates : 웹페이지가 15초마다 호출 (10초 캐시)
// - cron 1분  : 오늘 최저가를 새로 찍으면 텔레그램 발송

const CODES = { USD: "FX_USDKRW", JPY: "FX_JPYKRW" };
const UNIT = { USD: 1, JPY: 100 }; // 네이버/은행은 엔화를 100엔 기준으로 고시
const NAVER = "https://m.stock.naver.com/front-api/marketIndex/productDetail";
const KST = 9 * 3600 * 1000;

export const RULE = {
  minElapsedMin: 60, // 오늘 첫 고시 후 1시간 지나야 '최저' 판단
  minDropPct: 0.1,   // 직전 알림보다 0.1% 이상 더 내려가야 재알림
  cooldownMin: 60,   // 알림 간 최소 간격
};

const num = (s) => Number(String(s).replace(/,/g, ""));
export const kstDate = (ms) => new Date(ms + KST).toISOString().slice(0, 10);

export async function fetchRate(cur) {
  const url = `${NAVER}?category=exchange&reutersCode=${CODES[cur]}`;
  const r = await fetch(url, { headers: { "User-Agent": "Mozilla/5.0 (fx-live)" } });
  if (!r.ok) throw new Error(`naver ${cur} ${r.status}`);
  const res = (await r.json()).result;
  const price = num(res.closePrice) / UNIT[cur];
  const change = num(res.fluctuations) / UNIT[cur] * (res.fluctuationsType?.name === "FALLING" ? -1 : 1);
  return {
    cur,
    price,                                   // 1단위당 원화
    ts: Date.parse(res.localTradedAt),       // 고시 시각 (ms)
    prevClose: price - change,
    status: res.marketStatus,
  };
}

export const fmt = (cur, v) =>
  cur === "JPY"
    ? `${(v * 100).toLocaleString("ko-KR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}원/100엔`
    : `${v.toLocaleString("ko-KR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}원/달러`;

// 한 통화의 하루 상태를 갱신. 반환: { state, changed, alert(메시지|null) }
export function step(prev, q, nowMs, rule = RULE) {
  const day = kstDate(q.ts);
  if (day !== kstDate(nowMs)) return { state: prev, changed: false, alert: null }; // 오늘 고시 없음
  let s = prev && prev.date === day ? { ...prev } : null;
  let changed = false;
  if (!s) {
    s = { date: day, firstTs: q.ts, low: q.price, lowTs: q.ts, high: q.price, highTs: q.ts, alert: null };
    changed = true;
  }
  if (q.price < s.low) { s.low = q.price; s.lowTs = q.ts; changed = true; }
  if (q.price > s.high) { s.high = q.price; s.highTs = q.ts; changed = true; }

  let alert = null;
  const isLow = q.price <= s.low;
  const elapsed = q.ts - s.firstTs >= rule.minElapsedMin * 60000;
  const a = s.alert;
  const okAgain = !a || (nowMs - a.at >= rule.cooldownMin * 60000 && q.price <= a.price * (1 - rule.minDropPct / 100));
  if (isLow && elapsed && okAgain) {
    s.alert = { at: nowMs, price: q.price };
    changed = true;
    const chg = q.prevClose ? ` (전일 대비 ${((q.price / q.prevClose - 1) * 100).toFixed(2)}%)` : "";
    const hm = new Date(q.ts + KST).toISOString().slice(11, 16);
    alert = `🔔 ${q.cur} 오늘 최저가 갱신: ${fmt(q.cur, q.price)}${chg}\n` +
            `   ${hm} 고시 · 오늘 범위 ${fmt(q.cur, s.low)} ~ ${fmt(q.cur, s.high)}`;
  }
  return { state: s, changed, alert };
}

// 평일 한국시간 08:00 ~ 다음날 02:00 (토요일 02시까지 포함)
export function inWindow(nowMs) {
  const d = new Date(nowMs + KST);
  const dow = d.getUTCDay(), h = d.getUTCHours();
  if (h >= 8) return dow >= 1 && dow <= 5;
  if (h < 2) return dow >= 2 && dow <= 6;
  return false;
}

async function sendTelegram(env, text) {
  if (!env.TELEGRAM_BOT_TOKEN || !env.TELEGRAM_CHAT_ID) return false;
  const r = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ chat_id: env.TELEGRAM_CHAT_ID, text, disable_web_page_preview: true }),
  });
  return r.ok;
}

export async function runCheck(env, nowMs = Date.now()) {
  if (!inWindow(nowMs)) return [];
  const state = (await env.STATE.get("state", "json")) || {};
  let dirty = false;
  const sent = [];
  for (const cur of Object.keys(CODES)) {
    let q;
    try { q = await fetchRate(cur); } catch (e) { console.log(String(e)); continue; }
    const { state: s, changed, alert } = step(state[cur], q, nowMs);
    if (changed) { state[cur] = s; dirty = true; }
    if (alert) { await sendTelegram(env, alert); sent.push(alert); }
  }
  if (dirty) await env.STATE.put("state", JSON.stringify(state)); // 변화 있을 때만 기록 (무료 한도 절약)
  return sent;
}

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, OPTIONS",
};

async function handleRates(env, ctx) {
  const cache = caches.default;
  const key = new Request("https://fx-live.cache/rates");
  const hit = await cache.match(key);
  if (hit) return new Response(hit.body, { headers: { ...Object.fromEntries(hit.headers), ...CORS } });
  const rates = {};
  for (const cur of Object.keys(CODES)) {
    try {
      const q = await fetchRate(cur);
      rates[cur] = { price: q.price, ts: Math.floor(q.ts / 1000), prevClose: q.prevClose, status: q.status };
    } catch (e) { console.log(String(e)); }
  }
  const state = (await env.STATE.get("state", "json")) || {};
  const body = JSON.stringify({ updated: Math.floor(Date.now() / 1000), rates, day: state });
  const res = new Response(body, {
    headers: { "content-type": "application/json; charset=utf-8", "Cache-Control": "public, max-age=10" },
  });
  ctx.waitUntil(cache.put(key, res.clone()));
  return new Response(body, { headers: { "content-type": "application/json; charset=utf-8", ...CORS } });
}

export default {
  async fetch(req, env, ctx) {
    if (req.method === "OPTIONS") return new Response(null, { headers: CORS });
    const path = new URL(req.url).pathname;
    if (path === "/rates") return handleRates(env, ctx);
    return new Response("fx-live: GET /rates", { headers: CORS });
  },
  async scheduled(_event, env, ctx) {
    ctx.waitUntil(runCheck(env));
  },
};
