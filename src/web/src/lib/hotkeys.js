import { useEffect, useRef } from "react";

const typing = (el) =>
  el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable);

/**
 * bindings: { "mod+k": fn, "n": fn, "g f": fn }. Single keys and sequences are
 * ignored while typing in a field; "mod+" combos always fire.
 */
export function useHotkeys(bindings) {
  const prefix = useRef(null);
  const ref = useRef(bindings);
  ref.current = bindings;
  useEffect(() => {
    const onKey = (e) => {
      const bindings = ref.current;
      const mod = e.ctrlKey || e.metaKey;
      const key = e.key.toLowerCase();
      if (mod) {
        const fn = bindings[`mod+${key}`];
        if (fn) {
          e.preventDefault();
          fn(e);
        }
        return;
      }
      if (e.altKey || typing(document.activeElement)) return;
      if (prefix.current) {
        const fn = bindings[`${prefix.current} ${key}`];
        prefix.current = null;
        if (fn) {
          e.preventDefault();
          fn(e);
        }
        return;
      }
      if (Object.keys(bindings).some((b) => b.startsWith(`${key} `))) {
        prefix.current = key;
        setTimeout(() => (prefix.current = null), 1200);
        return;
      }
      const fn = bindings[key];
      if (fn) {
        e.preventDefault();
        fn(e);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}
