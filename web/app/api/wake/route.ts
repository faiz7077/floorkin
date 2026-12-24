import { AgentDispatchClient, RoomServiceClient, TokenVerifier } from "livekit-server-sdk";

const RUNNING = 1; // LiveKit's JobStatus
const STUCK_AFTER = 8_000; // a free agent takes a request within a second or two

/** Brings the AI participants back to a call they are missing from. */
export async function POST(request: Request) {
  const { LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET } = process.env;
  if (!LIVEKIT_URL || !LIVEKIT_API_KEY || !LIVEKIT_API_SECRET) return Response.json({ error: "Not set up" }, { status: 503 });
  const body = await request.json().catch(() => null);
  // The call token proves that the caller was let into this room.
  const room = await new TokenVerifier(LIVEKIT_API_KEY, LIVEKIT_API_SECRET)
    .verify(String(body?.token ?? "")).then((c) => c.video?.room).catch(() => undefined);
  if (!room) return Response.json({ error: "Rejoin the call and try again." }, { status: 403 });

  try {
    const dispatches = new AgentDispatchClient(LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET);
    const [people, existing] = await Promise.all([
      new RoomServiceClient(LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET).listParticipants(room),
      dispatches.listDispatch(room),
    ]);
    const here = people.some((p) => p.identity.startsWith("ai-"));
    const agent = process.env.AGENT_NAME || "floorkin";
    const ours = existing.filter((d) => d.agentName === agent);
    const fresh = (d: (typeof ours)[number]) => Date.now() - Number((d.state?.createdAt ?? BigInt(0)) / BigInt(1_000_000)) < STUCK_AFTER;
    const coming = ours.some((d) => fresh(d) || d.state?.jobs.some((j) => j.state?.status === RUNNING));
    if (!here && !coming) {
      // A request made while the agent is busy can wait minutes after it is free again. A new one
      // is taken at once, so swap it.
      await Promise.all(ours.map((d) => dispatches.deleteDispatch(d.id, room).catch(() => {})));
      await dispatches.createDispatch(room, agent);
    }
    return Response.json({ status: here ? "here" : "coming" });
  } catch {
    return Response.json({ error: "Couldn't reach LiveKit." }, { status: 502 });
  }
}
