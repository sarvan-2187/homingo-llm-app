"use client";

import Link from "next/link";
import { LayoutDashboard, LogIn, UserRound } from "lucide-react";
import { isStaff, useSession } from "@/lib/auth";

/** Right side of the public nav: sign in, or a way back to your own page. */
export default function NavAccount({ light = true }: { light?: boolean }) {
  const s = useSession();
  const pill = `inline-flex items-center gap-2 rounded-full px-4 py-2 font-semibold shadow-sm ${
    light ? "bg-white text-stone-900 hover:bg-stone-100" : "bg-stone-900 text-white hover:bg-stone-700"
  }`;
  if (isStaff(s))
    return (
      <Link href="/dashboard" className={pill}>
        <LayoutDashboard size={16} /> {s?.org_name ?? "Dashboard"}
      </Link>
    );
  if (s?.kind === "applicant")
    return (
      <Link href="/me" className={pill}>
        <UserRound size={16} /> My applications
      </Link>
    );
  return (
    <Link href="/login" className={pill}>
      <LogIn size={16} /> Sign in
    </Link>
  );
}
