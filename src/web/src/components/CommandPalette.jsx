import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { CornerDownLeft } from "lucide-react";
import { get } from "../lib/api";
import { qk } from "../lib/queries";
import { cx } from "./ui";

const norm = (s) => (s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");

/** Ctrl+K: jump to a screen, search findings/assets/notes of the open project, run an action. */
export function CommandPalette({ open, onClose, pid }) {
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [index, setIndex] = useState(0);
  const dialog = useRef(null);
  const enabled = open && !!pid;

  const findings = useQuery({ queryKey: qk.findings(pid, {}), queryFn: () => get(`/projects/${pid}/findings`), enabled });
  const assets = useQuery({ queryKey: qk.assets(pid), queryFn: () => get(`/projects/${pid}/assets`), enabled });
  const notes = useQuery({ queryKey: qk.notes(pid), queryFn: () => get(`/projects/${pid}/notes`), enabled });
  const projects = useQuery({ queryKey: qk.projects("active"), queryFn: () => get("/projects", { status: "active" }), enabled: open });

  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    if (open && !d.open) {
      setQ("");
      setIndex(0);
      d.showModal();
    }
    if (!open && d.open) d.close();
  }, [open]);

  const items = useMemo(() => {
    const base = pid ? `/p/${pid}` : null;
    const go = (to) => () => navigate(to);
    const list = [];
    if (base) {
      list.push(
        { group: "Ações", label: "Novo achado", run: go(`${base}/findings?new=1`) },
        { group: "Ações", label: "Novo achado a partir de template", run: go(`${base}/findings?new=template`) },
        { group: "Ações", label: "Importar scan", run: go(`${base}?import=1`) },
        { group: "Ações", label: "Gerar relatório em PDF", run: go(`${base}/report?generate=1`) },
        { group: "Ir para", label: "Visão geral", run: go(base) },
        { group: "Ir para", label: "Ativos", hint: "g a", run: go(`${base}/assets`) },
        { group: "Ir para", label: "Achados", hint: "g f", run: go(`${base}/findings`) },
        { group: "Ir para", label: "Triagem", hint: "g t", run: go(`${base}/triage`) },
        { group: "Ir para", label: "Notas", hint: "g n", run: go(`${base}/notes`) },
        { group: "Ir para", label: "Checklist", run: go(`${base}/checklist`) },
        { group: "Ir para", label: "Relatório", hint: "g r", run: go(`${base}/report`) },
      );
    }
    list.push(
      { group: "Ir para", label: "Projetos", hint: "g p", run: go("/") },
      { group: "Ir para", label: "Biblioteca de achados", run: go("/library/findings") },
      { group: "Ir para", label: "Templates de relatório", run: go("/library/report-templates") },
      { group: "Ir para", label: "Configurações", run: go("/settings") },
    );
    for (const p of projects.data || []) {
      if (p.id !== pid) list.push({ group: "Projetos", label: p.name, detail: p.client_name, run: go(`/p/${p.id}`) });
    }
    if (base) {
      for (const f of findings.data || []) {
        list.push({ group: "Achados", label: f.title, detail: f.cve_ids.join(" "), run: go(`${base}/findings/${f.id}`) });
      }
      for (const a of assets.data || []) {
        list.push({ group: "Ativos", label: a.label, detail: a.hostname, mono: true, run: go(`${base}/assets/${a.id}`) });
      }
      for (const n of notes.data || []) list.push({ group: "Notas", label: n.title, run: go(`${base}/notes?id=${n.id}`) });
    }
    return list;
  }, [pid, findings.data, assets.data, notes.data, projects.data, navigate]);

  const filtered = useMemo(() => {
    const term = norm(q.trim());
    if (!term) return items.filter((x) => x.group === "Ações" || x.group === "Ir para");
    return items.filter((x) => norm(`${x.label} ${x.detail || ""}`).includes(term)).slice(0, 60);
  }, [items, q]);

  const run = (item) => {
    onClose();
    item?.run();
  };

  let lastGroup = null;
  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      onMouseDown={(e) => e.target === dialog.current && onClose()}
      aria-label="Paleta de comandos"
      className="mx-auto mt-[12vh] w-[min(38rem,calc(100vw-2rem))] rounded-panel bg-surface p-0 text-ink shadow-[0_16px_48px_rgb(0_0_0/0.6)] backdrop:bg-black/50"
    >
      <input
        autoFocus
        value={q}
        onChange={(e) => {
          setQ(e.target.value);
          setIndex(0);
        }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setIndex((i) => Math.min(i + 1, filtered.length - 1));
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setIndex((i) => Math.max(i - 1, 0));
          } else if (e.key === "Enter") {
            e.preventDefault();
            run(filtered[index]);
          }
        }}
        placeholder={pid ? "Buscar achado, ativo, nota ou ação" : "Buscar projeto ou ação"}
        aria-label="Buscar"
        role="combobox"
        aria-expanded="true"
        aria-controls="palette-list"
        aria-activedescendant={filtered[index] ? `palette-${index}` : undefined}
        className="h-12 w-full border-b border-rule bg-transparent px-4 text-lead text-ink placeholder:text-ink-3 focus:outline-none"
      />
      <ul id="palette-list" role="listbox" className="max-h-[50vh] overflow-y-auto p-1.5">
        {filtered.length === 0 && <li className="px-3 py-6 text-body text-ink-3">Nada encontrado para “{q}”.</li>}
        {filtered.map((item, i) => {
          const header = item.group !== lastGroup ? item.group : null;
          lastGroup = item.group;
          return (
            <li key={`${item.group}-${i}`} role="presentation">
              {header && <p className="px-3 pb-1 pt-2.5 text-label text-ink-3">{header}</p>}
              <div
                id={`palette-${i}`}
                role="option"
                aria-selected={i === index}
                onMouseMove={() => setIndex(i)}
                onClick={() => run(item)}
                className={cx("flex cursor-pointer items-center gap-3 rounded-control px-3 py-1.5", i === index && "bg-raised")}
              >
                <span className={cx("truncate text-body", item.mono && "font-mono")}>{item.label}</span>
                {item.detail && <span className="truncate text-label text-ink-3">{item.detail}</span>}
                <span className="ml-auto shrink-0 text-label text-ink-3">
                  {i === index ? <CornerDownLeft size={13} aria-label="Enter" /> : item.hint}
                </span>
              </div>
            </li>
          );
        })}
      </ul>
    </dialog>
  );
}
