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

## Test

- Fast checks, no keys needed: `cd agent && uv run pytest`
- Every live service once: `cd agent && uv run python -m scripts.check`
- A real call with two scripted callers (start the AI participants first): `cd agent && uv run python -m scripts.call_test`

The last two use a little of your LiveKit credit.
