import type { Metadata } from "next";
import { Suspense } from "react";
import PaperEntry from "@/components/PaperEntry";

export const metadata: Metadata = { title: "Enter a paper form · Bolo" };

export default function PaperEntryPage() {
  return (
    <Suspense>
      <PaperEntry />
    </Suspense>
  );
}
