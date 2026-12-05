import { useEffect, useRef, useState } from "react";
import { get } from "./api";

/** Poll a job until it finishes. Calls onDone/onFail once. */
export function useJob(jobId, { onDone, onFail, interval = 900 } = {}) {
  const [job, setJob] = useState(null);
  const cbs = useRef({ onDone, onFail });
  cbs.current = { onDone, onFail };

  useEffect(() => {
    if (!jobId) {
      setJob(null);
      return undefined;
    }
    let stop = false;
    let timer;
    const tick = async () => {
      try {
        const j = await get(`/jobs/${jobId}`);
        if (stop) return;
        setJob(j);
        if (j.status === "done") return cbs.current.onDone?.(j);
        if (j.status === "failed") return cbs.current.onFail?.(j);
      } catch (e) {
        if (!stop) cbs.current.onFail?.({ error: "Não foi possível acompanhar a tarefa.", cause: e });
        return;
      }
      timer = setTimeout(tick, interval);
    };
    tick();
    return () => {
      stop = true;
      clearTimeout(timer);
    };
  }, [jobId, interval]);

  return job;
}
