// Spoken Hindi: small talk is left alone, a question to Nova is answered in the same language.
import { check, finish, launch, lines, person, sleep, speak, until } from "./lib.mjs";
const browser = await launch();
const room = `call-h${Math.random().toString(36).slice(2, 10)}`;
const [asha, ben] = await Promise.all([person(browser, "Asha", room), person(browser, "Ben", room)]);
await until(async () => (await asha.locator(".tile").count()) === 4 && !(await asha.getByText("on their way").count()), 40000);
const nova = async () => (await lines(ben)).filter((l) => l.startsWith("Nova:"));
await speak(asha, "chai"); await sleep(5000);
check((await nova()).length === 0, "small talk in Hindi is left alone");
await speak(asha, "goa");
check(await until(async () => (await nova()).length > 0, 20000), "a question in Hindi is answered");
const answer = (await nova())[0] ?? "";
check(/[\u0900-\u097f]|\b(hai|ke|mein|sabse|se|ka|ki)\b/i.test(answer), "in Hindi or Hinglish");
(await lines(ben)).forEach((l) => console.log("       ", l));
await browser.close();
finish();
