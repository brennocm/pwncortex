import { useEffect, useRef, useState } from "react";
import { ClipboardPaste } from "lucide-react";
import { post } from "../lib/api";
import { METRICS, buildVector, parseVector } from "../lib/cvss";
import { Button, Input, Segmented, SeverityChip, cx } from "./ui";

/**
 * The vector is the editor: each `AV:N` segment is a control. Click opens the
 * options; ↑/↓ on a focused segment steps through values. Score comes from the
 * server (/cvss/score), the same code that scores the report.
 */
export function CvssEditor({ value, onChange }) {
  const parsed = parseVector(value);
  const [version, setVersion] = useState(parsed?.version || "3.1");
  const [values, setValues] = useState(parsed?.values || {});
  const [enabled, setEnabled] = useState(!!parsed);
  const [open, setOpen] = useState(null);
  const [paste, setPaste] = useState(null);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const lastEmitted = useRef(value);
  const strip = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => strip.current && !strip.current.contains(e.target) && setOpen(null);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  useEffect(() => {
    if (value === lastEmitted.current) return;
    lastEmitted.current = value;
    const p = parseVector(value);
    if (p) {
      setVersion(p.version);
      setValues(p.values);
      setEnabled(true);
    } else if (!value) {
      setValues({});
      setEnabled(false);
    }
  }, [value]);

  const vector = buildVector(version, values, parsed?.version === version ? parsed.extra : [], parsed?.version === version ? parsed.prefix : version);

  useEffect(() => {
    if (!vector) {
      setResult(null);
      return undefined;
    }
    let live = true;
    const id = setTimeout(() => {
      post("/cvss/score", { vector })
        .then((r) => live && (setResult(r), setError(null)))
        .catch((e) => live && setError(e.response?.data?.detail || "Vetor inválido."));
    }, 150);
    return () => {
      live = false;
      clearTimeout(id);
    };
  }, [vector]);

  const emit = (v, vals) => {
    const next = buildVector(v, vals);
    if (next !== lastEmitted.current && next) {
      lastEmitted.current = next;
      onChange(next);
    }
  };

  const setMetric = (k, val) => {
    const vals = { ...values, [k]: val };
    setValues(vals);
    emit(version, vals);
  };

  const switchVersion = (v) => {
    if (v === "none") {
      setValues({});
      setEnabled(false);
      lastEmitted.current = null;
      onChange(null);
      return;
    }
    setVersion(v);
    setEnabled(true);
    const keep = Object.fromEntries(METRICS[v].map(([k]) => [k, values[k]]).filter(([, x]) => x));
    setValues(keep);
    emit(v, keep);
  };

  const step = (k, options, dir) => {
    const i = options.findIndex(([x]) => x === values[k]);
    const next = options[(i + dir + options.length) % options.length][0];
    setMetric(k, next);
  };

  const missing = METRICS[version].filter(([k]) => !values[k]).length;
  const isSet = enabled;

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <Segmented
          label="Versão do CVSS"
          value={isSet ? version : "none"}
          onChange={switchVersion}
          options={[
            { value: "3.1", label: "3.1" },
            { value: "4.0", label: "4.0" },
            { value: "none", label: "Sem CVSS" },
          ]}
        />
        <Button size="sm" variant="ghost" icon={ClipboardPaste} onClick={() => setPaste(value || "")}>
          Colar vetor
        </Button>
        <span className="ml-auto flex items-center gap-2">
          {result ? (
            <SeverityChip severity={result.severity} score={result.score} />
          ) : (
            isSet && missing > 0 && <span className="text-label text-ink-3">Falta definir {missing} de {METRICS[version].length}</span>
          )}
        </span>
      </div>

      {paste !== null && (
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            const p = parseVector(paste);
            if (!p) return setError("Formato esperado: CVSS:3.1/AV:N/… ou CVSS:4.0/AV:N/…");
            setVersion(p.version);
            setValues(p.values);
            setEnabled(true);
            lastEmitted.current = paste.trim();
            onChange(paste.trim());
            setPaste(null);
            setError(null);
          }}
        >
          <Input mono autoFocus value={paste} onChange={(e) => setPaste(e.target.value)} aria-label="Vetor CVSS completo" placeholder="CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H" />
          <Button type="submit" variant="primary">Aplicar</Button>
          <Button onClick={() => setPaste(null)}>Cancelar</Button>
        </form>
      )}

      {isSet && (
        <div ref={strip} className="flex flex-wrap items-center gap-y-1 rounded-control border border-rule bg-canvas px-2 py-1.5 font-mono text-[13px]">
          <span className="pr-1 text-ink-3">CVSS:{parsed?.version === version ? parsed.prefix : version}</span>
          {METRICS[version].map(([k, name, options]) => (
            <span key={k} className="relative flex items-center">
              <span className="text-ink-3" aria-hidden>/</span>
              <button
                type="button"
                aria-haspopup="listbox"
                aria-expanded={open === k}
                aria-label={`${name}: ${options.find(([x]) => x === values[k])?.[1] || "não definido"}. Setas para trocar.`}
                onClick={() => setOpen(open === k ? null : k)}
                onKeyDown={(e) => {
                  if (e.key === "ArrowUp" || e.key === "ArrowDown") {
                    e.preventDefault();
                    step(k, options, e.key === "ArrowDown" ? 1 : -1);
                  }
                  if (e.key === "Escape") setOpen(null);
                }}
                className={cx(
                  "rounded-chip px-0.5 transition-colors duration-100 hover:bg-raised",
                  open === k && "bg-raised",
                  values[k] ? "text-ink" : "text-bad",
                )}
              >
                {k}:{values[k] || "?"}
              </button>
              {open === k && (
                <ul
                  role="listbox"
                  aria-label={name}
                  className="absolute left-0 top-full z-modal mt-1 w-60 rounded-control bg-overlay p-1 font-sans shadow-[0_8px_24px_rgb(0_0_0/0.5)]"
                >
                  <li className="px-2 pb-1 pt-0.5 text-label text-ink-3">{name}</li>
                  {options.map(([v, label]) => (
                    <li key={v}>
                      <button
                        role="option"
                        aria-selected={values[k] === v}
                        autoFocus={values[k] === v}
                        onClick={() => {
                          setMetric(k, v);
                          setOpen(null);
                        }}
                        className={cx(
                          "flex w-full items-center gap-2 rounded-chip px-2 py-1 text-left text-body hover:bg-raised",
                          values[k] === v && "text-signal",
                        )}
                      >
                        <span className="w-4 font-mono">{v}</span>
                        {label}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </span>
          ))}
        </div>
      )}
      {error && <p className="text-label text-bad">{error}</p>}
    </div>
  );
}
