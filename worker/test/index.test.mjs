import assert from "node:assert/strict";
import { test } from "node:test";
import { step, inWindow, kstDate, fetchRate, runCheck } from "../src/index.js";

const T0 = Date.parse("2026-12-03T09:00:00+09:00");
const q = (price, min) => ({ cur: "USD", price, ts: T0 + min * 60000, prevClose: 1400 });

test("first quote creates state, no alert", () => {
  const r = step(undefined, q(1400, 0), T0);
  assert.equal(r.changed, true); assert.equal(r.alert, null); assert.equal(r.state.low, 1400);
});

test("new low after 1h alerts once, then cooldown/min-drop", () => {
  let s = step(undefined, q(1400, 0), T0).state;
  let r = step(s, q(1399, 30), T0 + 30 * 60000); assert.equal(r.alert, null); s = r.state; // 1시간 전
  r = step(s, q(1398, 61), T0 + 61 * 60000); assert.match(r.alert, /최저가 갱신/); s = r.state;
  r = step(s, q(1390, 70), T0 + 70 * 60000); assert.equal(r.alert, null); s = r.state; // 쿨다운
  r = step(s, q(1389, 130), T0 + 130 * 60000); assert.match(r.alert, /1,389/); s = r.state;
  r = step(s, q(1388.5, 200), T0 + 200 * 60000); assert.equal(r.alert, null); // 0.1% 미만 하락
});

test("not low → no alert; unchanged state → no write", () => {
  let s = step(undefined, q(1400, 0), T0).state;
  const r = step(s, q(1401, 90), T0 + 90 * 60000);
  assert.equal(r.alert, null);
  const r2 = step(r.state, q(1400.5, 95), T0 + 95 * 60000);
  assert.equal(r2.changed, false);
});

test("day rollover resets and stale quote is ignored", () => {
  const s = step(undefined, q(1400, 0), T0).state;
  const next = T0 + 24 * 3600000;
  assert.equal(step(s, q(1400, 0), next).changed, false); // 오늘 고시 아님
  const r = step(s, { ...q(1410, 0), ts: next }, next);
  assert.equal(r.state.date, "2026-12-04"); assert.equal(r.state.low, 1410);
});

test("KST window", () => {
  const at = (iso) => inWindow(Date.parse(iso));
  assert.equal(at("2026-12-03T08:00:00+09:00"), true);   // 목 08시
  assert.equal(at("2026-12-03T05:00:00+09:00"), false);  // 목 05시
  assert.equal(at("2026-12-05T01:30:00+09:00"), true);   // 토 01:30 (금요일 밤 연장)
  assert.equal(at("2026-12-05T09:00:00+09:00"), false);  // 토 09시
  assert.equal(at("2026-12-07T01:00:00+09:00"), false);  // 월 01시
  assert.equal(kstDate(Date.parse("2026-12-03T23:30:00+09:00")), "2026-12-03");
});

test("live naver fetch + runCheck with fake KV", { skip: !process.env.LIVE }, async () => {
  const u = await fetchRate("USD"), j = await fetchRate("JPY");
  console.log(u, j);
  assert.ok(u.price > 500 && u.price < 3000); assert.ok(j.price > 3 && j.price < 30);
  const store = {}; let puts = 0;
  const env = { STATE: { get: async (k) => (store[k] ? JSON.parse(store[k]) : null), put: async (k, v) => { store[k] = v; puts++; } } };
  await runCheck(env, u.ts + 60000);
  console.log(store.state);
  assert.equal(puts, inWindow(u.ts + 60000) ? 1 : 0);
});
