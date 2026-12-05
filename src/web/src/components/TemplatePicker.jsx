import { useMemo, useState } from "react";
import { useFindingTemplates } from "../lib/queries";
import { Button, Input, Modal, SeverityChip, cx } from "./ui";

export function TemplatePicker({ open, onClose, onPick, busy }) {
  const templates = useFindingTemplates();
  const [q, setQ] = useState("");
  const [index, setIndex] = useState(0);
  const shown = useMemo(() => {
    const term = q.trim().toLowerCase();
    return (templates.data || []).filter((x) => !term || `${x.title} ${x.tags.join(" ")} ${x.cwe || ""}`.toLowerCase().includes(term));
  }, [templates.data, q]);
  const current = shown[index];

  return (
    <Modal open={open} onClose={onClose} title="Novo achado a partir de template" width="44rem"
      footer={<><Button onClick={onClose}>Cancelar</Button><Button variant="primary" disabled={!current} loading={busy} onClick={() => onPick(current)}>Usar template</Button></>}
    >
      <Input
        type="search"
        autoFocus
        value={q}
        onChange={(e) => { setQ(e.target.value); setIndex(0); }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setIndex((i) => Math.min(i + 1, shown.length - 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setIndex((i) => Math.max(i - 1, 0)); }
          if (e.key === "Enter" && current) { e.preventDefault(); onPick(current); }
        }}
        placeholder="Buscar por título, tag ou CWE"
        aria-label="Buscar templates"
      />
      <div className="mt-3 grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] gap-4">
        <ul className="flex max-h-[50vh] flex-col overflow-y-auto" role="listbox" aria-label="Templates">
          {shown.length === 0 && <li className="py-4 text-body text-ink-3">Nenhum template encontrado.</li>}
          {shown.map((x, i) => (
            <li key={x.id} role="option" aria-selected={i === index} onMouseMove={() => setIndex(i)} onClick={() => onPick(x)}
              className={cx("flex cursor-pointer items-center gap-2 rounded-control px-2 py-1.5", i === index && "bg-raised")}
            >
              <SeverityChip severity={x.severity} className="shrink-0" />
              <span className="truncate text-body">{x.title}</span>
            </li>
          ))}
        </ul>
        {current && (
          <div className="max-h-[50vh] overflow-y-auto text-body">
            <p className="font-medium">{current.title}</p>
            <p className="mt-1 text-label text-ink-3">{[current.cwe, current.cvss_vector && `CVSS ${current.cvss_score}`].filter(Boolean).join(", ")}</p>
            <p className="mt-2 whitespace-pre-wrap text-ink-2">{(current.summary_md || current.description_md || "").slice(0, 600)}</p>
          </div>
        )}
      </div>
    </Modal>
  );
}
