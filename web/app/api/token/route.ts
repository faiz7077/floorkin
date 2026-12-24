import { AccessToken, RoomAgentDispatch, RoomConfiguration, TrackSource } from "livekit-server-sdk";

export async function POST(request: Request) {
  const { LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET, CALL_PASSCODE } = process.env;
  if (!LIVEKIT_URL || !LIVEKIT_API_KEY || !LIVEKIT_API_SECRET) {
    return Response.json(
      { error: "LiveKit isn't set up yet. Locally, add the three LIVEKIT values to agent/.env and restart. When deployed, add them in your host's environment settings and redeploy." },
      { status: 503 },
    );
  }
  const body = await request.json().catch(() => null);
  const room = typeof body?.room === "string" ? body.room : "";
  const name = typeof body?.name === "string" ? body.name.trim().slice(0, 40) : "";
  if (!/^[a-z0-9-]{3,40}$/.test(room) || !name) {
    return Response.json({ error: "Enter your name to join." }, { status: 400 });
  }
  if (CALL_PASSCODE && body?.passcode !== CALL_PASSCODE) {
    return Response.json({ error: "That passcode isn't right. Ask the person who invited you." }, { status: 403 });
  }
  // The server picks the identity, so nobody can pose as an AI ("ai-...").
  const token = new AccessToken(LIVEKIT_API_KEY, LIVEKIT_API_SECRET, {
    identity: `human-${crypto.randomUUID()}`,
    name,
    ttl: "2h",
  });
  token.addGrant({
    roomJoin: true, room, canSubscribe: true, canPublish: true, canPublishData: true,
    canPublishSources: [TrackSource.MICROPHONE],
  });
  // Ask for the AI participants when this room is created. Matches AGENT_NAME in agent/groupcall/main.py.
  token.roomConfig = new RoomConfiguration({ agents: [new RoomAgentDispatch({ agentName: "floorkin" })] });
  return Response.json({ url: LIVEKIT_URL, token: await token.toJwt() });
}
