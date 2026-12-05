import { useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Download, Plus, Trash2, Upload } from "lucide-react";
import { api, del, patch, post, upload } from "../lib/api";
import { SEVERITIES, t } from "../lib/i18n";
import { useAutosave } from "../lib/useDebounced";
import { useFindingTemplates } from "../lib/queries";
import { useToast } from "../lib/toast";
import { CvssEditor } from "../components/CvssEditor";
import { MarkdownEditor } from "../components/MarkdownEditor";
import {
  Button, EmptyState, Field, IconButton, Input, PageHeader, SaveIndicator, Select, SeverityChip, SkeletonRows, Textarea, cx, useConfirm,
} from "../components/ui";

function TemplateEditor({ tpl, onChanged, onDeleted }) {
  const confirm = useConfirm();
  const toast = useToast();
  const [d, setD] = useState({
    title: tpl.title, cwe: tpl.cwe || "", tags: tpl.tags.join(", "), references: tpl.references.join("\n"),
    summary_md: tpl.summary_md || "", description_md: tpl.description_md || "", impact_md: tpl.impact_md || "", recommendation_md: tpl.recommendation_md || "",
  });
  const { queue, flush, state } = useAutosave(async (data) => onChanged(await patch(`/library/finding-templates/${tpl.id}`, data)));
  const set = (k, toApi = (v) => v) => (vOrE) => {
    const v = vOrE?.target ? vOrE.target.value : vOrE;
    setD({ ...d, [k]: v });
    if (k === "title" && !v.trim()) return;
    queue({ [k]: toApi(v) });
  };
  const split = (s) => s.split(/[\n,]/).map((x) => x.trim()).filter(Boolean);
  const saveNow = async (data) => {
    await flush();
    try {
      onChanged(await patch(`/library/finding-templates/${tpl.id}`, data));
    } catch (e) {
      toast.error(e);
    }
  };
  const remove = async () => {
    if (!(await confirm({ title: `Apagar “${tpl.title}”`, message: "Achados já criados com este template não são afetados.", confirmLabel: "Apagar template", danger: true }))) return;
    await del(`/library/finding-templates/${tpl.id}`).catch(toast.error);
    onDeleted();
  };

  return (
    <div className="flex max-w-5xl flex-col gap-5 px-6 pb-16 pt-5">
      <div className="flex items-start gap-3">
        <textarea value={d.title} onChange={set("title")} rows={1} aria-label="Título do template" className="min-w-0 flex-1 resize-none bg-transparent text-title font-semibold text-ink [field-sizing:content] focus:outline-none" />
        <SaveIndicator state={state} />
        <IconButton icon={Trash2} label="Apagar template" onClick={remove} className="hover:text-bad" />
      </div>
      <CvssEditor value={tpl.cvss_vector} onChange={(v) => saveNow({ cvss_vector: v })} />
      {!tpl.cvss_vector && (
        <Field label="Severidade" className="w-44">
          <Select value={tpl.severity} onChange={(e) => saveNow({ severity: e.target.value })}>
            {SEVERITIES.map((s) => <option key={s} value={s}>{t(`severity.${s}`)}</option>)}
          </Select>
        </Field>
      )}
      <div className="grid gap-4 md:grid-cols-3">
        <Field label="CWE"><Input mono value={d.cwe} onChange={set("cwe", (v) => v || null)} /></Field>
        <Field label="Tags" hint="Ajudam a sugestão automática na triagem."><Input value={d.tags} onChange={set("tags", split)} /></Field>
        <Field label="Idioma">
          <Select value={tpl.language} onChange={(e) => saveNow({ language: e.target.value })}>
            <option value="pt-BR">Português (Brasil)</option>
            <option value="en">English</option>
          </Select>
        </Field>
      </div>
      <Field label="Referências" hint="Uma URL por linha."><Textarea rows={3} className="font-mono text-[13px]" value={d.references} onChange={set("references", split)} /></Field>
      <MarkdownEditor label="Resumo" value={d.summary_md} onChange={set("summary_md")} minHeight={60} />
      <MarkdownEditor label="Descrição" value={d.description_md} onChange={set("description_md")} minHeight={160} />
      <MarkdownEditor label="Impacto" value={d.impact_md} onChange={set("impact_md")} minHeight={100} />
      <MarkdownEditor label="Recomendação" value={d.recommendation_md} onChange={set("recommendation_md")} minHeight={120} />
    </div>
  );
}

export function FindingLibraryPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const templates = useFindingTemplates();
  const [q, setQ] = useState("");
  const [current, setCurrent] = useState(null);
  const file = useRef(null);
  const shown = useMemo(() => {
    const term = q.trim().toLowerCase();
    return (templates.data || []).filter((x) => !term || `${x.title} ${x.tags.join(" ")} ${x.cwe || ""}`.toLowerCase().includes(term));
  }, [templates.data, q]);
  const tpl = templates.data?.find((x) => x.id === current);
  const refresh = () => qc.invalidateQueries({ queryKey: ["library", "findings"] });

  const create = async () => {
    try {
      const x = await post("/library/finding-templates", { title: "Novo template", severity: "medium" });
      await refresh();
      setCurrent(x.id);
    } catch (e) {
      toast.error(e);
    }
  };
  const exportAll = async () => {
    const r = await api.get("/library/finding-templates/export", { responseType: "blob" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(r.data);
    a.download = "pwncortex-templates.json";
    a.click();
    URL.revokeObjectURL(a.href);
  };
  const importFile = async (f) => {
    try {
      const r = await upload("/library/finding-templates/import", f);
      toast.success(`${r.created} template(s) importado(s).`);
      if (r.errors?.length) toast.error(`${r.errors.length} item(ns) ignorado(s): ${r.errors[0]}`);
      refresh();
    } catch (e) {
      toast.error(e);
    }
  };

  return (
    <div className="grid h-full grid-cols-[24rem_minmax(0,1fr)]">
      <div className="flex min-h-0 flex-col border-r border-rule">
        <PageHeader title="Biblioteca de achados">
          <Button variant="primary" icon={Plus} onClick={create}>Novo</Button>
        </PageHeader>
        <div className="flex gap-1 px-4 pb-2">
          <Input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Título, tag ou CWE" aria-label="Buscar templates" />
          <IconButton icon={Upload} label="Importar JSON" onClick={() => file.current.click()} />
          <IconButton icon={Download} label="Exportar todos em JSON" onClick={exportAll} />
          <input ref={file} type="file" accept=".json" hidden onChange={(e) => e.target.files[0] && importFile(e.target.files[0])} />
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {templates.isPending && <SkeletonRows />}
          {templates.data?.length === 0 && <EmptyState title="Biblioteca vazia">Salve um achado como template ou importe um JSON.</EmptyState>}
          <ul>
            {shown.map((x) => (
              <li key={x.id}>
                <button onClick={() => setCurrent(x.id)} aria-current={x.id === current} className={cx("flex w-full items-center gap-2 border-b border-rule px-4 py-2 text-left", x.id === current ? "bg-raised" : "hover:bg-surface")}>
                  <SeverityChip severity={x.severity} className="shrink-0" />
                  <span className="truncate text-body">{x.title}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      </div>
      <div className="min-h-0 overflow-y-auto">
        {tpl ? (
          <TemplateEditor key={tpl.id} tpl={tpl} onChanged={(x) => qc.setQueryData(["library", "findings", ""], (xs) => xs?.map((y) => (y.id === x.id ? x : y)))} onDeleted={() => { setCurrent(null); refresh(); }} />
        ) : (
          <EmptyState title="Selecione um template">Os templates guardam o texto padrão de achados recorrentes. Na triagem, o PwnCortex sugere o template mais parecido.</EmptyState>
        )}
      </div>
    </div>
  );
}
