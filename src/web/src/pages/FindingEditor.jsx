import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookmarkPlus, Languages, Link2, Plus, Sparkles, Trash2, X } from "lucide-react";
import { del, get, patch, post } from "../lib/api";
import { REMEDIATIONS, SEVERITIES, WORKFLOWS, t } from "../lib/i18n";
import { useAIFocus } from "../lib/focus";
import { useAutosave } from "../lib/useDebounced";
import { qk, useProject } from "../lib/queries";
import { useToast } from "../lib/toast";
import { AssetPicker } from "../components/AssetPicker";
import { CvssEditor } from "../components/CvssEditor";
import { Markdown } from "../components/Markdown";
import { MarkdownEditor } from "../components/MarkdownEditor";
import {
  Button, ErrorState, Field, IconButton, Input, Modal, SaveIndicator, Select, SeverityChip, SkeletonRows,
  Tabs, Textarea, useConfirm,
} from "../components/ui";

const listToText = (xs) => (xs || []).join("\n");
const textToList = (s) => s.split(/[\n,]/).map((x) => x.trim()).filter(Boolean);

function SeverityControl({ finding, onSave }) {
  const [editing, setEditing] = useState(false);
  const [sev, setSev] = useState(finding.severity);
  const [reason, setReason] = useState(finding.severity_override_reason || "");
  const overridden = !!finding.severity_override_reason;
  const hasVector = !!finding.cvss_vector;

  if (!hasVector) {
    return (
      <Field label="Severidade" hint="Sem vetor CVSS, a severidade é definida aqui.">
        <Select value={finding.severity} onChange={(e) => onSave({ severity: e.target.value })} className="w-44">
          {SEVERITIES.map((s) => <option key={s} value={s}>{t(`severity.${s}`)}</option>)}
        </Select>
      </Field>
    );
  }
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2 text-body">
        <span className="text-label font-medium text-ink-2">Severidade no relatório</span>
        <SeverityChip severity={finding.severity} />
        {overridden ? (
          <>
            <span className="text-ink-2">ajustada à mão (CVSS {finding.cvss_score?.toFixed(1)}): {finding.severity_override_reason}</span>
            <Button size="sm" variant="ghost" onClick={() => onSave({ severity: null, severity_override_reason: "" })}>Voltar ao CVSS</Button>
          </>
        ) : (
          !editing && <Button size="sm" variant="ghost" onClick={() => setEditing(true)}>Ajustar severidade</Button>
        )}
      </div>
      {editing && !overridden && (
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            onSave({ severity: sev, severity_override_reason: reason.trim() });
            setEditing(false);
          }}
        >
          <Field label="Severidade" className="w-40">
            <Select value={sev} onChange={(e) => setSev(e.target.value)}>
              {SEVERITIES.map((s) => <option key={s} value={s}>{t(`severity.${s}`)}</option>)}
            </Select>
          </Field>
          <Field label="Justificativa (vai para o relatório)" className="min-w-64 flex-1">
            <Input autoFocus required value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Ex.: exige acesso à VPN corporativa" />
          </Field>
          <Button type="submit" variant="primary" disabled={!reason.trim()}>Aplicar</Button>
          <Button onClick={() => setEditing(false)}>Cancelar</Button>
        </form>
      )}
    </div>
  );
}

function EvidenceItem({ pid, ev, onDeleted }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const toast = useToast();
  const [title, setTitle] = useState(ev.title);
  const [body, setBody] = useState(ev.body_md);
  const { queue, state } = useAutosave((data) => patch(`/projects/${pid}/evidences/${ev.id}`, data));
  const remove = async () => {
    if (!(await confirm({ title: "Apagar evidência", message: `“${ev.title || "Sem título"}” será apagada.`, confirmLabel: "Apagar", danger: true }))) return;
    try {
      await del(`/projects/${pid}/evidences/${ev.id}`);
      onDeleted();
    } catch (e) {
      toast.error(e);
    }
    qc.invalidateQueries({ queryKey: ["p", pid, "findings"] });
  };
  return (
    <li className="flex flex-col gap-2 border-b border-rule pb-5">
      <div className="flex items-center gap-2">
        <Input value={title} onChange={(e) => { setTitle(e.target.value); queue({ title: e.target.value }); }} placeholder="Título da evidência" aria-label="Título da evidência" className="flex-1 font-medium" />
        <SaveIndicator state={state} />
        <IconButton icon={Trash2} label="Apagar evidência" onClick={remove} className="hover:text-bad" />
      </div>
      <MarkdownEditor projectId={pid} value={body} onChange={(v) => { setBody(v); queue({ body_md: v }); }} placeholder="Cole um print (Ctrl+V), o comando e a saída." minHeight={160} />
    </li>
  );
}

function SuggestionModal({ title, open, onClose, onApply, children }) {
  return (
    <Modal open={open} onClose={onClose} title={title} width="48rem" footer={<><Button onClick={onClose}>Descartar</Button><Button variant="primary" onClick={onApply}>Aplicar ao achado</Button></>}>
      {children}
    </Modal>
  );
}

export function FindingEditor({ pid, findingId }) {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const navigate = useNavigate();
  const project = useProject(pid);
  const key = qk.finding(pid, findingId);
  const finding = useQuery({ queryKey: key, queryFn: () => get(`/projects/${pid}/findings/${findingId}`) });
  const [draft, setDraft] = useState(null);
  const [tab, setTab] = useState("details");
  const [picking, setPicking] = useState(false);
  const [suggestion, setSuggestion] = useState(null);

  // Autosave runs on every pause in typing: patch cached lists in place and refetch
  // counters (sidebar, risk per asset) only when a field that feeds them changed.
  const applyServer = (f) => {
    const before = qc.getQueryData(key);
    qc.setQueryData(key, f);
    qc.setQueriesData({ queryKey: ["p", pid, "findings"] }, (list) =>
      Array.isArray(list) ? list.map((x) => (x.id === f.id ? { ...x, ...f, evidences: x.evidences } : x)) : list,
    );
    const counted = ["severity", "workflow_status", "remediation_status"];
    if (!before || counted.some((k) => before[k] !== f[k]) || before.assets?.length !== f.assets?.length) {
      qc.invalidateQueries({ queryKey: qk.project(pid), exact: true });
      qc.invalidateQueries({ queryKey: ["p", pid, "findings"] }); // filters may no longer match
      qc.invalidateQueries({ queryKey: qk.assets(pid) });
      qc.invalidateQueries({ queryKey: qk.graph(pid) });
    }
  };

  const { queue, flush, state } = useAutosave(async (data) => applyServer(await patch(`/projects/${pid}/findings/${findingId}`, data)));

  const saveNow = async (data) => {
    await flush();
    try {
      applyServer(await patch(`/projects/${pid}/findings/${findingId}`, data));
    } catch (e) {
      toast.error(e);
    }
  };

  const f = finding.data;
  useAIFocus(f ? `achado “${f.title}” (${f.severity})` : null);
  if (finding.isPending) return <SkeletonRows />;
  if (finding.isError) return <ErrorState error={finding.error} onRetry={finding.refetch} />;

  const d = draft || {
    title: f.title, cwe: f.cwe || "", references: listToText(f.references), cve_ids: listToText(f.cve_ids),
    summary_md: f.summary_md || "", description_md: f.description_md || "", impact_md: f.impact_md || "",
    recommendation_md: f.recommendation_md || "", retest_notes_md: f.retest_notes_md || "",
  };
  const edit = (k, toApi = (v) => v) => (vOrEvent) => {
    const v = vOrEvent?.target ? vOrEvent.target.value : vOrEvent;
    setDraft({ ...d, [k]: v });
    if (k === "title" && !v.trim()) return;
    queue({ [k]: toApi(v) });
  };

  const linkAssets = async (refs) => {
    setPicking(false);
    try {
      applyServer(await post(`/projects/${pid}/findings/${findingId}/assets`, refs));
    } catch (e) {
      toast.error(e);
    }
  };
  const unlink = async (link) => {
    try {
      applyServer(await del(`/projects/${pid}/findings/${findingId}/assets/${link.id}`));
    } catch (e) {
      toast.error(e);
    }
  };

  const addEvidence = async () => {
    try {
      await post(`/projects/${pid}/findings/${findingId}/evidences`, { title: `Evidência ${f.evidences.length + 1}`, body_md: "" });
      finding.refetch();
      qc.invalidateQueries({ queryKey: ["p", pid, "findings"] });
    } catch (e) {
      toast.error(e);
    }
  };

  const remove = async () => {
    if (!(await confirm({ title: `Apagar “${f.title}”`, message: "Evidências e vínculos com ativos também serão apagados.", confirmLabel: "Apagar achado", danger: true }))) return;
    try {
      await del(`/projects/${pid}/findings/${findingId}`);
      qc.invalidateQueries({ queryKey: ["p", pid] });
      navigate(`/p/${pid}/findings`);
    } catch (e) {
      toast.error(e);
    }
  };

  const saveTemplate = async () => {
    await flush();
    try {
      const tpl = await post(`/projects/${pid}/findings/${findingId}/save-as-template`);
      qc.invalidateQueries({ queryKey: ["library"] });
      toast.success(`Template “${tpl.title}” salvo na biblioteca.`);
    } catch (e) {
      toast.error(e);
    }
  };

  return (
    <AIActions pid={pid} findingId={findingId} flush={flush} onSuggestion={setSuggestion}>
      {(ai) => (
        <div className="pb-16">
          <header className="sticky top-0 z-10 flex flex-col gap-3 border-b border-rule bg-canvas px-6 pb-3 pt-5">
            <div className="flex items-start gap-3">
              <textarea
                value={d.title}
                onChange={edit("title")}
                rows={1}
                aria-label="Título do achado"
                className="min-w-0 flex-1 resize-none bg-transparent text-title font-semibold leading-tight text-ink [field-sizing:content] focus:outline-none"
              />
              <SaveIndicator state={state} />
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <SeverityChip severity={f.severity} score={f.cvss_score} />
              {f.kev && <span className="rounded-chip border border-bad px-1 text-label text-bad">CISA KEV</span>}
              {f.epss != null && <span className="text-label text-ink-2 tabular">EPSS {(f.epss * 100).toFixed(1)}%</span>}
              <Select value={f.workflow_status} onChange={(e) => saveNow({ workflow_status: e.target.value })} aria-label="Status de redação" className="h-7 w-32">
                {WORKFLOWS.map((s) => <option key={s} value={s}>{t(`workflow.${s}`)}</option>)}
              </Select>
              <Select value={f.remediation_status} onChange={(e) => saveNow({ remediation_status: e.target.value })} aria-label="Status de correção" className="h-7 w-36">
                {REMEDIATIONS.map((s) => <option key={s} value={s}>{t(`remediation.${s}`)}</option>)}
              </Select>
              <span className="ml-auto flex gap-1">
                <Button size="sm" variant="ghost" icon={Languages} loading={ai.translating} onClick={() => ai.translate(project.data?.report_language === "en" ? "pt-BR" : "en")}>
                  {project.data?.report_language === "en" ? "Traduzir para português" : "Traduzir para inglês"}
                </Button>
                <Button size="sm" variant="ghost" icon={BookmarkPlus} onClick={saveTemplate}>Salvar como template</Button>
                <IconButton icon={Trash2} label="Apagar achado" onClick={remove} className="hover:text-bad" />
              </span>
            </div>
            <Tabs
              className="-mb-3"
              value={tab}
              onChange={setTab}
              tabs={[
                { value: "details", label: "Descrição" },
                { value: "evidence", label: "Evidências", count: f.evidences.length },
                { value: "retest", label: "Reteste" },
              ]}
            />
          </header>

          {tab === "details" && (
            <div className="flex max-w-5xl flex-col gap-6 px-6 pt-5">
              <section className="flex flex-col gap-3">
                <h2 className="text-lead">Pontuação</h2>
                <CvssEditor value={f.cvss_vector} onChange={(v) => saveNow({ cvss_vector: v })} />
                <SeverityControl key={`${f.severity}${f.severity_override_reason}${f.cvss_vector}`} finding={f} onSave={saveNow} />
              </section>

              <section className="flex flex-col gap-2">
                <div className="flex items-center justify-between">
                  <h2 className="text-lead">Ativos afetados</h2>
                  <Button size="sm" icon={Link2} onClick={() => setPicking(true)}>Vincular ativos</Button>
                </div>
                {f.assets.length === 0 ? (
                  <p className="text-body text-ink-3">Nenhum ativo vinculado. Achados sem ativo geram aviso no relatório.</p>
                ) : (
                  <ul className="flex flex-wrap gap-1.5">
                    {f.assets.map((a) => (
                      <li key={a.id} className="inline-flex items-center gap-1 rounded-chip border border-rule bg-surface py-0.5 pl-2 pr-0.5 font-mono text-label">
                        <Link to={`/p/${pid}/assets/${a.node_id}`} className="hover:underline">{a.label}{a.port && `:${a.port.replace("/tcp", "")}`}</Link>
                        <button onClick={() => unlink(a)} aria-label={`Desvincular ${a.label}`} className="grid size-5 place-items-center rounded-chip text-ink-3 hover:bg-raised hover:text-ink"><X size={12} /></button>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="grid gap-4 md:grid-cols-3">
                <Field label="CWE"><Input mono value={d.cwe} onChange={edit("cwe", (v) => v || null)} placeholder="CWE-79" /></Field>
                <Field label="CVEs" hint="Uma por linha ou separadas por vírgula.">
                  <Textarea rows={2} className="font-mono text-[13px]" value={d.cve_ids} onChange={edit("cve_ids", textToList)} />
                </Field>
                <Field label="Referências" hint="Uma URL por linha.">
                  <Textarea rows={2} className="font-mono text-[13px]" value={d.references} onChange={edit("references", textToList)} />
                </Field>
              </section>

              <MarkdownEditor projectId={pid} label="Resumo (uma ou duas frases para a tabela do relatório)" value={d.summary_md} onChange={edit("summary_md")} minHeight={60} />
              <MarkdownEditor projectId={pid} label="Descrição" value={d.description_md} onChange={edit("description_md")} minHeight={180} />
              <MarkdownEditor projectId={pid} label="Impacto" value={d.impact_md} onChange={edit("impact_md")} minHeight={100} />
              <div className="flex flex-col gap-1">
                <MarkdownEditor projectId={pid} label="Recomendação" value={d.recommendation_md} onChange={edit("recommendation_md")} minHeight={120} />
                <div>
                  <Button size="sm" variant="ghost" icon={Sparkles} loading={ai.recommending} onClick={ai.recommend}>Sugerir recomendação com IA</Button>
                </div>
              </div>
            </div>
          )}

          {tab === "evidence" && (
            <div className="flex max-w-5xl flex-col gap-5 px-6 pt-5">
              {f.evidences.length === 0 && (
                <p className="text-body text-ink-2">Registre o que prova o achado: comando, saída e print. Cole imagens direto no editor.</p>
              )}
              <ol className="flex flex-col gap-5">
                {f.evidences.map((ev) => (
                  <EvidenceItem key={ev.id} pid={pid} ev={ev} onDeleted={() => finding.refetch()} />
                ))}
              </ol>
              <div><Button icon={Plus} onClick={addEvidence}>Adicionar evidência</Button></div>
            </div>
          )}

          {tab === "retest" && (
            <div className="flex max-w-3xl flex-col gap-4 px-6 pt-5">
              <div className="flex flex-wrap gap-4">
                <Field label="Status de correção" className="w-48">
                  <Select value={f.remediation_status} onChange={(e) => saveNow({ remediation_status: e.target.value })}>
                    {REMEDIATIONS.map((s) => <option key={s} value={s}>{t(`remediation.${s}`)}</option>)}
                  </Select>
                </Field>
                <Field label="Data do reteste" className="w-48">
                  <Input type="date" value={f.retest_date || ""} onChange={(e) => saveNow({ retest_date: e.target.value || null })} />
                </Field>
              </div>
              <MarkdownEditor projectId={pid} label="Notas do reteste" value={d.retest_notes_md} onChange={edit("retest_notes_md")} minHeight={160} />
            </div>
          )}

          <AssetPicker key={picking ? 1 : 0} pid={pid} open={picking} onClose={() => setPicking(false)} onPick={linkAssets} exclude={f.assets} />
          <SuggestionModal
            open={!!suggestion}
            title={suggestion?.kind === "translate" ? "Tradução sugerida" : "Recomendação sugerida"}
            onClose={() => setSuggestion(null)}
            onApply={() => {
              const s = suggestion;
              setSuggestion(null);
              const data = s.kind === "translate" ? Object.fromEntries(Object.entries(s.data).filter(([, v]) => v)) : { recommendation_md: s.data.recommendation_md };
              setDraft({ ...d, ...data });
              saveNow(data);
            }}
          >
            {suggestion?.kind === "recommendation" && <Markdown projectId={pid}>{suggestion.data.recommendation_md}</Markdown>}
            {suggestion?.kind === "translate" && (
              <div className="flex flex-col gap-4">
                <p className="text-lead font-medium">{suggestion.data.title}</p>
                {["summary_md", "description_md", "impact_md", "recommendation_md"].map((k) => suggestion.data[k] && <Markdown key={k} projectId={pid}>{suggestion.data[k]}</Markdown>)}
              </div>
            )}
            <p className="mt-4 text-label text-ink-3">Texto gerado por IA. Revise antes de aplicar; nada foi salvo ainda.</p>
          </SuggestionModal>
        </div>
      )}
    </AIActions>
  );
}

function AIActions({ pid, findingId, flush, onSuggestion, children }) {
  const toast = useToast();
  const recommend = useMutation({
    mutationFn: async () => {
      await flush();
      return post(`/projects/${pid}/findings/${findingId}/ai/recommendation`);
    },
    onSuccess: (data) => onSuggestion({ kind: "recommendation", data }),
    onError: (e) => toast.error(e),
  });
  const translate = useMutation({
    mutationFn: async (target) => {
      await flush();
      return post(`/projects/${pid}/findings/${findingId}/ai/translate`, { target });
    },
    onSuccess: (data) => onSuggestion({ kind: "translate", data }),
    onError: (e) => toast.error(e),
  });
  return children({
    recommend: () => recommend.mutate(),
    recommending: recommend.isPending,
    translate: (target) => translate.mutate(target),
    translating: translate.isPending,
  });
}
