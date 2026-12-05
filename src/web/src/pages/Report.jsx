import { useCallback, useEffect, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileDown, RefreshCw, Sparkles, Trash2 } from "lucide-react";
import { blobError, blobUrl, del, get, patch, post, put } from "../lib/api";
import { fmtDateTime, fmtSize } from "../lib/format";
import { t } from "../lib/i18n";
import { useJob } from "../lib/jobs";
import { useAutosave } from "../lib/useDebounced";
import { qk, useProject } from "../lib/queries";
import { useToast } from "../lib/toast";
import { MarkdownEditor } from "../components/MarkdownEditor";
import {
  Button, Checkbox, Field, IconButton, Input, Modal, Progress, SaveIndicator, Select, Tabs, Textarea, useConfirm,
} from "../components/ui";


function Preview({ pid, version }) {
  const [url, setUrl] = useState(null);
  const [state, setState] = useState({ loading: false, error: null, blocked: 0, omitted: 0 });
  const current = useRef(null);
  const seq = useRef(0);

  const load = useCallback(async () => {
    const mine = ++seq.current;
    setState((s) => ({ ...s, loading: true }));
    try {
      const r = await blobUrl(`/projects/${pid}/report/preview.pdf`);
      if (mine !== seq.current) {
        URL.revokeObjectURL(r.url); // a newer request is on its way
        return;
      }
      if (current.current) URL.revokeObjectURL(current.current);
      current.current = r.url;
      setUrl(r.url);
      setState({
        loading: false,
        error: null,
        blocked: Number(r.headers["x-blocked-urls"] || 0),
        omitted: Number(r.headers["x-preview-omitted"] || 0),
      });
    } catch (e) {
      if (mine !== seq.current) return;
      setState({ loading: false, error: (await blobError(e)) || "Não foi possível gerar a prévia.", blocked: 0, omitted: 0 });
    }
  }, [pid]);

  useEffect(() => {
    const id = setTimeout(load, version === 0 ? 0 : 1500);
    return () => clearTimeout(id);
  }, [load, version]);

  useEffect(() => () => current.current && URL.revokeObjectURL(current.current), []);

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2 border-b border-rule px-4 py-2">
        <span className="text-body font-medium">Prévia</span>
        <span className="text-label text-ink-3">{state.loading ? "Atualizando…" : "Só achados com status Pronto entram."}</span>
        <IconButton icon={RefreshCw} label="Atualizar prévia" onClick={load} className="ml-auto" disabled={state.loading} />
      </div>
      {state.error && <p className="border-b border-rule bg-surface px-4 py-2 text-body text-bad">{state.error}</p>}
      {state.blocked > 0 && <p className="border-b border-rule px-4 py-2 text-label text-warn">{state.blocked} recurso(s) externo(s) bloqueado(s) pelo template.</p>}
      {state.omitted > 0 && (
        <p className="border-b border-rule px-4 py-2 text-label text-ink-2">
          A prévia mostra os 10 primeiros achados. O PDF gerado inclui os outros {state.omitted}.
        </p>
      )}
      <div className="min-h-0 flex-1 bg-[#525659]">
        {url ? <iframe title="Prévia do relatório em PDF" src={url} className="h-full w-full border-0" /> : <p className="p-6 text-ink-2">Gerando a prévia…</p>}
      </div>
    </div>
  );
}

function Versions({ pid, generating, onGenerate }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const toast = useToast();
  const versions = useQuery({ queryKey: qk.versions(pid), queryFn: () => get(`/projects/${pid}/report/versions`) });
  const remove = async (v) => {
    if (!(await confirm({ title: `Apagar versão ${v.label}`, message: "O PDF desta versão será apagado.", confirmLabel: "Apagar", danger: true }))) return;
    await del(`/projects/${pid}/report/versions/${v.id}`).catch(toast.error);
    qc.invalidateQueries({ queryKey: qk.versions(pid) });
  };
  return (
    <section className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <h2 className="text-lead">Versões geradas</h2>
        <Button variant="primary" icon={FileDown} onClick={onGenerate} disabled={generating}>Gerar PDF</Button>
      </div>
      {versions.data?.length === 0 && <p className="text-body text-ink-3">Nenhuma versão ainda. Cada geração guarda o PDF para comparar e reenviar depois.</p>}
      <ul className="flex flex-col divide-y divide-rule">
        {versions.data?.map((v) => (
          <li key={v.id} className="flex items-center gap-3 py-2">
            <div className="min-w-0 flex-1">
              <p className="text-body font-medium">{v.label}</p>
              <p className="text-label text-ink-3">{fmtDateTime(v.created_at)}, {v.findings_count} achado(s), {fmtSize(v.size)}, {v.template_name}</p>
            </div>
            <a href={`/api/projects/${pid}/report/versions/${v.id}/pdf`} className="inline-grid size-8 place-items-center rounded-control text-ink-2 hover:bg-raised hover:text-ink" aria-label={`Baixar ${v.label}`} title="Baixar PDF">
              <Download size={16} aria-hidden />
            </a>
            <IconButton icon={Trash2} label={`Apagar ${v.label}`} onClick={() => remove(v)} className="hover:text-bad" />
          </li>
        ))}
      </ul>
    </section>
  );
}

export function ReportPage() {
  const { pid } = useParams();
  const qc = useQueryClient();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const project = useProject(pid);
  const report = useQuery({ queryKey: qk.report(pid), queryFn: () => get(`/projects/${pid}/report`) });
  const templates = useQuery({ queryKey: qk.reportTemplates(), queryFn: () => get("/library/report-templates") });
  const [tab, setTab] = useState("text");
  const [text, setText] = useState(null);
  const [version, setVersion] = useState(0);
  const [genOpen, setGenOpen] = useState(false);
  const [label, setLabel] = useState("");
  const [jobId, setJobId] = useState(null);

  const bump = () => setVersion((v) => v + 1);
  const reportSave = useAutosave(async (data) => {
    const r = await put(`/projects/${pid}/report`, data);
    qc.setQueryData(qk.report(pid), r);
    bump();
  });
  const projectSave = useAutosave(async (data) => {
    const p = await patch(`/projects/${pid}`, data);
    qc.setQueryData(qk.project(pid), p);
    qc.invalidateQueries({ queryKey: ["projects"] });
    bump();
  });

  const job = useJob(jobId, {
    onDone: (j) => {
      setJobId(null);
      qc.invalidateQueries({ queryKey: qk.versions(pid) });
      toast.success(`Versão ${j.result?.label} gerada.`, {
        action: { label: "Baixar", onClick: () => window.open(`/api/projects/${pid}/report/versions/${j.result.version_id}/pdf`) },
      });
    },
    onFail: (j) => {
      setJobId(null);
      toast.error(j.error);
    },
  });

  useEffect(() => {
    if (params.get("generate")) {
      setGenOpen(true);
      params.delete("generate");
      setParams(params, { replace: true });
    }
  }, [params, setParams]);

  const exec = useMutation({
    mutationFn: async () => {
      await reportSave.flush();
      return post(`/projects/${pid}/report/ai/executive-summary`);
    },
    onSuccess: (r) => {
      setText((tx) => ({ ...tx, executive_summary_md: r.executive_summary_md }));
      reportSave.queue({ executive_summary_md: r.executive_summary_md });
      toast.info("Sumário executivo sugerido pela IA aplicado. Revise antes de gerar o PDF.");
    },
    onError: (e) => toast.error(e),
  });

  const generate = async (e) => {
    e?.preventDefault();
    await Promise.all([reportSave.flush(), projectSave.flush()]);
    try {
      const j = await post(`/projects/${pid}/report/render`, { label: label.trim() || null });
      setJobId(j.id);
      setGenOpen(false);
      setLabel("");
    } catch (err) {
      toast.error(err);
    }
  };

  const r = report.data;
  const p = project.data;
  if (!r || !p) return null;
  const tx = text || { executive_summary_md: r.executive_summary_md || "", methodology_md: r.methodology_md || "", conclusion_md: r.conclusion_md || "" };
  const setTx = (k) => (v) => {
    setText({ ...tx, [k]: v });
    reportSave.queue({ [k]: v });
  };
  const pf = (k, toApi = (v) => v || null) => ({
    defaultValue: p[k] || "",
    onChange: (e) => (k !== "name" || e.target.value.trim()) && projectSave.queue({ [k]: toApi(e.target.value) }),
  });
  const saving = [reportSave.state, projectSave.state].find((s) => s.status === "saving" || s.status === "error" || s.status === "dirty") || reportSave.state;

  return (
    <div className="grid h-full grid-cols-[minmax(26rem,1fr)_minmax(24rem,1fr)]">
      <div className="min-h-0 overflow-y-auto border-r border-rule">
        <header className="sticky top-0 z-10 flex flex-col gap-3 bg-canvas px-6 pt-5">
          <div className="flex items-center gap-3">
            <h1 className="flex-1 text-title">Relatório</h1>
            <SaveIndicator state={saving} />
          </div>
          {job && <div><p className="text-label text-ink-2">{job.message || "Gerando PDF…"}</p><Progress value={job.progress} className="mt-1" label="Gerando PDF" /></div>}
          {r.warnings?.length > 0 && (
            <ul className="flex flex-col gap-1 rounded-control bg-surface px-3 py-2 text-body text-warn" aria-label="Avisos antes de gerar">
              {r.warnings.map((w) => <li key={w}>{w}</li>)}
            </ul>
          )}
          <Tabs value={tab} onChange={setTab} tabs={[{ value: "text", label: "Textos" }, { value: "engagement", label: "Dados do teste" }, { value: "options", label: "Modelo e anexos" }, { value: "versions", label: "Versões" }]} />
        </header>

        <div className="flex flex-col gap-5 px-6 pb-16 pt-5">
          {tab === "text" && (
            <>
              <div className="flex flex-col gap-1">
                <MarkdownEditor projectId={pid} label="Sumário executivo" value={tx.executive_summary_md} onChange={setTx("executive_summary_md")} minHeight={200} placeholder="Para gestores: postura de risco, temas mais graves, prioridades." />
                <div><Button size="sm" variant="ghost" icon={Sparkles} loading={exec.isPending} onClick={() => exec.mutate()}>Rascunhar com IA a partir dos achados prontos</Button></div>
              </div>
              <MarkdownEditor projectId={pid} label="Metodologia" value={tx.methodology_md} onChange={setTx("methodology_md")} minHeight={140} placeholder="Abordagem, ferramentas, janelas de teste, limitações." />
              <MarkdownEditor projectId={pid} label="Conclusão" value={tx.conclusion_md} onChange={setTx("conclusion_md")} minHeight={120} />
            </>
          )}
          {tab === "engagement" && (
            <div className="grid grid-cols-2 gap-4">
              <Field label="Nome do projeto" className="col-span-2"><Input {...pf("name", (v) => v)} /></Field>
              <Field label="Cliente"><Input {...pf("client_name")} /></Field>
              <Field label="Tipo de teste">
                <Select {...pf("engagement_type")}>
                  <option value="">Não informado</option>
                  {["external", "internal", "web", "ad", "mixed"].map((x) => <option key={x} value={x}>{t(`engagement.${x}`)}</option>)}
                </Select>
              </Field>
              <Field label="Início"><Input type="date" {...pf("start_date")} /></Field>
              <Field label="Fim"><Input type="date" {...pf("end_date")} /></Field>
              <Field label="Equipe"><Input {...pf("testers")} /></Field>
              <Field label="Classificação" hint="Aparece no rodapé de cada página."><Input {...pf("classification")} placeholder="Confidencial" /></Field>
              <Field label="Idioma do relatório">
                <Select {...pf("report_language", (v) => v)}>
                  <option value="pt-BR">Português (Brasil)</option>
                  <option value="en">English</option>
                </Select>
              </Field>
              <Field label="Escopo" className="col-span-2"><Textarea rows={5} className="font-mono text-[13px]" {...pf("scope_md")} /></Field>
              <Field label="Fora do escopo" className="col-span-2"><Textarea rows={3} className="font-mono text-[13px]" {...pf("out_of_scope_md")} /></Field>
            </div>
          )}
          {tab === "options" && (
            <div className="flex flex-col gap-4">
              <Field label="Template" hint="Edite ou crie templates em Templates de relatório.">
                <Select value={r.template_id || ""} onChange={(e) => {
                  const v = e.target.value || null;
                  qc.setQueryData(qk.report(pid), { ...r, template_id: v });
                  reportSave.queue({ template_id: v });
                }}>
                  {templates.data?.map((x) => <option key={x.id} value={x.is_builtin ? "" : x.id}>{x.name}</option>)}
                </Select>
              </Field>
              {[
                ["include_ports_appendix", "Anexo com portas e serviços por ativo"],
                ["include_checklist_appendix", "Anexo com a cobertura do checklist"],
                ["include_in_review", "Incluir achados em revisão, com marca d’água"],
              ].map(([k, label]) => (
                <Checkbox key={k} label={label} checked={!!r[k]} onChange={(e) => { qc.setQueryData(qk.report(pid), { ...r, [k]: e.target.checked }); reportSave.queue({ [k]: e.target.checked }); }} />
              ))}
            </div>
          )}
          {tab === "versions" && <Versions pid={pid} generating={!!jobId} onGenerate={() => setGenOpen(true)} />}
        </div>
      </div>
      <Preview pid={pid} version={version} />
      <Modal open={genOpen} onClose={() => setGenOpen(false)} title="Gerar PDF" footer={<><Button onClick={() => setGenOpen(false)}>Cancelar</Button><Button variant="primary" type="submit" form="gen-form">Gerar PDF</Button></>}>
        <form id="gen-form" onSubmit={generate} className="flex flex-col gap-3">
          {r.warnings?.length > 0 && <ul className="list-disc pl-5 text-body text-warn">{r.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
          <Field label="Rótulo da versão" hint="Vazio usa a numeração automática (v1, v2…)."><Input autoFocus value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Ex.: v1.0 entrega final" /></Field>
        </form>
      </Modal>
    </div>
  );
}
