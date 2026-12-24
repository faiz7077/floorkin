# Floorkin

Group calls with AI participants that know when to speak, when to stay quiet, and when to stop.

One conductor hears every person on a separate audio track, keeps one shared transcript, and decides which AI may speak. The AIs never decide for themselves, so they can't talk over each other or loop.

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

Use the same LiveKit project for both, and don't leave a local agent running, or it will take some of the calls.

## Test

- Fast checks, no keys needed: `cd agent && uv run pytest`
- Every live service once: `cd agent && uv run python -m scripts.check`
- A real call with two scripted callers (start the AI participants first): `cd agent && uv run python -m scripts.call_test`

The last two use a little of your LiveKit credit.
