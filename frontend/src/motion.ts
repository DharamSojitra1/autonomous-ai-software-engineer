import { useGSAP } from "@gsap/react";
import gsap from "gsap";

gsap.registerPlugin(useGSAP);
gsap.defaults({ ease: "power2.out", duration: 0.4 });

export { gsap, useGSAP };

/**
 * Runs `setup` only when the user has not asked for reduced motion. The returned
 * matchMedia is reverted with the surrounding useGSAP context. Animations only ever
 * animate *from* an offset, so the rendered (React) state is always the final state:
 * skipping or interrupting an animation leaves the UI correct.
 */
export function whenMotionAllowed(setup: () => void, scope?: Element | null) {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
  const mm = gsap.matchMedia(scope ?? undefined);
  mm.add("(prefers-reduced-motion: no-preference)", setup);
  return () => mm.revert();
}
