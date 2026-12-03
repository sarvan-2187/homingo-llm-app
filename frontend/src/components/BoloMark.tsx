import { useId } from "react";

// The Bolo icon: a speech bubble with voice bars on a teal tile. Source: docs/images/logo/bolo-mark.svg
export function BoloMark({ size = 28, className = "" }: { size?: number; className?: string }) {
  const id = useId();
  return (
    <svg width={size} height={size} viewBox="0 0 512 512" className={className} aria-hidden="true">
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#14b8a6" />
          <stop offset="1" stopColor="#0f766e" />
        </linearGradient>
      </defs>
      <rect width="512" height="512" rx="112" fill={`url(#${id})`} />
      <path d="M136 128h240a48 48 0 0 1 48 48v136a48 48 0 0 1-48 48H232l-72 56v-56h-24a48 48 0 0 1-48-48V176a48 48 0 0 1 48-48z" fill="#fff" />
      <g fill="#0f766e">
        <rect x="166" y="220" width="28" height="56" rx="14" />
        <rect x="216" y="188" width="28" height="120" rx="14" />
        <rect x="266" y="204" width="28" height="88" rx="14" />
      </g>
      <circle cx="340" cy="248" r="20" fill="#fb923c" />
    </svg>
  );
}
