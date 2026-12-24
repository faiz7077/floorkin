"""A real call with two scripted callers who speak real audio.

Start the agent first, then run from agent/:  uv run python -m scripts.call_test
"""

import asyncio
import json
import os
import time
import uuid

import aiohttp
from dotenv import load_dotenv
from livekit import api, rtc
from livekit.agents import inference

from groupcall.prompts import PERSONAS

RATE = 24000
SCRIPT = [  # (caller, line, seconds to wait afterwards; None waits for the AIs to finish)
    ("Asha", "Hey Ben, did you finish the slides?", 2.5),
    ("Ben", "Almost, I will send them tonight.", 2.5),
    ("Asha", "Nova, what is the capital of Australia?", None),
    ("Asha", "And what about New Zealand?", None),
    ("Ben", "Nova, tell us a long story about a lighthouse.", "talking"),
    ("Asha", "Wait, stop, that is enough.", 4),
    ("Ben", "Nova and Rex, debate tabs versus spaces.", None),
]
began = time.monotonic()
states: dict[str, str] = {}
samples_heard = {"ai": 0}


def show(text: str) -> None:
    print(f"{time.monotonic() - began:6.1f}  {text}", flush=True)


async def caller(name: str, room_name: str) -> tuple[rtc.Room, rtc.AudioSource]:
    token = (
        api.AccessToken().with_identity(f"human-{uuid.uuid4()}").with_name(name)
        .with_grants(api.VideoGrants(room_join=True, room=room_name))
        .with_room_config(api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name=os.getenv("AGENT_NAME") or "floorkin")]))
        .to_jwt()
    )
    room = rtc.Room()
    if name == "Asha":
        room.on("data_received", on_data)
        room.on("track_subscribed", lambda t, _p, who: asyncio.ensure_future(count(t, who)))
    await room.connect(os.environ["LIVEKIT_URL"], token)
    source = rtc.AudioSource(RATE, 1)
    await room.local_participant.publish_track(
        rtc.LocalAudioTrack.create_audio_track("mic", source),
        rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE),
    )
    return room, source


async def count(track: rtc.Track, who: rtc.RemoteParticipant) -> None:
    """Prove that the AIs' voices really reach the callers."""
    if who.identity.startswith("ai-"):
        async for event in rtc.AudioStream.from_track(track=track, sample_rate=RATE, num_channels=1):
            if max(event.frame.data, default=0) > 500:
                samples_heard["ai"] += event.frame.samples_per_channel


def on_data(packet: rtc.DataPacket) -> None:
    e = json.loads(packet.data)
    kind = e.pop("type")
    if kind == "state":
        states[e["agent"]] = e["state"]
    if kind == "snapshot":
        states.update(e["states"])
    if kind == "line":
        show(f"{e['speaker']}: {e['text']}{'  [cut off]' if e['cut'] else ''}")
    elif kind == "decision":
        show(f"    > {e['outcome']} {e['agent'] or ''} ({e['why']})")
    elif kind == "metric":
        show(f"    > {e['name']} took {e['ms']} ms")


async def until(test, seconds: float) -> bool:
    try:
        async with asyncio.timeout(seconds):
            while not test():
                await asyncio.sleep(0.05)
        return True
    except TimeoutError:
        return False


def busy() -> bool:
    return any(s != "listening" for s in states.values())


async def main() -> None:
    load_dotenv()
    room_name = f"test-{uuid.uuid4().hex[:8]}"
    async with aiohttp.ClientSession() as http:
        voices = {n: inference.TTS("cartesia/sonic-3", voice=p.voice, http_session=http)
                  for n, p in zip(("Asha", "Ben"), PERSONAS)}

        async def record(who: str, line: str) -> list[rtc.AudioFrame]:
            async with voices[who].synthesize(line) as stream:
                return [a.frame async for a in stream]

        clips = [await record(who, line) for who, line, _ in SCRIPT]
        calls = dict(zip(("Asha", "Ben"), await asyncio.gather(*(caller(n, room_name) for n in ("Asha", "Ben")))))
        silence = rtc.AudioFrame.create(RATE, 1, RATE // 50)

        async def play(who: str, frames: list[rtc.AudioFrame], quiet: float = 1.0) -> None:
            source = calls[who][1]
            for frame in frames:
                await source.capture_frame(frame)
            for _ in range(int(quiet * 50)):  # a real microphone keeps sending room noise
                await source.capture_frame(silence)

        show("callers joined, waiting for the AIs")
        if not await until(lambda: len(states) == 2, 25):
            show("FAILED: the AIs never joined. Is the agent running?")
        else:
            await asyncio.sleep(1)
            for (who, _, after), frames in zip(SCRIPT, clips):
                await play(who, frames)
                if after == "talking":
                    await until(lambda: "speaking" in states.values(), 8)
                    await asyncio.sleep(2.5)
                elif after is None:
                    await until(busy, 6)
                    quiet_for = 0.0
                    while quiet_for < 1.5 and time.monotonic() - began < 110:
                        await asyncio.sleep(0.1)
                        quiet_for = 0 if busy() else quiet_for + 0.1
                else:
                    await asyncio.sleep(after)
            show(f"AI audio received by a caller: {samples_heard['ai'] / RATE:.1f}s")
        await asyncio.gather(*(room.disconnect() for room, _ in calls.values()))


asyncio.run(main())
