// Switching the mic on and off
import { check, finish, launch, log, person, sleep, statuses, until } from "./lib.mjs";
const browser = await launch();
const micButton = (p) => p.locator(".mic");
const live = (p) => p.evaluate(() => window.__mic.live.filter((t) => t.readyState === "live").length);
const label = (p) => micButton(p).innerText();
const notices = (p) => p.locator(".notice").allInnerTexts().then((x) => x.join(" / "));
const room = `call-a${Math.random().toString(36).slice(2, 10)}`;
const [asha, ben] = await Promise.all([person(browser, "Asha", room), person(browser, "Ben", room)]);
check(await until(async () => (await label(asha)) === "Mic on"), "mic is on after joining");
check(await until(async () => (await statuses(ben)).Asha === "listening"), "Ben sees Asha's mic on");
await micButton(asha).click();
check(await until(async () => (await label(asha)) === "Muted"), "click mutes");
check(await until(async () => (await live(asha)) === 0), "muting releases the microphone (recording light off)");
check(await until(async () => (await statuses(ben)).Asha === "muted"), "Ben sees Asha muted");
await asha.keyboard.press("m");
check(await until(async () => (await label(asha)) === "Mic on" && (await live(asha)) === 1), "M turns it back on, with one open mic");
await asha.getByLabel("Type to the group").click({ timeout: 40000 });
await asha.keyboard.type("mmm"); await sleep(500);
check((await label(asha)) === "Mic on", "typing the letter m doesn't mute");
await asha.getByLabel("Type to the group").fill(""); await asha.locator("h1").click();
for (let i = 0; i < 7; i++) await asha.keyboard.press("m");
await sleep(2500);
check((await label(asha)) === "Muted" && (await live(asha)) === 0, "seven fast presses end up muted");
check((await statuses(ben)).Asha === "muted", "and Ben agrees");

await asha.keyboard.press("m"); check(await until(async () => (await label(asha)) === "Mic on"), "on again before unplugging");
await asha.evaluate(() => { const t = window.__mic.live.at(-1); navigator.mediaDevices.getUserMedia = async () => { throw new DOMException("gone", "NotFoundError"); }; t.stop(); t.dispatchEvent(new Event("ended")); });
check(await until(async () => (await label(asha)) === "Muted", 6000), "unplugging the mic shows as muted");
check(await until(async () => (await asha.locator(".notice.bad").count()) > 0, 5000), `with an explanation: ${await asha.locator(".notice.bad").allInnerTexts()}`);
await asha.screenshot({ path: "e2e/shots/mic-lost.png" });

await browser.close();
finish();
