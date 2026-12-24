// Lobby, devices and failures
import { check, finish, launch, log, person, sleep, statuses, until } from "./lib.mjs";
const browser = await launch();
const micButton = (p) => p.locator(".mic");
const live = (p) => p.evaluate(() => window.__mic.live.filter((t) => t.readyState === "live").length);
const label = (p) => micButton(p).innerText();
const notices = (p) => p.locator(".notice").allInnerTexts().then((x) => x.join(" / "));
const room = `call-c${Math.random().toString(36).slice(2, 10)}`;
// Joining muted
const cara = await person(browser, "Cara", room, { join: false });
await cara.getByRole("button", { name: "Test your mic" }).click();
await cara.locator(".meter").waitFor();
await cara.screenshot({ path: "e2e/shots/lobby.png" });
await cara.getByRole("button", { name: "Join with your mic off" }).click();
check((await live(cara)) === 0, "turning the mic off in the lobby releases it");
await cara.getByLabel("Your first name").fill("Cara");
await cara.getByRole("button", { name: "Join call" }).click();
await cara.locator(".call").waitFor();
await sleep(2000);
check((await label(cara)) === "Muted" && (await live(cara)) === 0, "joining muted never opens the mic");


await cara.getByRole("button", { name: "Turn your microphone on" }).click();
check(await until(async () => (await label(cara)) === "Mic on"), "and it can be turned on later");
await cara.locator(".picker select").selectOption("d1");
check(await until(async () => JSON.stringify(await cara.evaluate(() => window.__mic.asked)).includes("d1")), "switching to the headset asks for that device");
await sleep(500);
check((await label(cara)) === "Mic on" && (await live(cara)) === 1, "and keeps the mic on, with one open mic");
await Promise.all([["NotAllowedError", /blocking/], ["NotFoundError", /No microphone/], ["NotReadableError", /Another app/], ["hang", /choose Allow/]].map(async ([fail, words], i) => {
  const p = await person(browser, "Eve", `${room}-${i}`, { fail, context: { viewport: { width: 390, height: 844 } } });
  check(await until(async () => words.test(await notices(p)), 8000), `${fail} is explained: ${(await notices(p)).slice(0, 70)}`);
  if (fail !== "hang") check((await label(p)) === "Muted", `${fail} shows as muted`);
  if (!i) { await p.evaluate(() => { window.__fail = null; }); await micButton(p).click();
    check(await until(async () => (await label(p)) === "Mic on" && !/blocking/.test(await notices(p))), "allowing it afterwards works and clears the message");
    await until(async () => (await p.locator(".tile").count()) === 3, 20000); await p.screenshot({ path: "e2e/shots/phone.png" }); }
  await p.close();
}));
await browser.close();
finish();
