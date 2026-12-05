import { useMemo, useState } from "react";
import { Link, useParams } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { get, patch, post } from "../lib/api";
import { t } from "../lib/i18n";
import { qk, useFindings } from "../lib/queries";
import { useToast } from "../lib/toast";
import { Button, Input, Kbd, PageHeader, Progress, Select, SkeletonRows, cx, useConfirm } from "../components/ui";

const STATUSES = ["pending", "in_progress", "done", "n/a"];
const TONE = { pending: "text-ink-3", in_progress: "text-warn", done: "text-ok", "n/a": "text-ink-3 line-through" };

export function ChecklistPage() {
  const { pid } = useParams();
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const items = useQuery({ queryKey: qk.checklist(pid), queryFn: () => get(`/projects/${pid}/checklist`) });
  const findings = useFindings(pid, {});
  const [q, setQ] = useState("");
  const [hideDone, setHideDone] = useState(false);
  const [open, setOpen] = useState(null);

  const update = async (item, data) => {
    qc.setQueryData(qk.checklist(pid), (xs) => xs.map((x) => (x.id === item.id ? { ...x, ...data } : x)));
    try {
      await patch(`/projects/${pid}/checklist/${item.id}`, data);
      if ("status" in data) qc.invalidateQueries({ queryKey: qk.project(pid), exact: true });
    } catch (e) {
      toast.error(e);
      items.refetch();
    }
  };

  const groups = useMemo(() => {
    const term = q.trim().toLowerCase();
    const g = new Map();
    for (const it of items.data || []) {
      if (hideDone && (it.status === "done" || it.status === "n/a")) continue;
      if (term && !`${it.wstg_id} ${it.title}`.toLowerCase().includes(term)) continue;
      if (!g.has(it.category)) g.set(it.category, []);
      g.get(it.category).push(it);
    }
    return [...g.entries()];
  }, [items.data, q, hideDone]);

  const all = items.data || [];
  const applicable = all.filter((x) => x.status !== "n/a").length;
  const done = all.filter((x) => x.status === "done").length;
  const pct = applicable ? Math.round((100 * done) / applicable) : 0;

  const reset = async () => {
    if (!(await confirm({ title: "Reiniciar checklist", message: "Todos os itens voltam para pendente e as anotações dos itens são apagadas.", confirmLabel: "Reiniciar", danger: true }))) return;
    await post(`/projects/${pid}/checklist/reset`).catch(toast.error);
    qc.invalidateQueries({ queryKey: ["p", pid] });
  };

  return (
    <div className="pb-16">
      <PageHeader title="Checklist" sub={`${done} de ${applicable} itens aplicáveis feitos (${pct}%).`}>
        <Input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar item ou ID" aria-label="Buscar no checklist" className="w-56" />
        <label className="flex items-center gap-2 text-body text-ink-2"><input type="checkbox" className="size-4" checked={hideDone} onChange={(e) => setHideDone(e.target.checked)} /> Esconder concluídos</label>
        <Button variant="ghost" onClick={reset}>Reiniciar</Button>
      </PageHeader>
      <div className="px-6">
        <Progress value={pct} label="Progresso do checklist" />
        <p className="mt-2 text-label text-ink-3">
          Com o foco num item: <Kbd>1</Kbd> pendente, <Kbd>2</Kbd> em andamento, <Kbd>3</Kbd> feito, <Kbd>4</Kbd> não se aplica.
        </p>
      </div>
      {items.isPending && <SkeletonRows />}
      {groups.map(([cat, list]) => {
        const catDone = list.filter((x) => x.status === "done").length;
        return (
          <section key={cat} className="mt-6">
            <h2 className="flex items-baseline gap-3 px-6 pb-2 text-lead">
              {cat}
              <span className="text-label font-normal text-ink-3 tabular">{catDone}/{list.length}</span>
            </h2>
            <ul className="border-t border-rule">
              {list.map((it) => (
                <li key={it.id} className="border-b border-rule">
                  <div
                    tabIndex={0}
                    onKeyDown={(e) => {
                      const n = Number(e.key);
                      if (n >= 1 && n <= 4) {
                        e.preventDefault();
                        update(it, { status: STATUSES[n - 1] });
                      }
                      if (e.key === "Enter") setOpen(open === it.id ? null : it.id);
                    }}
                    className="flex items-center gap-3 px-6 py-1.5 hover:bg-surface focus-visible:outline-offset-[-2px]"
                  >
                    <span className="w-32 shrink-0 font-mono text-label text-ink-3">{it.wstg_id}</span>
                    <button className={cx("min-w-0 flex-1 truncate text-left text-body", it.status === "n/a" && "text-ink-3 line-through")} onClick={() => setOpen(open === it.id ? null : it.id)} aria-expanded={open === it.id}>
                      {it.title}
                    </button>
                    {it.finding_id && <Link to={`/p/${pid}/findings/${it.finding_id}`} className="shrink-0 text-label underline">achado</Link>}
                    <Select value={it.status} onChange={(e) => update(it, { status: e.target.value })} aria-label={`Status de ${it.wstg_id}`} className={cx("h-7 w-36 shrink-0", TONE[it.status])}>
                      {STATUSES.map((s) => <option key={s} value={s}>{t(`checklist.${s}`)}</option>)}
                    </Select>
                  </div>
                  {open === it.id && (
                    <div className="flex flex-wrap gap-3 bg-surface px-6 py-3 pl-[11.75rem]">
                      <textarea
                        defaultValue={it.notes || ""}
                        onBlur={(e) => e.target.value !== (it.notes || "") && update(it, { notes: e.target.value })}
                        rows={2}
                        placeholder="Anotação do item"
                        aria-label="Anotação do item"
                        className="min-w-64 flex-1 rounded-control border border-rule bg-canvas px-2 py-1 text-body focus:border-signal focus:outline-none"
                      />
                      <Select value={it.finding_id || ""} onChange={(e) => update(it, { finding_id: e.target.value || null })} aria-label="Achado vinculado" className="w-72">
                        <option value="">Sem achado vinculado</option>
                        {findings.data?.map((f) => <option key={f.id} value={f.id}>{f.title}</option>)}
                      </Select>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}
