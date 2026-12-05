import { createContext, useCallback, useContext, useMemo, useRef, useState } from "react";
import { CheckCircle2, CircleAlert, Info, X } from "lucide-react";
import { errorMessage } from "./api";

const ToastContext = createContext(null);

const ICONS = { success: CheckCircle2, error: CircleAlert, info: Info };
const TONE = { success: "text-ok", error: "text-bad", info: "text-ink-2" };

export function ToastProvider({ children }) {
  const [items, setItems] = useState([]);
  const seq = useRef(0);

  const dismiss = useCallback((id) => setItems((xs) => xs.filter((x) => x.id !== id)), []);
  const push = useCallback(
    (kind, message, opts = {}) => {
      const id = ++seq.current;
      setItems((xs) => [...xs.slice(-4), { id, kind, message, action: opts.action }]);
      setTimeout(() => dismiss(id), opts.duration ?? (kind === "error" ? 9000 : 4500));
    },
    [dismiss],
  );

  const api = useMemo(
    () => ({
      success: (m, o) => push("success", m, o),
      info: (m, o) => push("info", m, o),
      error: (m, o) => push("error", typeof m === "string" ? m : errorMessage(m), o),
    }),
    [push],
  );

  return (
    <ToastContext.Provider value={api}>
      {children}
      <ol className="fixed bottom-4 right-4 z-toast flex w-[22rem] flex-col gap-2" aria-live="polite">
        {items.map((x) => {
          const Icon = ICONS[x.kind];
          return (
            <li
              key={x.id}
              role={x.kind === "error" ? "alert" : "status"}
              className="flex items-start gap-2.5 rounded-panel bg-overlay px-3 py-2.5 shadow-[0_6px_20px_rgb(0_0_0/0.45)]"
            >
              <Icon size={16} className={`mt-0.5 shrink-0 ${TONE[x.kind]}`} aria-hidden />
              <p className="flex-1 text-body">{x.message}</p>
              {x.action && (
                <button className="text-body font-medium text-signal hover:underline" onClick={x.action.onClick}>
                  {x.action.label}
                </button>
              )}
              <button className="text-ink-3 hover:text-ink" onClick={() => dismiss(x.id)} aria-label="Fechar aviso">
                <X size={14} />
              </button>
            </li>
          );
        })}
      </ol>
    </ToastContext.Provider>
  );
}

export const useToast = () => useContext(ToastContext);
