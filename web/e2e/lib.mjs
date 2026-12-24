import { chromium } from "playwright-core";
import { readFileSync } from "node:fs";

export const BASE = process.env.BASE ?? "http://localhost:3000";
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const t0 = Date.now();
export const log = (...a) => console.log(((Date.now() - t0) / 1000).toFixed(1).padStart(6), ...a);
let failed = 0;
export const check = (ok, what) => { if (!ok) failed++; log(ok ? "PASS" : "FAIL", what); };
export const finish = () => { log(failed ? `${failed} FAILED` : "ALL PASSED"); process.exitCode = failed ? 1 : 0; };

export const launch = (args = []) => chromium.launch({
  channel: "chrome", headless: true, args: ["--autoplay-policy=no-user-gesture-required", ...args],
});

// A microphone we control: every getUserMedia call returns a fresh stream we can play clips into.
const FAKE_MIC = () => {
  // Lets a test cut every connection the call has, the way a lost network does.
  const net = (window.__net = { down: false, open: [], count: 0 });
  const WS = window.WebSocket, PC = window.RTCPeerConnection;
  window.WebSocket = class extends WS { constructor(u, p) { super(net.down ? "ws://127.0.0.1:9" : u, p); net.open.push(this); net.count++; } };
  window.RTCPeerConnection = class extends PC { constructor(...a) { super(...a); net.open.push(this); } };
  window.__cut = (ms) => { net.down = true; net.open.splice(0).forEach((c) => c.close()); setTimeout(() => (net.down = false), ms); };

  const ctx = new AudioContext();
  window.__mic = { opens: 0, live: [] };
  // window.__fail: a DOMException name to throw, or "hang". Two pretend devices are listed.
  const devices = ["Built-in mic", "Headset"].map((label, i) => ({ kind: "audioinput", deviceId: `d${i}`, groupId: "g", label }));
  navigator.mediaDevices.enumerateDevices = async () => devices;
  navigator.mediaDevices.getUserMedia = async (c) => {
    window.__mic.asked = c;
    if (window.__fail === "hang") await new Promise(() => {});
    if (window.__fail) throw new DOMException("test", window.__fail);
    await ctx.resume();
    const out = ctx.createMediaStreamDestination();
    const hum = ctx.createOscillator(), quiet = ctx.createGain();
    quiet.gain.value = 0.0005; hum.connect(quiet).connect(out); hum.start();
    window.__mic.out = out; window.__mic.opens++; window.__mic.live.push(out.stream.getAudioTracks()[0]);
    return out.stream;
  };
  window.__play = async (b64) => {
    const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
    const src = ctx.createBufferSource();
    src.buffer = await ctx.decodeAudioData(bytes.buffer);
    src.connect(window.__mic.out); src.start();
    await new Promise((r) => (src.onended = r));
  };
};

export async function person(browser, name, room, opts = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, permissions: ["clipboard-read", "clipboard-write"], ...opts.context });
  const page = await ctx.newPage();
  page.errors = [];
  page.on("pageerror", (e) => page.errors.push(e.message));
  page.on("console", (m) => m.type() === "error" && page.errors.push(m.text()));
  await page.addInitScript(FAKE_MIC);
  if (opts.fail) await page.addInitScript((f) => { window.__fail = f; }, opts.fail);
  await page.goto(`${BASE}/r/${room}`);
  if (opts.join === false) return page;
  await page.getByLabel("Your first name").fill(name);
  await page.getByRole("button", { name: "Join call" }).click();
  await page.locator(".call").waitFor({ timeout: 20000 });
  return page;
}
export const speak = (page, clip) => page.evaluate((b) => window.__play(b), readFileSync(new URL(`clips/${clip}.wav`, import.meta.url)).toString("base64"));
export const lines = (page) => page.locator(".line:not(.interim)").allInnerTexts().then((l) => l.map((x) => x.replace("\n", ": ")));
export const statuses = (page) => page.locator(".tile").evaluateAll((t) => Object.fromEntries(t.map((x) => [x.querySelector(".name").firstChild.textContent, x.querySelector(".status").textContent])));
export async function until(fn, ms = 15000) {
  const end = Date.now() + ms;
  while (Date.now() < end) { if (await fn()) return true; await sleep(100); }
  return false;
}
