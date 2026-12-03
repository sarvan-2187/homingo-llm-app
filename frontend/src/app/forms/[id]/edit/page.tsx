import type { Metadata } from "next";
import { Suspense } from "react";
import FormEditor from "@/components/FormEditor";

export const metadata: Metadata = { title: "Edit form · Bolo" };

export default function EditFormPage() {
  return (
    <Suspense>
      <FormEditor />
    </Suspense>
  );
}
