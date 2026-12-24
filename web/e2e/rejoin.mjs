// Leaving and coming back, and AIs that vanish. Muted people, so it costs nothing.
import { AgentDispatchClient, RoomServiceClient } from "livekit-server-sdk";
import { BASE, check, finish, launch, log, person, sleep, until } from "./lib.mjs";
process.loadEnvFile(new URL("../../agent/.env", import.meta.url));
const rooms = new RoomServiceClient(process.env.LIVEKIT_URL, process.env.LIVEKIT_API_KEY, process.env.LIVEKIT_API_SECRET);
const browser = await launch(); const id = Math.random().toString(36).slice(2, 10);
const both = (p, ms = 20000) => until(async () => (await p.locator(".tile.nova").count()) === 1 && (await p.locator(".tile.rex").count()) === 1, ms);
async function comeBack(wait) {
  const room = `call-w${wait}-${id}`; let p = await person(browser, "Asha", room); await both(p);
  await p.locator(".danger").click(); await sleep(wait * 1000);
  await p.getByRole("button", { name: "Rejoin" }).click(); await p.getByRole("button", { name: "Join call" }).click(); await p.locator(".call").waitFor();
  await sleep(22000); // past the time when the first AIs would have left
  check(await both(p, 12000), `AIs are there after leaving and rejoining ${wait}s later`);
}
async function vanish() {
  const room = `call-v-${id}`; const p = await person(browser, "Asha", room); const q = await person(browser, "Ben", room); await both(p); await sleep(1000);
  for (const x of await rooms.listParticipants(room)) if (!x.identity.startsWith("human-")) await rooms.removeParticipant(room, x.identity).catch(() => {});
  check(await until(async () => /on their way/.test((await p.locator(".notices").allInnerTexts()).join()), 10000), "people are told when the AIs drop out");
  const t = Date.now(); check(await both(p, 45000), `and the AIs come back by themselves (${Math.round((Date.now() - t) / 1000)}s)`);
  await sleep(4000); check((await q.locator(".tile").count()) === 4, "with exactly one Nova and one Rex");
  await p.getByLabel("Type to the group").fill("hello all", { timeout: 5000 }); await p.keyboard.press("Enter");
  check(await until(async () => (await q.locator(".line").count()) > 0, 5000), "and they hear people again");
}
async function nobodyThere() {
  const room = `call-n-${id}`; const { LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET } = process.env;
  await rooms.createRoom({ name: room, emptyTimeout: 60 });
  await new AgentDispatchClient(LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET).createDispatch(room, process.env.E2E_AGENT ?? "floorkin");
  const count = async () => (await rooms.listParticipants(room).catch(() => [])).length;
  const came = await until(async () => (await count()) > 0, 25000);
  check(came && await until(async () => (await rooms.listRooms([room])).length === 0, 40000), "AIs that arrive after everyone has gone don't stay");
}
const bad = await fetch(`${BASE}/api/wake`, { method: "POST", body: JSON.stringify({ token: "x" }) }); check(bad.status === 403, "strangers can't summon the AIs into a call");
await Promise.all([comeBack(2), comeBack(23), vanish(), nobodyThere()]);
await browser.close(); finish();
