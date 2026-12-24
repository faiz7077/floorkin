import { Call } from "@/components/Call";

// Read the passcode setting on each visit, not once at build time.
export const dynamic = "force-dynamic";

export default async function RoomPage({ params }: { params: Promise<{ room: string }> }) {
  return <Call room={(await params).room} needsPasscode={!!process.env.CALL_PASSCODE} />;
}
