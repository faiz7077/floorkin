import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Floorkin",
  description: "Group calls with AI participants that know when to speak and when to stay quiet.",
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
