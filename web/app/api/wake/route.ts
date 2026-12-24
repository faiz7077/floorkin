import { AgentDispatchClient, RoomServiceClient, TokenVerifier } from "livekit-server-sdk";

const PENDING_OR_RUNNING = [0, 1]; // LiveKit's JobStatus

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
    const coming = existing.some((d) => d.state?.jobs.some((j) => PENDING_OR_RUNNING.includes(j.state?.status ?? 0)));
    if (!here && !coming) await dispatches.createDispatch(room, process.env.AGENT_NAME || "floorkin");
    return Response.json({ status: here ? "here" : "coming" });
  } catch {
    return Response.json({ error: "Couldn't reach LiveKit." }, { status: 502 });
  }
}
