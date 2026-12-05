import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Autosave helper: queue(patch) merges pending changes and saves after `delay`.
 * Pending changes are flushed on unmount and the tab warns before closing.
 */
export function useAutosave(save, delay = 1200) {
  const pending = useRef(null);
  const timer = useRef(null);
  const saveRef = useRef(save);
  saveRef.current = save;
  const [state, setState] = useState({ status: "idle", at: null, error: null });

  const flush = useCallback(async () => {
    clearTimeout(timer.current);
    const data = pending.current;
    if (!data) return;
    pending.current = null;
    setState((s) => ({ ...s, status: "saving" }));
    try {
      await saveRef.current(data);
      setState({ status: "saved", at: new Date(), error: null });
    } catch (e) {
      pending.current = { ...data, ...(pending.current || {}) };
      setState({ status: "error", at: null, error: e });
    }
  }, []);

  const queue = useCallback(
    (patch) => {
      pending.current = { ...(pending.current || {}), ...patch };
      setState((s) => ({ ...s, status: "dirty" }));
      clearTimeout(timer.current);
      timer.current = setTimeout(flush, delay);
    },
    [flush, delay],
  );

  useEffect(() => {
    const warn = (e) => {
      if (pending.current) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", warn);
    return () => {
      window.removeEventListener("beforeunload", warn);
      flush();
    };
  }, [flush]);

  return { queue, flush, state };
}
