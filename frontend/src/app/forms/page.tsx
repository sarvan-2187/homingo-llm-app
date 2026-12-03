import type { Metadata } from "next";
import FormsManager from "@/components/FormsManager";

export const metadata: Metadata = { title: "Forms · Bolo" };

export default function FormsPage() {
  return <FormsManager />;
}
