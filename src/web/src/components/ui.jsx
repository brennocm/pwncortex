import { cloneElement, createContext, forwardRef, isValidElement, useCallback, useContext, useEffect, useId, useRef, useState } from "react";
import { Loader2, X } from "lucide-react";
import { SEVERITIES, t } from "../lib/i18n";

const cx = (...xs) => xs.filter(Boolean).join(" ");
export { cx };

const BTN = {
  primary: "bg-signal text-signal-ink font-semibold hover:brightness-110 active:brightness-95",
  secondary: "bg-raised text-ink hover:bg-overlay active:bg-raised border border-rule",
  ghost: "text-ink-2 hover:text-ink hover:bg-raised",
  danger: "bg-raised text-bad border border-rule hover:bg-overlay",
};

export const Button = forwardRef(function Button(
  { variant = "secondary", size = "md", loading, icon: Icon, className, children, disabled, ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type="button"
      disabled={disabled || loading}
      className={cx(
        "inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-control transition-[background-color,filter,color] duration-150 ease-out disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" ? "h-7 px-2.5 text-label" : "h-8 px-3 text-body",
        BTN[variant],
        className,
      )}
      {...rest}
    >
      {loading ? <Loader2 size={14} className="animate-spin" aria-hidden /> : Icon && <Icon size={15} aria-hidden />}
      {children}
    </button>
  );
});

export const IconButton = forwardRef(function IconButton({ icon: Icon, label, className, size = 16, ...rest }, ref) {
  return (
    <button
      ref={ref}
      type="button"
      aria-label={label}
      title={label}
      className={cx(
        "inline-grid size-8 place-items-center rounded-control text-ink-2 transition-colors duration-150 hover:bg-raised hover:text-ink disabled:opacity-40",
        className,
      )}
      {...rest}
    >
      <Icon size={size} aria-hidden />
    </button>
  );
});

const FIELD =
  "rounded-control border border-rule bg-canvas px-2.5 text-body text-ink placeholder:text-ink-3 hover:border-rule-strong focus:border-signal focus:outline-none disabled:opacity-60";

/* Full width unless the caller sets a width. */
const width = (className) => (/(^|\s)(w-|min-w-|flex-1)/.test(className || "") ? "" : "w-full");

export const Input = forwardRef(function Input({ className, mono, ...rest }, ref) {
  return <input ref={ref} className={cx(FIELD, width(className), "h-8", mono && "font-mono", className)} {...rest} />;
});

export const Textarea = forwardRef(function Textarea({ className, ...rest }, ref) {
  return <textarea ref={ref} className={cx(FIELD, width(className), "py-1.5 leading-relaxed", className)} {...rest} />;
});

export const Select = forwardRef(function Select({ className, children, ...rest }, ref) {
  return (
    <select ref={ref} className={cx(FIELD, width(className), "h-8 pr-7", className)} {...rest}>
      {children}
    </select>
  );
});

export function Field({ label, hint, error, children, className }) {
  const id = useId();
  const child = typeof children === "function" ? children(id) : children;
  return (
    <div className={cx("flex flex-col gap-1", className)}>
      <label htmlFor={id} className="text-label font-medium text-ink-2">
        {label}
      </label>
      {typeof children === "function" ? child : <FieldId id={id}>{child}</FieldId>}
      {error ? <p className="text-label text-bad">{error}</p> : hint && <p className="text-label text-ink-3">{hint}</p>}
    </div>
  );
}

function FieldId({ id, children }) {
  return isValidElement(children) && !children.props.id ? cloneElement(children, { id }) : children;
}

export function Checkbox({ label, className, ...rest }) {
  return (
    <label className={cx("inline-flex cursor-pointer items-center gap-2 text-body text-ink", className)}>
      <input type="checkbox" className="size-4" {...rest} />
      {label}
    </label>
  );
}

export function SeverityChip({ severity, score, className }) {
  const s = SEVERITIES.includes(severity) ? severity : "info";
  return (
    <span
      className={cx(
        "inline-flex h-5 items-center gap-1 rounded-chip px-1.5 text-label font-semibold",
        s === "medium" ? "text-[#1f1606]" : "text-white",
        className,
      )}
      style={{ background: `var(--sev-${s})` }}
    >
      {t(`severity.${s}`)}
      {score != null && <span className="font-mono font-medium tabular">{Number(score).toFixed(1)}</span>}
    </span>
  );
}

/** Small square swatch + text: used where a full chip is too loud (tables, graph legend). */
export function SeverityDot({ severity, label = true }) {
  const s = severity && severity !== "none" ? severity : null;
  return (
    <span className="inline-flex items-center gap-1.5 text-body">
      <span
        className="inline-block size-2.5 rounded-[2px]"
        style={{ background: s ? `var(--sev-${s})` : "transparent", border: s ? "none" : "1px solid var(--rule-strong)" }}
        aria-hidden
      />
      {label && <span className={s ? "text-ink" : "text-ink-3"}>{t(`severity.${s || "none"}`)}</span>}
    </span>
  );
}

const STATUS_TONE = {
  ready: "text-ok",
  done: "text-ok",
  fixed: "text-ok",
  verified: "text-ok",
  accepted: "text-ok",
  in_review: "text-warn",
  in_progress: "text-warn",
  running: "text-warn",
  failed: "text-bad",
};

export function StatusText({ group, value, className }) {
  return <span className={cx("text-body", STATUS_TONE[value] || "text-ink-2", className)}>{t(`${group}.${value}`)}</span>;
}

export function Skeleton({ className }) {
  return <div className={cx("animate-pulse rounded-control bg-raised", className)} aria-hidden />;
}

export function SkeletonRows({ rows = 6 }) {
  return (
    <div className="flex flex-col gap-2 p-4" aria-busy="true" aria-label="Carregando">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-7" />
      ))}
    </div>
  );
}

export function EmptyState({ title, children, action }) {
  return (
    <div className="flex flex-col items-start gap-2 px-6 py-10">
      <p className="text-lead font-medium text-ink">{title}</p>
      {children && <div className="max-w-[60ch] text-body text-ink-2">{children}</div>}
      {action && <div className="mt-2 flex gap-2">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, onRetry }) {
  return (
    <EmptyState
      title="Não foi possível carregar"
      action={onRetry && <Button onClick={onRetry}>Tentar de novo</Button>}
    >
      {error?.response?.data?.detail || error?.message || "Erro desconhecido."}
    </EmptyState>
  );
}

export function Kbd({ children }) {
  return (
    <kbd className="rounded-chip border border-rule bg-canvas px-1 font-sans text-label text-ink-2">{children}</kbd>
  );
}

/** Native <dialog> modal: focus trap, Esc and backdrop come from the platform. */
export function Modal({ open, onClose, title, children, footer, width = "32rem" }) {
  const ref = useRef(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      onClose={onClose}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onMouseDown={(e) => e.target === ref.current && onClose()}
      className="m-auto max-h-[85vh] rounded-panel bg-surface p-0 text-ink shadow-[0_12px_40px_rgb(0_0_0/0.55)] backdrop:bg-black/60"
      style={{ width: `min(${width}, calc(100vw - 2rem))` }}
    >
      {open && (
        <div className="flex max-h-[85vh] flex-col">
          <header className="flex items-center justify-between gap-4 px-5 pb-2 pt-4">
            <h2 className="text-lead">{title}</h2>
            <IconButton icon={X} label="Fechar" onClick={onClose} />
          </header>
          <div className="overflow-y-auto px-5 pb-4">{children}</div>
          {footer && <footer className="flex justify-end gap-2 border-t border-rule px-5 py-3">{footer}</footer>}
        </div>
      )}
    </dialog>
  );
}

const ConfirmContext = createContext(null);

export function ConfirmProvider({ children }) {
  const [state, setState] = useState(null);
  const confirm = useCallback(
    (opts) => new Promise((resolve) => setState({ ...opts, resolve })),
    [],
  );
  const close = (v) => {
    state?.resolve(v);
    setState(null);
  };
  return (
    <ConfirmContext.Provider value={confirm}>
      {children}
      <Modal
        open={!!state}
        onClose={() => close(false)}
        title={state?.title}
        width="26rem"
        footer={
          <>
            <Button onClick={() => close(false)}>Cancelar</Button>
            <Button variant={state?.danger ? "danger" : "primary"} onClick={() => close(true)} autoFocus>
              {state?.confirmLabel || "Confirmar"}
            </Button>
          </>
        }
      >
        <p className="text-body text-ink-2">{state?.message}</p>
      </Modal>
    </ConfirmContext.Provider>
  );
}

export const useConfirm = () => useContext(ConfirmContext);

export function Tabs({ tabs, value, onChange, className }) {
  return (
    <div role="tablist" className={cx("flex gap-1 overflow-x-auto border-b border-rule", className)}>
      {tabs.map((tab) => (
        <button
          key={tab.value}
          role="tab"
          aria-selected={value === tab.value}
          onClick={() => onChange(tab.value)}
          className={cx(
            "-mb-px shrink-0 whitespace-nowrap border-b px-3 py-2 text-body transition-colors duration-150",
            value === tab.value ? "border-signal text-ink" : "border-transparent text-ink-2 hover:text-ink",
          )}
        >
          {tab.label}
          {tab.count != null && <span className="ml-1.5 text-ink-3 tabular">{tab.count}</span>}
        </button>
      ))}
    </div>
  );
}

/** Segmented control for 2–4 short options. */
export function Segmented({ options, value, onChange, label }) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-control border border-rule p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          className={cx(
            "inline-flex h-7 items-center gap-1.5 rounded-[3px] px-2.5 text-body transition-colors duration-150",
            value === o.value ? "bg-raised text-ink" : "text-ink-2 hover:text-ink",
          )}
        >
          {o.icon && <o.icon size={14} aria-hidden />}
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Progress({ value, className, label }) {
  return (
    <div
      role="progressbar"
      aria-valuenow={value}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-label={label}
      className={cx("h-1.5 overflow-hidden rounded-full bg-raised", className)}
    >
      <div className="h-full bg-signal transition-[width] duration-200 ease-out" style={{ width: `${value}%` }} />
    </div>
  );
}

export function PageHeader({ title, children, sub }) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-3 px-6 pb-4 pt-5">
      <div className="min-w-0">
        <h1 className="truncate text-title">{title}</h1>
        {sub && <p className="mt-0.5 text-body text-ink-2">{sub}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </header>
  );
}

export function SaveIndicator({ state }) {
  const text = {
    idle: "",
    dirty: "Alterações não salvas",
    saving: "Salvando…",
    saved: state.at ? `Salvo às ${state.at.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}` : "Salvo",
    error: "Falha ao salvar. Tentaremos de novo na próxima edição.",
  }[state.status];
  return (
    <span className={cx("text-label", state.status === "error" ? "text-bad" : "text-ink-3")} aria-live="polite">
      {text}
    </span>
  );
}
