import { Call } from "@/components/Call";

export default async function RoomPage({ params }: { params: Promise<{ room: string }> }) {
  return <Call room={(await params).room} />;
}
