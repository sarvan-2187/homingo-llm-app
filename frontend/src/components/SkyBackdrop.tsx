"use client";

import { useEffect } from "react";

// Fixed positions (not random) so server and browser render the same stars.
const STARS = Array.from({ length: 70 }, (_, i) => ({
  left: `${(i * 37.7) % 100}%`,
  top: `${(i * 23.3 + (i % 7) * 9) % 72}%`,
  big: i % 9 === 0,
  twinkle: i % 4 === 0,
  delay: `${(i % 6) * 0.5}s`,
}));

/** Sky behind the landing page: morning at the top, dusk in the middle, night at the bottom.
 * Scroll sets one CSS variable (--sky, 0..1) per animation frame; CSS does the rest. */
export default function SkyBackdrop() {
  useEffect(() => {
    let frame = 0;
    const update = () => {
      frame = 0;
      const max = document.documentElement.scrollHeight - window.innerHeight;
      const p = max > 0 ? Math.min(1, Math.max(0, window.scrollY / max)) : 0;
      document.documentElement.style.setProperty("--sky", p.toFixed(4));
    };
    const onScroll = () => {
      if (!frame) frame = requestAnimationFrame(update);
    };
    update();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
      cancelAnimationFrame(frame);
      document.documentElement.style.removeProperty("--sky");
    };
  }, []);

  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
      <div className="sky-layer sky-day" />
      <div className="sky-layer sky-dusk" />
      <div className="sky-layer sky-night" />
      <div className="sky-layer sky-stars">
        {STARS.map((s, i) => (
          <span
            key={i}
            className={`sky-star ${s.twinkle ? "twinkle" : ""}`}
            style={{ left: s.left, top: s.top, width: s.big ? 3 : 2, height: s.big ? 3 : 2, animationDelay: s.delay }}
          />
        ))}
      </div>
      <div className="sky-sun" />
      <div className="sky-moon" />
      <div className="sky-cloud left-[8%] top-[38%] w-40" />
      <div className="sky-cloud right-[22%] top-[60%] w-56" style={{ animationDelay: "-5s" }} />
      <div className="sky-cloud left-[34%] top-[82%] w-48" style={{ animationDelay: "-9s" }} />
      <div className="sky-layer sky-dither" />
    </div>
  );
}
