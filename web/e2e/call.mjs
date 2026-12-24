// Three people in three real browser windows, using the real interface, with real speech.
import { BASE, check, finish, launch, lines, log, person, sleep, speak, statuses, until } from "./lib.mjs";

const room = `call-t${Math.random().toString(36).slice(2, 10)}`;
const browser = await launch();
const [asha, ben] = await Promise.all(["Asha", "Ben"].map((n) => person(browser, n, room)));
const all = [asha, ben];
const ready = await until(async () => (await asha.locator(".tile").count()) === 4 && !(await asha.getByText("on their way").count()), 40000);
check(ready, "two people and both AIs are in the call");
const ai = async (p) => (await lines(p)).filter((l) => /^(Nova|Rex):/.test(l));
const settle = async (p) => { await sleep(1200); await until(async () => { const s = await statuses(p); return [s.Nova, s.Rex].every((x) => x === "listening"); }, 45000); };

await speak(asha, "slides"); await sleep(800);
await speak(ben, "tonight"); await sleep(3500);
check((await ai(asha)).length === 0, "AIs stay out of a chat between people");

await speak(asha, "capital");
check(await until(async () => (await ai(ben)).some((l) => /canberra/i.test(l))), "Nova answers when called by name");
await asha.screenshot({ path: "e2e/shots/call.png" });
await settle(asha);
await speak(asha, "nz");
check(await until(async () => (await ai(ben)).some((l) => /wellington/i.test(l))), "follow-up without a name is answered");
await settle(asha);

const priya = await person(browser, "Priya", room); all.push(priya);
check(await until(async () => (await lines(priya)).length >= 4), "a late joiner sees what was said");
check((await lines(asha)).length >= 6, "the others keep their whole transcript");

await speak(ben, "story");
await until(async () => (await statuses(ben)).Nova === "speaking");
await sleep(2500);
await ben.screenshot({ path: "e2e/shots/nova.png" });
const cutAt = Date.now();
await speak(priya, "stop");
check(await until(async () => (await statuses(ben)).Nova === "listening", 3000), `Nova stops when Priya talks over it (${Date.now() - cutAt} ms including the sentence)`);
await sleep(2500);
check((await statuses(ben)).Nova === "listening", "and stays quiet");

await speak(priya, "debate");
check(await until(async () => { const l = await ai(ben); return /^Rex/.test(l.at(-1)) && /^Nova/.test(l.at(-2)); }, 60000), "Nova then Rex debate");
await settle(asha);
await speak(ben, "task"); await sleep(2500);

await ben.getByLabel("Type to the group").fill("Rex, in one short sentence, what is the biggest risk?");
await ben.keyboard.press("Enter");
check(await until(async () => /^Rex/.test((await lines(asha)).at(-1)), 20000), "a typed question gets a spoken answer");
await settle(asha);

await asha.getByRole("tab", { name: "Notes" }).click();
await asha.getByRole("button", { name: "Write notes" }).click();
check(await until(async () => (await asha.locator(".notes").count()) > 0, 35000), "notes are written");
await ben.getByRole("tab", { name: "Notes" }).click();
check((await ben.locator(".notes").count()) > 0, "and everyone sees them");
await asha.screenshot({ path: "e2e/shots/notes.png" });

log("--- transcript"); await asha.getByRole("tab", { name: "Transcript" }).click();
(await lines(asha)).forEach((l) => console.log("       ", l));
log("--- notes"); console.log(await ben.locator(".notes").innerText());
await asha.getByRole("tab", { name: "Decisions" }).click();
log("---", await asha.locator(".scroll .empty").innerText());
for (const p of all) check(p.errors.length === 0, `no page errors ${p.errors.slice(0, 3).join(" | ")}`);
await browser.close();
finish();
