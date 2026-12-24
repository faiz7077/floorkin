# Floorkin

Group calls with AI participants that know when to speak, when to stay quiet, and when to stop.

One conductor hears every person on a separate audio track, keeps one shared transcript, and decides which AI may speak. The AIs never decide for themselves, so they can't talk over each other or loop.

## What it does

- Up to 5 people and 2 AIs, Nova and Rex, in one voice call. People join from a link, in the browser.
- The AIs answer to their names, follow up without being named again, debate each other when asked, and stop when talked over.
- Every choice to speak or stay quiet is shown, with the reason.
- Type instead of talking, get shared notes, and download the transcript. Nothing is stored after the call.
- Muting releases the microphone. A reconnect never turns a muted mic back on.
- On LiveKit's free plan the AIs can be in about three calls at once. In any more, people can still talk, and the AIs join when they're free.
- Speech-to-text only runs while someone is talking, which keeps long calls cheap.

## Run it

You need Node 20.9+, [uv](https://docs.astral.sh/uv/) and a free [LiveKit Cloud](https://cloud.livekit.io) project. The AI model (DeepSeek), speech-to-text and voices all run on LiveKit's included credits.

1. Copy `agent/.env.example` to `agent/.env` and fill in the three LiveKit values.
2. Start the AI participants: `cd agent && uv run python -m groupcall.main dev`
3. In a second terminal, start the web app: `cd web && npm install && npm run dev`
4. Open http://localhost:3000 and wear headphones.

No keys yet? Step 3 alone lets you open http://localhost:3000/replay for a sample call.

## Deploy

The two parts run in different places. They only meet through LiveKit, so deploy each on its own.

| Part | Where | Why |
|---|---|---|
| `web/` | Vercel | An ordinary Next.js site |
| `agent/` | LiveKit Cloud | A program that stays running, which Vercel's request-based hosting doesn't suit |

**Web:** import the repo in Vercel and set **Root Directory** to `web`. Add `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` and `CALL_PASSCODE` (any word you choose; people need it to join).

**Agent:** install the [LiveKit CLI](https://docs.livekit.io/reference/developer-tools/livekit-cli/), then run `lk cloud auth` and, from `agent/`, `lk agent create`. After later changes, run `lk agent deploy`. LiveKit fills in its own keys.

Use the same LiveKit project for both. To run the app locally without touching the live one, set `AGENT_NAME=floorkin-dev` in `agent/.env`; otherwise a local agent takes some of the live calls.

## Test

- Fast checks, no keys needed: `cd agent && uv run pytest`
- Every live service once: `cd agent && uv run python -m scripts.check`
- A real call with two scripted callers (start the AI participants first): `cd agent && uv run python -m scripts.call_test`

- Up to five people in real Chrome windows, with speech, reconnects and mic failures (start both parts first): `cd web && npm run e2e`. Add `BASE=https://your-site` to test a deployed copy.

All but the first use a little of your LiveKit credit.
