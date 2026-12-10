import { useCallback, useRef, useState } from "react";

import { gsap, useGSAP, whenMotionAllowed } from "../motion";
import { Icon } from "./Icon";

export type ToastTone = "ok" | "bad" | "info";
export interface Toast {
  id: number;
  tone: ToastTone;
  text: string;
}

/** Short-lived confirmations. Errors stay longer; every toast can be dismissed. */
export function useToasts() {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const next = useRef(1);
  const dismiss = useCallback((id: number) => setToasts((all) => all.filter((t) => t.id !== id)), []);
  const notify = useCallback(
    (text: string, tone: ToastTone = "ok") => {
      const id = next.current++;
      setToasts((all) => [...all.slice(-3), { id, tone, text }]);
      window.setTimeout(() => dismiss(id), tone === "bad" ? 8000 : 4000);
    },
    [dismiss],
  );
  return { toasts, notify, dismiss };
}

export function Toasts({ toasts, onDismiss }: { toasts: Toast[]; onDismiss: (id: number) => void }) {
  const root = useRef<HTMLDivElement>(null);
  const shown = useRef(new Set<number>());

  useGSAP(
    () => {
      const fresh = Array.from(root.current?.children ?? []).filter(
        (el) => !shown.current.has(Number((el as HTMLElement).dataset.id)),
      );
      toasts.forEach((t) => shown.current.add(t.id));
      if (fresh.length === 0) return;
      return whenMotionAllowed(() => {
        gsap.from(fresh, { y: 12, autoAlpha: 0, duration: 0.3, clearProps: "opacity,visibility,transform" });
      });
    },
    { dependencies: [toasts], scope: root },
  );

  return (
    <div className="toasts" ref={root} aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} data-id={t.id} className={`toast toast-${t.tone}`}>
          <Icon name={t.tone === "ok" ? "check" : t.tone === "bad" ? "alert" : "info"} size={15} />
          <span>{t.text}</span>
          <button className="toast-close" onClick={() => onDismiss(t.id)} aria-label="Dismiss notification">
            <Icon name="x" size={13} />
          </button>
        </div>
      ))}
    </div>
  );
}
