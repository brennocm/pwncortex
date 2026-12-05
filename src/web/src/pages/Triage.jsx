import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Clock, GitMerge, Sparkles, Trash } from "lucide-react";
import { get, post } from "../lib/api";
import { plural } from "../lib/format";
import { SEVERITIES, t } from "../lib/i18n";
import { useHotkeys } from "../lib/hotkeys";
import { qk, useFindings } from "../lib/queries";
import { useToast } from "../lib/toast";
import { Markdown } from "../components/Markdown";
import {
  Button, EmptyState, ErrorState, Field, Input, Kbd, Modal, PageHeader, Select, SeverityChip, SkeletonRows, Tabs, cx,
} from "../components/ui";

const STATUS_TABS = ["pending", "deferred", "discarded", "accepted"];

function MergeModal({ pid, open, onClose, onPick }) {
  const findings = useFindings(pid, {});
  const [q, setQ] = useState("");
  const shown = (findings.data || []).filter((f) => f.title.toLowerCase().includes(q.trim().toLowerCase()));
  return (
    <Modal open={open} onClose={onClose} title="Mesclar em achado existente" width="36rem">
      <Input type="search" autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar achado" aria-label="Buscar achado" />
      <ul className="mt-3 flex max-h-[50vh] flex-col overflow-y-auto">
        {findings.data?.length === 0 && <li className="py-4 text-body text-ink-3">O projeto ainda não tem achados.</li>}
        {shown.map((f) => (
          <li key={f.id}>
            <button onClick={() => onPick(f)} className="flex w-full items-center gap-2 rounded-control px-2 py-1.5 text-left hover:bg-raised">
              <SeverityChip severity={f.severity} />
              <span className="truncate text-body">{f.title}</span>
            </button>
          </li>
        ))}
      </ul>
    </Modal>
  );
}

function DedupeModal({ pid, open, onClose, groups, onDone }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const apply = async () => {
    setBusy(true);
    let merged = 0;
    for (const g of groups) {
      try {
        merged += (await post(`/projects/${pid}/candidates/merge`, { keep_id: g.keep_id, merge_ids: g.merge_ids })).merged;
      } catch (e) {
        toast.error(e);
      }
    }
    setBusy(false);
    toast.success(`${plural(merged, "candidato mesclado", "candidatos mesclados")}.`);
    onDone();
  };
  return (
    <Modal open={open} onClose={onClose} title="Duplicatas sugeridas pela IA" width="44rem"
      footer={groups?.length ? <><Button onClick={onClose}>Descartar sugestão</Button><Button variant="primary" loading={busy} onClick={apply}>Mesclar {groups.length} grupo(s)</Button></> : <Button onClick={onClose}>Fechar</Button>}
    >
      {groups?.length === 0 && <p className="text-body text-ink-2">A IA não encontrou candidatos duplicados.</p>}
      <ol className="flex flex-col gap-4">
        {groups?.map((g) => (
          <li key={g.keep_id} className="text-body">
            <p className="font-medium">{g.keep_title}</p>
            <ul className="mt-1 list-disc pl-5 text-ink-2">
              {g.merge_titles.map((x, i) => <li key={i}>{x}</li>)}
            </ul>
            {g.reason && <p className="mt-1 text-label text-ink-3">{g.reason}</p>}
          </li>
        ))}
      </ol>
    </Modal>
  );
}

function CandidateDetail({ pid, c: summary, onAction, busy }) {
  const full = useQuery({ queryKey: ["p", pid, "candidate", summary.id], queryFn: () => get(`/projects/${pid}/candidates/${summary.id}`) });
  const c = { ...summary, ...(full.data || {}), assets: full.data?.assets || [] };
  const suggestions = useQuery({
    queryKey: ["p", pid, "candidate", c.id, "suggestions"],
    queryFn: () => get(`/projects/${pid}/candidates/${c.id}/template-suggestions`),
    enabled: c.status === "pending" || c.status === "deferred",
  });
  const [template, setTemplate] = useState("");
  useEffect(() => setTemplate(suggestions.data?.[0]?.template_id || ""), [suggestions.data]);
  const actionable = c.status !== "accepted" && c.status !== "merged";

  return (
    <div className="flex flex-col gap-5 px-6 pb-16 pt-5">
      <header className="flex flex-col gap-2">
        <h2 className="text-title">{c.title}</h2>
        <div className="flex flex-wrap items-center gap-2 text-body">
          <SeverityChip severity={c.severity} score={c.cvss_score} />
          <span className="text-ink-2">{t(`source.${c.source}`)}</span>
          <span className="font-mono text-label text-ink-3">{c.rule_id}</span>
          {c.kev && <span className="rounded-chip border border-bad px-1 text-label text-bad">CISA KEV</span>}
          {c.epss != null && <span className="text-label text-ink-2">EPSS {(c.epss * 100).toFixed(1)}%</span>}
        </div>
        {c.cve_ids?.length > 0 && c.cve_ids.join(" ") !== c.rule_id && <p className="font-mono text-label text-ink-2">{c.cve_ids.join(" ")}</p>}
      </header>

      {actionable ? (
        <section className="flex flex-col gap-3 rounded-panel border border-rule p-3">
          <Field label="Criar achado usando" hint="Template da biblioteca sugerido pelo título, CVE e CWE. Os ativos e a saída da ferramenta vêm junto.">
            <Select value={template} onChange={(e) => setTemplate(e.target.value)}>
              <option value="">Texto do scanner, sem template</option>
              {suggestions.data?.map((s) => <option key={s.template_id} value={s.template_id}>{s.title}</option>)}
            </Select>
          </Field>
          <div className="flex flex-wrap gap-2">
            <Button variant="primary" icon={Check} loading={busy === "accept"} onClick={() => onAction("accept", { template_id: template || null })}>Aceitar <Kbd>A</Kbd></Button>
            <Button icon={GitMerge} onClick={() => onAction("merge-pick")}>Mesclar em achado <Kbd>M</Kbd></Button>
            {c.status !== "deferred" && <Button icon={Clock} onClick={() => onAction("defer")}>Adiar <Kbd>L</Kbd></Button>}
            {c.status !== "discarded" && <Button variant="danger" icon={Trash} onClick={() => onAction("discard")}>Descartar <Kbd>X</Kbd></Button>}
            {c.status !== "pending" && <Button onClick={() => onAction("reopen")}>Voltar para pendentes</Button>}
          </div>
        </section>
      ) : (
        c.finding_id && <p className="text-body">Virou o achado <Link className="underline" to={`/p/${pid}/findings/${c.finding_id}`}>aberto aqui</Link>.</p>
      )}

      <section className="flex flex-col gap-2">
        <h3 className="text-lead">Ativos ({c.asset_count})</h3>
        {full.isPending && <p className="text-body text-ink-3">Carregando ativos…</p>}
        <ul className="flex flex-col divide-y divide-rule">
          {c.assets.map((a) => (
            <li key={a.id} className="py-1.5">
              <p className="font-mono text-body">{a.label}{a.port && `:${a.port}`}{a.detail && <span className="text-ink-3"> {a.detail}</span>}</p>
              {a.evidence && (
                <details>
                  <summary className="cursor-pointer text-label text-ink-2 hover:text-ink">Saída da ferramenta</summary>
                  <pre className="mt-1 max-h-60 overflow-auto whitespace-pre-wrap rounded-control border border-rule bg-canvas p-2 font-mono text-[12px]">{a.evidence}</pre>
                </details>
              )}
            </li>
          ))}
        </ul>
      </section>
      {c.description && <section className="flex flex-col gap-2"><h3 className="text-lead">Descrição do scanner</h3><Markdown>{c.description}</Markdown></section>}
      {c.solution && <section className="flex flex-col gap-2"><h3 className="text-lead">Solução sugerida</h3><Markdown>{c.solution}</Markdown></section>}
      {c.references?.length > 0 && (
        <section className="flex flex-col gap-1">
          <h3 className="text-lead">Referências</h3>
          {c.references.map((r) => <a key={r} href={r} target="_blank" rel="noreferrer noopener" className="truncate text-body text-ink-2 underline">{r}</a>)}
        </section>
      )}
    </div>
  );
}

export function TriagePage() {
  const { pid } = useParams();
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const [status, setStatus] = useState("pending");
  const [q, setQ] = useState("");
  const [sev, setSev] = useState("");
  const [current, setCurrent] = useState(null);
  const [selected, setSelected] = useState(() => new Set());
  const [merging, setMerging] = useState(false);
  const [dedupe, setDedupe] = useState(null);
  const [busy, setBusy] = useState(null);
  const apiStatus = status === "accepted" ? "all" : status;
  const candidates = useQuery({ queryKey: qk.candidates(pid, apiStatus), queryFn: () => get(`/projects/${pid}/candidates`, { status: apiStatus }) });

  const list = useMemo(() => {
    const term = q.trim().toLowerCase();
    return (candidates.data || [])
      .filter((c) => (status === "accepted" ? c.status === "accepted" || c.status === "merged" : true))
      .filter((c) => (!sev || c.severity === sev) && (!term || `${c.title} ${c.rule_id} ${(c.cve_ids || []).join(" ")}`.toLowerCase().includes(term)));
  }, [candidates.data, q, sev, status]);
  const idx = list.findIndex((c) => c.id === current);
  const cur = list[idx] || null;

  useEffect(() => {
    if (!cur && list.length) setCurrent(list[Math.min(Math.max(idx, 0), list.length - 1)].id);
  }, [list, cur, idx]);

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["p", pid] });
  };

  const act = async (action, extra = {}) => {
    if (!cur) return;
    if (action === "merge-pick") return setMerging(true);
    setBusy(action);
    const next = list[idx + 1]?.id || list[idx - 1]?.id || null;
    try {
      const r = await post(`/projects/${pid}/candidates/${cur.id}/action`, { action, ...extra });
      if (action === "accept") toast.success("Achado criado.", { action: { label: "Abrir", onClick: () => navigate(`/p/${pid}/findings/${r.finding_id}`) } });
      setCurrent(next);
      refresh();
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(null);
    }
  };

  const bulk = async (action) => {
    try {
      const r = await post(`/projects/${pid}/candidates/bulk`, { ids: [...selected], action });
      toast.success(`${r.done} candidato(s): ${t(`candidate.${action === "accept" ? "accepted" : action === "discard" ? "discarded" : action === "defer" ? "deferred" : "pending"}`).toLowerCase()}.`);
      if (r.errors?.length) toast.error(r.errors.join("; "));
      setSelected(new Set());
      refresh();
    } catch (e) {
      toast.error(e);
    }
  };

  const runDedupe = useMutation({
    mutationFn: () => post(`/projects/${pid}/candidates/ai-dedupe`),
    onSuccess: (r) => setDedupe(r.groups),
    onError: (e) => toast.error(e),
  });

  useHotkeys(
    {
      j: () => list[idx + 1] && setCurrent(list[idx + 1].id),
      arrowdown: () => list[idx + 1] && setCurrent(list[idx + 1].id),
      k: () => list[idx - 1] && setCurrent(list[idx - 1].id),
      arrowup: () => list[idx - 1] && setCurrent(list[idx - 1].id),
      a: () => cur && act("accept"),
      x: () => cur && act("discard"),
      l: () => cur && act("defer"),
      m: () => cur && setMerging(true),
    });

  return (
    <div className="grid h-full grid-cols-[minmax(22rem,28rem)_minmax(0,1fr)]">
      <div className="flex min-h-0 flex-col border-r border-rule">
        <PageHeader title="Triagem" sub="Resultados de scanners viram achados só depois de passar por aqui.">
          <Button size="sm" icon={Sparkles} loading={runDedupe.isPending} onClick={() => runDedupe.mutate()} disabled={status !== "pending"}>Achar duplicatas com IA</Button>
        </PageHeader>
        <Tabs className="px-4" value={status} onChange={(v) => { setStatus(v); setSelected(new Set()); setCurrent(null); }} tabs={STATUS_TABS.map((s) => ({ value: s, label: t(`candidate.${s}`) }))} />
        <div className="flex gap-2 px-4 py-2">
          <Input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Título, regra ou CVE" aria-label="Buscar candidatos" />
          <Select value={sev} onChange={(e) => setSev(e.target.value)} aria-label="Severidade" className="w-36">
            <option value="">Todas</option>
            {SEVERITIES.map((s) => <option key={s} value={s}>{t(`severity.${s}`)}</option>)}
          </Select>
        </div>
        {selected.size > 0 && (
          <div className="mx-4 mb-2 flex flex-wrap items-center gap-1.5 rounded-control bg-raised px-2 py-1.5 text-body" role="toolbar" aria-label="Ações em lote">
            <span className="mr-1">{selected.size}</span>
            {status !== "accepted" && <Button size="sm" onClick={() => bulk("accept")}>Aceitar</Button>}
            {status !== "deferred" && status !== "accepted" && <Button size="sm" onClick={() => bulk("defer")}>Adiar</Button>}
            {status !== "discarded" && status !== "accepted" && <Button size="sm" variant="danger" onClick={() => bulk("discard")}>Descartar</Button>}
            {status !== "pending" && status !== "accepted" && <Button size="sm" onClick={() => bulk("reopen")}>Reabrir</Button>}
          </div>
        )}
        <div className="min-h-0 flex-1 overflow-y-auto">
          {candidates.isPending && <SkeletonRows />}
          {candidates.isError && <ErrorState error={candidates.error} onRetry={candidates.refetch} />}
          {candidates.data && list.length === 0 && (
            <EmptyState title={status === "pending" ? "Nada aguardando triagem" : `Nenhum candidato ${t(`candidate.${status}`).toLowerCase()}`}>
              {status === "pending" && <>Importe um scan na <Link className="underline" to={`/p/${pid}`}>visão geral</Link> ou busque CVEs no NVD.</>}
            </EmptyState>
          )}
          <ul aria-label="Candidatos">
            {list.map((c) => (
              <li key={c.id} className={cx("flex items-center gap-2 border-b border-rule pl-4 pr-3", c.id === cur?.id ? "bg-raised" : "hover:bg-surface")}>
                <input type="checkbox" className="size-4 shrink-0" checked={selected.has(c.id)} aria-label={`Selecionar ${c.title}`}
                  onChange={() => setSelected((s) => { const n = new Set(s); n.has(c.id) ? n.delete(c.id) : n.add(c.id); return n; })} />
                <button onClick={() => setCurrent(c.id)} aria-current={c.id === cur?.id} className="flex min-w-0 flex-1 items-center gap-2 py-2 text-left">
                  <SeverityChip severity={c.severity} className="shrink-0" />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-body">{c.title}</span>
                    <span className="block truncate text-label text-ink-3">
                      {t(`source.${c.source}`)}, {plural(c.asset_count, "ativo", "ativos")}
                      {c.same_cve_as?.length > 0 && <span className="text-warn">, mesma CVE em outra ferramenta</span>}
                    </span>
                  </span>
                  {c.kev && <span className="shrink-0 rounded-chip border border-bad px-1 text-label text-bad">KEV</span>}
                </button>
              </li>
            ))}
          </ul>
        </div>
        <p className="border-t border-rule px-4 py-2 text-label text-ink-3">
          <Kbd>J</Kbd> <Kbd>K</Kbd> navegam, <Kbd>A</Kbd> aceita, <Kbd>M</Kbd> mescla, <Kbd>L</Kbd> adia, <Kbd>X</Kbd> descarta.
        </p>
      </div>
      <div className="min-h-0 overflow-y-auto">
        {cur ? <CandidateDetail key={cur.id} pid={pid} c={cur} onAction={act} busy={busy} /> : <EmptyState title="Selecione um candidato" />}
      </div>
      <MergeModal pid={pid} open={merging} onClose={() => setMerging(false)} onPick={(f) => { setMerging(false); act("merge", { finding_id: f.id }); }} />
      <DedupeModal pid={pid} open={dedupe !== null} groups={dedupe} onClose={() => setDedupe(null)} onDone={() => { setDedupe(null); refresh(); }} />
    </div>
  );
}
