import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { BookMarked, GripVertical, Plus } from "lucide-react";
import { post } from "../lib/api";
import { REMEDIATIONS, SEVERITIES, WORKFLOWS, t } from "../lib/i18n";
import { useHotkeys } from "../lib/hotkeys";
import { useFindings } from "../lib/queries";
import { useToast } from "../lib/toast";
import { TemplatePicker } from "../components/TemplatePicker";
import { FindingEditor } from "./FindingEditor";
import {
  Button, EmptyState, ErrorState, Field, Input, Kbd, Modal, PageHeader, Select, SeverityChip, SkeletonRows,
  StatusText, cx, useConfirm,
} from "../components/ui";

function NewFindingModal({ pid, open, onClose, assetId }) {
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const [title, setTitle] = useState("");
  const create = useMutation({
    mutationFn: () => post(`/projects/${pid}/findings`, { title, assets: assetId ? [{ node_id: Number(assetId) }] : [] }),
    onSuccess: (f) => {
      qc.invalidateQueries({ queryKey: ["p", pid] });
      onClose();
      navigate(`/p/${pid}/findings/${f.id}`);
    },
    onError: (e) => toast.error(e),
  });
  return (
    <Modal open={open} onClose={onClose} title="Novo achado" footer={<><Button onClick={onClose}>Cancelar</Button><Button variant="primary" type="submit" form="new-finding" loading={create.isPending} disabled={!title.trim()}>Criar achado</Button></>}>
      <form id="new-finding" onSubmit={(e) => { e.preventDefault(); if (title.trim()) create.mutate(); }}>
        <Field label="Título" hint="O resto você preenche no editor, que salva sozinho.">
          <Input autoFocus value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Ex.: Assinatura SMB não exigida" />
        </Field>
      </form>
    </Modal>
  );
}

function FindingRow({ f, pid, active, selected, onSelect, draggable, dragProps, compact }) {
  return (
    <li
      {...(draggable ? dragProps : {})}
      className={cx("group flex items-center gap-2 border-b border-rule pr-3", active ? "bg-raised" : "hover:bg-surface", selected && "bg-signal-soft/25")}
    >
      <span className={cx("grid w-5 place-items-center text-ink-3", draggable ? "cursor-grab opacity-0 group-hover:opacity-100" : "invisible")} aria-hidden>
        <GripVertical size={14} />
      </span>
      <input type="checkbox" className="size-4 shrink-0" checked={selected} onChange={onSelect} aria-label={`Selecionar ${f.title}`} />
      <Link
        to={`/p/${pid}/findings/${f.id}`}
        data-finding-link
        className="flex min-w-0 flex-1 items-center gap-3 py-2 pl-1 focus-visible:outline-offset-[-2px]"
      >
        <SeverityChip severity={f.severity} score={compact ? undefined : f.cvss_score} className="shrink-0" />
        <span className="min-w-0 flex-1">
          <span className="block truncate">{f.title}</span>
          {compact && (
            <span className="block truncate text-label text-ink-3">
              {t(`workflow.${f.workflow_status}`)}, {f.assets.length} ativo(s)
            </span>
          )}
        </span>
        {!compact && (
          <>
            {f.kev && <span className="shrink-0 rounded-chip border border-bad px-1 text-label text-bad" title="Na lista CISA KEV: explorada ativamente">KEV</span>}
            <span className="w-20 shrink-0 text-right text-ink-2 tabular">{f.assets.length} ativo(s)</span>
            <span className="w-16 shrink-0 text-right text-ink-2 tabular" title="Evidências">{f.evidence_count} ev.</span>
            <StatusText group="workflow" value={f.workflow_status} className="w-24 shrink-0" />
            <StatusText group="remediation" value={f.remediation_status} className="w-28 shrink-0" />
          </>
        )}
      </Link>
    </li>
  );
}

export function FindingsPage() {
  const { pid, findingId } = useParams();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const search = useRef(null);
  const [filters, setFilters] = useState({ severity: "", workflow_status: "", remediation_status: "", q: "" });
  const [selected, setSelected] = useState(() => new Set());
  const [dragging, setDragging] = useState(null);
  const [order, setOrder] = useState(null);
  const apiFilters = useMemo(() => Object.fromEntries(Object.entries(filters).filter(([, v]) => v)), [filters]);
  const findings = useFindings(pid, apiFilters);
  const filtered = Object.keys(apiFilters).length > 0;
  const list = useMemo(() => {
    if (!order || !findings.data) return findings.data || [];
    const by = Object.fromEntries(findings.data.map((f) => [f.id, f]));
    return order.map((id) => by[id]).filter(Boolean);
  }, [findings.data, order]);

  const newMode = params.get("new");
  const closeNew = () => {
    params.delete("new");
    params.delete("asset");
    setParams(params, { replace: true });
  };
  const openNew = (mode) => {
    params.set("new", mode);
    setParams(params);
  };

  useHotkeys({ n: () => openNew("1"), "/": () => search.current?.focus() });

  useEffect(() => setOrder(null), [findings.data]);

  const fromTemplate = useMutation({
    mutationFn: ({ tpl, asset }) => {
      return post(`/projects/${pid}/findings/from-template`, { template_id: tpl.id, assets: asset ? [{ node_id: Number(asset) }] : [] });
    },
    onSuccess: (f) => {
      qc.invalidateQueries({ queryKey: ["p", pid] });
      navigate(`/p/${pid}/findings/${f.id}`);
    },
    onError: (e) => toast.error(e),
  });

  const bulk = async (body, label) => {
    const ids = [...selected];
    if (body.delete && !(await confirm({ title: `Apagar ${ids.length} achado(s)`, message: "Evidências e vínculos com ativos também serão apagados.", confirmLabel: "Apagar", danger: true }))) return;
    try {
      await post(`/projects/${pid}/findings/bulk`, { ids, ...body });
      setSelected(new Set());
      qc.invalidateQueries({ queryKey: ["p", pid] });
      toast.success(label);
      if (body.delete && ids.includes(findingId)) navigate(`/p/${pid}/findings`);
    } catch (e) {
      toast.error(e);
    }
  };

  const saveOrder = async (ids) => {
    setOrder(ids);
    try {
      await post(`/projects/${pid}/findings/reorder`, { ids });
      qc.invalidateQueries({ queryKey: ["p", pid, "findings"] });
    } catch (e) {
      toast.error(e);
      setOrder(null);
    }
  };

  const move = (id, delta) => {
    const ids = list.map((f) => f.id);
    const i = ids.indexOf(id);
    const j = i + delta;
    if (i < 0 || j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    saveOrder(ids);
  };

  const dragProps = (f) => ({
    draggable: true,
    onDragStart: (e) => {
      setDragging(f.id);
      e.dataTransfer.effectAllowed = "move";
    },
    onDragOver: (e) => {
      e.preventDefault();
      if (!dragging || dragging === f.id) return;
      const ids = list.map((x) => x.id).filter((x) => x !== dragging);
      ids.splice(ids.indexOf(f.id), 0, dragging);
      setOrder(ids);
    },
    onDragEnd: () => {
      setDragging(null);
      if (order) saveOrder(order);
    },
    onKeyDown: (e) => {
      if (e.altKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
        e.preventDefault();
        move(f.id, e.key === "ArrowUp" ? -1 : 1);
      }
    },
  });

  const compact = !!findingId;
  const allSelected = list.length > 0 && list.every((f) => selected.has(f.id));
  const setFilter = (k) => (e) => setFilters({ ...filters, [k]: e.target.value });

  const listPane = (
    <div className={cx("flex min-h-0 flex-col", compact && "border-r border-rule")}>
      <PageHeader title="Achados" sub={!compact && findings.data && `${list.length} achado(s)${filtered ? " com estes filtros" : ""}. Arraste ou use Alt+↑/↓ para definir a ordem do relatório.`}>
        {!compact && <Button icon={BookMarked} onClick={() => openNew("template")}>Do template</Button>}
        <Button variant="primary" icon={Plus} onClick={() => openNew("1")}>Novo <Kbd>N</Kbd></Button>
      </PageHeader>
      <div className="flex flex-wrap gap-2 px-6 pb-3">
        <Input ref={search} type="search" value={filters.q} onChange={setFilter("q")} placeholder="Buscar título, descrição, CVE" aria-label="Buscar achados" className={compact ? "w-full" : "w-64"} />
        {!compact && (
          <>
            <Select value={filters.severity} onChange={setFilter("severity")} aria-label="Severidade" className="w-52">
              <option value="">Todas as severidades</option>
              {SEVERITIES.map((s) => <option key={s} value={s}>{t(`severity.${s}`)}</option>)}
            </Select>
            <Select value={filters.workflow_status} onChange={setFilter("workflow_status")} aria-label="Status de redação" className="w-40">
              <option value="">Qualquer redação</option>
              {WORKFLOWS.map((s) => <option key={s} value={s}>{t(`workflow.${s}`)}</option>)}
            </Select>
            <Select value={filters.remediation_status} onChange={setFilter("remediation_status")} aria-label="Status de correção" className="w-40">
              <option value="">Qualquer correção</option>
              {REMEDIATIONS.map((s) => <option key={s} value={s}>{t(`remediation.${s}`)}</option>)}
            </Select>
          </>
        )}
      </div>
      {selected.size > 0 && (
        <div className="mx-6 mb-2 flex flex-wrap items-center gap-2 rounded-control bg-raised px-3 py-1.5 text-body" role="toolbar" aria-label="Ações em lote">
          <span className="mr-2">{selected.size} selecionado(s)</span>
          <Select aria-label="Mudar redação" className="h-7 w-36" value="" onChange={(e) => e.target.value && bulk({ workflow_status: e.target.value }, "Status de redação atualizado.")}>
            <option value="">Redação…</option>
            {WORKFLOWS.map((s) => <option key={s} value={s}>{t(`workflow.${s}`)}</option>)}
          </Select>
          <Select aria-label="Mudar correção" className="h-7 w-36" value="" onChange={(e) => e.target.value && bulk({ remediation_status: e.target.value }, "Status de correção atualizado.")}>
            <option value="">Correção…</option>
            {REMEDIATIONS.map((s) => <option key={s} value={s}>{t(`remediation.${s}`)}</option>)}
          </Select>
          <Button size="sm" variant="danger" onClick={() => bulk({ delete: true }, "Achados apagados.")}>Apagar</Button>
          <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>Limpar seleção</Button>
        </div>
      )}
      <div className="min-h-0 flex-1 overflow-y-auto">
        {findings.isPending && <SkeletonRows />}
        {findings.isError && <ErrorState error={findings.error} onRetry={findings.refetch} />}
        {findings.data?.length === 0 &&
          (filtered ? (
            <EmptyState title="Nenhum achado com estes filtros" action={<Button onClick={() => setFilters({ severity: "", workflow_status: "", remediation_status: "", q: "" })}>Limpar filtros</Button>} />
          ) : (
            <EmptyState title="Nenhum achado ainda" action={<><Button variant="primary" icon={Plus} onClick={() => openNew("1")}>Novo achado</Button><Button icon={BookMarked} onClick={() => openNew("template")}>Do template</Button></>}>
              Crie do zero, a partir da biblioteca, ou aceite candidatos na <Link className="underline" to={`/p/${pid}/triage`}>triagem</Link>.
            </EmptyState>
          ))}
        {list.length > 0 && (
          <ul aria-label="Achados" onDragOver={(e) => e.preventDefault()}>
            <li className="flex items-center gap-2 border-b border-rule py-1.5 pr-3 text-label text-ink-3">
              <span className="w-5" />
              <input type="checkbox" className="size-4" checked={allSelected} onChange={() => setSelected(allSelected ? new Set() : new Set(list.map((f) => f.id)))} aria-label="Selecionar todos" />
              <span className="pl-1">Selecionar todos</span>
            </li>
            {list.map((f) => (
              <FindingRow
                key={f.id}
                f={f}
                pid={pid}
                compact={compact}
                active={f.id === findingId}
                selected={selected.has(f.id)}
                onSelect={() => setSelected((s) => { const n = new Set(s); n.has(f.id) ? n.delete(f.id) : n.add(f.id); return n; })}
                draggable={!filtered}
                dragProps={dragProps(f)}
              />
            ))}
          </ul>
        )}
      </div>
    </div>
  );

  return (
    <div className={cx("h-full", compact ? "grid grid-cols-[24rem_minmax(0,1fr)]" : "flex flex-col")}>
      {listPane}
      {compact && (
        <div className="min-h-0 overflow-y-auto">
          <FindingEditor key={findingId} pid={pid} findingId={findingId} />
        </div>
      )}
      <NewFindingModal key={`n${newMode}`} pid={pid} open={newMode === "1"} onClose={closeNew} assetId={params.get("asset")} />
      <TemplatePicker key={`t${newMode}`} open={newMode === "template"} onClose={closeNew} busy={fromTemplate.isPending} onPick={(tpl) => { const asset = params.get("asset"); closeNew(); fromTemplate.mutate({ tpl, asset }); }} />
    </div>
  );
}
