"""Entry point: joins each LiveKit room and wires ears, brain and mouths together."""

import asyncio
import json
import logging
import os

import openai.lib.streaming.chat  # noqa: F401  loaded early, or it stalls the first call
from dotenv import load_dotenv
from livekit import api, rtc
from livekit.agents import AgentServer, AutoSubscribe, JobContext, cli, inference

from .brain import Brain
from .conductor import Conductor
from .ears import listen
from .mouth import Mouth
from .prompts import PERSONAS, Persona

load_dotenv()
log = logging.getLogger("groupcall")
TOPIC = "groupcall"
# With a name, the agent joins only rooms that ask for it (see web/app/api/token), not every
# room in the LiveKit project. Use another name locally to keep test calls off the live agent.
AGENT_NAME = os.getenv("AGENT_NAME") or "floorkin"
EMPTY_ROOM_SECONDS = 20
IDLE_SECONDS = 15 * 60  # leave a call where nobody has spoken for this long
server = AgentServer()


def is_human(p: rtc.RemoteParticipant) -> bool:
    return p.identity.startswith("human-")


async def connect_mouth(persona: Persona, room_name: str, tts: inference.TTS) -> tuple[rtc.Room, Mouth]:
    """Each AI gets its own connection, so it shows up as a real participant."""
    token = (
        api.AccessToken()
        .with_identity(f"ai-{persona.name.lower()}")
        .with_name(persona.name)
        .with_grants(api.VideoGrants(room_join=True, room=room_name, can_subscribe=False))
        .to_jwt()
    )
    room = rtc.Room()
    await room.connect(os.environ["LIVEKIT_URL"], token, rtc.RoomOptions(auto_subscribe=False))
    source = rtc.AudioSource(tts.sample_rate, tts.num_channels, queue_size_ms=200)
    track = rtc.LocalAudioTrack.create_audio_track("voice", source)
    await room.local_participant.publish_track(
        track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
    )
    return room, Mouth(tts, source, persona.voice)


@server.rtc_session(agent_name=AGENT_NAME)
async def entrypoint(ctx: JobContext) -> None:
    background: set[asyncio.Task] = set()

    def spawn(coro) -> asyncio.Task:
        task = asyncio.create_task(coro)
        background.add(task)
        task.add_done_callback(finished)
        return task

    def finished(task: asyncio.Task) -> None:
        background.discard(task)
        if not task.cancelled() and task.exception():
            log.error("background task failed", exc_info=task.exception())

    outbox: asyncio.Queue[dict] = asyncio.Queue()

    async def send() -> None:  # one sender keeps events in order
        while True:
            event = await outbox.get()
            try:
                await ctx.room.local_participant.publish_data(json.dumps(event), topic=TOPIC)
            except Exception as e:
                log.warning("could not send event: %r", e)

    await ctx.connect(auto_subscribe=AutoSubscribe.AUDIO_ONLY)
    if any(p.identity.startswith("ai-") for p in ctx.room.remote_participants.values()):
        log.warning("the AI participants are already here")
        ctx.shutdown("already running")
        return
    # One voice connection for both AIs: they never speak at once, and LiveKit limits how many a
    # project may hold (5 on the free plan).
    tts = inference.TTS("cartesia/sonic-3", voice=PERSONAS[0].voice)
    tts.prewarm()
    connected = await asyncio.gather(*(connect_mouth(p, ctx.room.name, tts) for p in PERSONAS))
    mouths = {p.name: mouth for p, (_, mouth) in zip(PERSONAS, connected)}
    conductor = Conductor([p.name for p in PERSONAS], Brain(PERSONAS), mouths, outbox.put_nowait)

    vad = inference.VAD(min_silence_duration=0.3)
    names = conductor.names

    def open_stt():
        # Knowing the names stops "Nova and Rex" being heard as "Notheran regs". The 100 ms pause
        # keeps "Nova, what is..." in one piece; the default of 25 ms cuts it after the name.
        hints = {"keyterm": [*mouths, *names.values()], "endpointing": 100}
        language = os.getenv("STT_LANGUAGE", "multi")
        return inference.STT("deepgram/nova-3", language=language, extra_kwargs=hints).stream()

    ears: dict[str, asyncio.Task] = {}  # track sid -> listener

    def add(p: rtc.RemoteParticipant) -> None:
        if not is_human(p) or p.identity in names:
            return
        # First names, because that is what people say out loud. Keep them unique.
        base = (p.name or "Guest").split()[0]
        taken = {n.lower() for n in names.values()} | {n.lower() for n in mouths}
        name, i = base, 2
        while name.lower() in taken:
            name, i = f"{base} {i}", i + 1
        names[p.identity] = name
        conductor.join(name)

    def subscribed(track, publication, p: rtc.RemoteParticipant) -> None:
        if is_human(p) and track.kind == rtc.TrackKind.KIND_AUDIO and track.sid not in ears:
            add(p)
            ears[track.sid] = spawn(listen(track, names[p.identity], conductor, vad, open_stt))

    def unsubscribed(track, publication, p) -> None:
        if task := ears.pop(track.sid, None):
            task.cancel()

    async def close_if_empty() -> None:
        await asyncio.sleep(EMPTY_ROOM_SECONDS)
        if not names:
            # Closing the room means the next person to open the link gets fresh AIs too.
            await ctx.delete_room()
            ctx.shutdown("everyone left")

    async def leave_if_idle() -> None:
        while conductor.clock() - conductor.last_heard < IDLE_SECONDS:
            await asyncio.sleep(10)
        outbox.put_nowait({"type": "asleep"})
        await asyncio.sleep(1)  # let the message out
        ctx.shutdown("nobody is talking")

    def left(p: rtc.RemoteParticipant) -> None:
        if name := names.pop(p.identity, None):
            conductor.leave(name)
        if not names:
            spawn(close_if_empty())

    def data(packet: rtc.DataPacket) -> None:
        if packet.topic != TOPIC or not packet.participant or not is_human(packet.participant):
            return
        try:
            message = json.loads(packet.data)
        except ValueError:
            return
        name = names.get(packet.participant.identity)
        match message:
            case {"type": "mute_ai", "muted": bool(muted)}:
                conductor.set_muted(muted)
            case {"type": "say", "text": str(text)} if name:
                conductor.typed(name, text)
            case {"type": "notes"}:
                conductor.write_notes()
            case {"type": "hello"}:  # a page that just opened or reconnected
                conductor.snapshot()

    ctx.room.on("participant_connected", add)
    ctx.room.on("participant_disconnected", left)
    ctx.room.on("track_subscribed", subscribed)
    ctx.room.on("track_unsubscribed", unsubscribed)
    ctx.room.on("data_received", data)
    for p in ctx.room.remote_participants.values():
        add(p)
        for publication in p.track_publications.values():
            if publication.track:
                subscribed(publication.track, publication, p)

    async def cleanup() -> None:
        for task in list(background):
            task.cancel()
        await conductor.aclose()
        await asyncio.gather(tts.aclose(), *(room.disconnect() for room, _ in connected))

    ctx.add_shutdown_callback(cleanup)
    spawn(send())
    spawn(conductor.run())
    spawn(leave_if_idle())
    if not names:  # everyone left while the AIs were on their way
        spawn(close_if_empty())


if __name__ == "__main__":
    cli.run_app(server)
