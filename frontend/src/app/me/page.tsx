import type { Metadata } from "next";
import { Nav } from "@/components/Site";
import SkyBackdrop from "@/components/SkyBackdrop";
import MyApplications from "./MyApplications";

export const metadata: Metadata = { title: "My applications · Bolo" };

export default function MePage() {
  return (
    <main className="landing relative isolate flex min-h-screen flex-col">
      <SkyBackdrop />
      <Nav />
      <MyApplications />
    </main>
  );
}
