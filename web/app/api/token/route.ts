import { AccessToken, RoomAgentDispatch, RoomConfiguration, RoomServiceClient, TrackSource } from "livekit-server-sdk";

// 5 people, plus Nova, Rex and the connection that runs them. Five is also the free plan's limit
// for people being transcribed at once.
const MAX_PEOPLE = 5;
const MAX_PARTICIPANTS = MAX_PEOPLE + 3;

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
  const people = await new RoomServiceClient(LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET)
    .listParticipants(room).catch(() => []); // a room nobody has opened yet isn't found
  if (people.filter((p) => p.identity.startsWith("human-")).length >= MAX_PEOPLE) {
    return Response.json({ error: `This call is full. Up to ${MAX_PEOPLE} people can join.` }, { status: 409 });
  }
  // The server picks the identity, so nobody can pose as an AI ("ai-...").
  const token = new AccessToken(LIVEKIT_API_KEY, LIVEKIT_API_SECRET, {
    identity: `human-${crypto.randomUUID()}`,
    name,
    ttl: "6h",
  });
  token.addGrant({
    roomJoin: true, room, canSubscribe: true, canPublish: true, canPublishData: true,
    canPublishSources: [TrackSource.MICROPHONE],
  });
  // Ask for the AI participants when this room is created. Matches AGENT_NAME in agent/groupcall/main.py.
  token.roomConfig = new RoomConfiguration({ maxParticipants: MAX_PARTICIPANTS, agents: [new RoomAgentDispatch({ agentName: process.env.AGENT_NAME || "floorkin" })] });
  return Response.json({ url: LIVEKIT_URL, token: await token.toJwt() });
}
