// More calls than the agent can take: the ones left waiting are told why, and get the AIs once others end.
// Everyone is muted, so it costs nothing. Meant for a deployed site: BASE=https://your-site node e2e/busy.mjs
import { check, finish, launch, log, person, sleep, until } from "./lib.mjs";
const browser = await launch(); const id = Math.random().toString(36).slice(2, 10);
const has = async (p) => (await p.locator(".tile.nova").count()) === 1 && (await p.locator(".tile.rex").count()) === 1;
const calls = [];
for (let n = 1; n <= Number(process.env.CALLS ?? 6); n++) { calls.push(await person(browser, "Asha", `call-b${n}-${id}`)); await sleep(1500); }
await sleep(27000);
const waiting = [], served = [];
for (const p of calls) ((await has(p)) ? served : waiting).push(p);
log(`${served.length} calls have the AIs, ${waiting.length} waiting`);
check(served.length >= 2, "at least two calls run at once");
for (const p of waiting) check(/taking longer than usual/.test((await p.locator(".notices").allInnerTexts()).join()), "a waiting call is told why");
if (waiting.length) {
  for (const p of served) await p.locator(".danger").click();
  const t = Date.now(); const ok = await until(async () => (await Promise.all(waiting.map(has))).every(Boolean), 75000);
  check(ok, `and gets the AIs after the others end (${Math.round((Date.now() - t) / 1000)}s)`);
}
await browser.close(); finish();
