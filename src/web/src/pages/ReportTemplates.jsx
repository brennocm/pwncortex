import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import CodeMirror from "@uiw/react-codemirror";
import { html as htmlLang } from "@codemirror/lang-html";
import { css as cssLang } from "@codemirror/lang-css";
import { EditorView } from "@codemirror/view";
import { Copy, ImagePlus, Play, Trash2 } from "lucide-react";
import { api, blobError, del, get, patch, post, upload } from "../lib/api";
import { fmtSize } from "../lib/format";
import { qk } from "../lib/queries";
import { useToast } from "../lib/toast";
import { editorTheme } from "../components/MarkdownEditor";
import { Button, EmptyState, IconButton, Input, PageHeader, SaveIndicator, Select, Tabs, cx, useConfirm } from "../components/ui";
import { useAutosave } from "../lib/useDebounced";

function TemplateWorkbench({ tpl, onChanged, onDeleted, onDuplicated }) {
  const toast = useToast();
  const confirm = useConfirm();
  const projects = useQuery({ queryKey: qk.projects("active"), queryFn: () => get("/projects", { status: "active" }) });
  const [tab, setTab] = useState("html");
  const [html, setHtml] = useState(tpl.html);
  const [css, setCss] = useState(tpl.css);
  const [name, setName] = useState(tpl.name);
  const [projectId, setProjectId] = useState("");
  const [preview, setPreview] = useState({ url: null, error: null, loading: false });
  const renderSeq = useRef(0);
  const shownUrl = useRef(null);
  useEffect(() => () => shownUrl.current && URL.revokeObjectURL(shownUrl.current), []);
  const assetInput = useRef(null);
  const readOnly = tpl.is_builtin;
  const { queue, state } = useAutosave(async (data) => onChanged(await patch(`/library/report-templates/${tpl.id}`, data)));
  const ext = useMemo(() => [tab === "css" ? cssLang() : htmlLang(), EditorView.lineWrapping, editorTheme, EditorView.editable.of(!readOnly)], [tab, readOnly]);

  useEffect(() => {
    if (!projectId && projects.data?.length) setProjectId(projects.data[0].id);
  }, [projects.data, projectId]);

  const render = async () => {
    if (!projectId) return toast.info("Crie um projeto para pré-visualizar o template com dados reais.");
    const mine = ++renderSeq.current;
    setPreview((p) => ({ ...p, loading: true }));
    try {
      const r = await api.post(`/library/report-templates/${tpl.id}/preview`, { project_id: projectId, html, css }, { responseType: "blob" });
      const url = URL.createObjectURL(r.data);
      if (mine !== renderSeq.current) return URL.revokeObjectURL(url);
      setPreview((p) => {
        if (p.url) URL.revokeObjectURL(p.url);
        shownUrl.current = url;
        return { url, error: null, loading: false, blocked: Number(r.headers["x-blocked-urls"] || 0), omitted: Number(r.headers["x-preview-omitted"] || 0) };
      });
    } catch (e) {
      if (mine !== renderSeq.current) return;
      const msg = (await blobError(e)) || "Falha ao renderizar.";
      setPreview((p) => ({ ...p, error: msg, loading: false }));
    }
  };

  const remove = async () => {
    if (!(await confirm({ title: `Apagar ${tpl.name}`, message: "Projetos que usam este template voltam para o padrão.", confirmLabel: "Apagar template", danger: true }))) return;
    await del(`/library/report-templates/${tpl.id}`).catch(toast.error);
    onDeleted();
  };
  const duplicate = async () => {
    try {
      onDuplicated(await post(`/library/report-templates/${tpl.id}/duplicate`));
    } catch (e) {
      toast.error(e);
    }
  };
  const addAsset = async (file) => {
    try {
      onChanged(await upload(`/library/report-templates/${tpl.id}/assets`, file, { name: file.name }));
      toast.success(`Use {{ asset('${file.name}') }} no HTML.`);
    } catch (e) {
      toast.error(e);
    }
  };

  return (
    <div className="grid h-full grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <div className="flex min-h-0 flex-col border-r border-rule">
        <div className="flex items-center gap-2 px-4 pb-2 pt-4">
          <Input value={name} readOnly={readOnly} onChange={(e) => { setName(e.target.value); e.target.value.trim() && queue({ name: e.target.value }); }} aria-label="Nome do template" className="flex-1 font-medium" />
          <SaveIndicator state={state} />
          <Button size="sm" icon={Copy} onClick={duplicate}>Duplicar</Button>
          {!readOnly && <IconButton icon={Trash2} label="Apagar template" onClick={remove} className="hover:text-bad" />}
        </div>
        {readOnly && <p className="px-4 pb-2 text-label text-ink-3">O template padrão é somente leitura. Duplique para personalizar.</p>}
        <Tabs className="px-4" value={tab} onChange={setTab} tabs={[{ value: "html", label: "HTML (Jinja)" }, { value: "css", label: "CSS" }, { value: "assets", label: "Imagens", count: tpl.assets.length }]} />
        <div className="min-h-0 flex-1 overflow-auto">
          {tab !== "assets" ? (
            <CodeMirror
              value={tab === "html" ? html : css}
              onChange={(v) => {
                if (tab === "html") { setHtml(v); queue({ html: v }); } else { setCss(v); queue({ css: v }); }
              }}
              extensions={ext}
              theme="none"
              basicSetup={{ foldGutter: true }}
              aria-label={tab === "html" ? "HTML do template" : "CSS do template"}
            />
          ) : (
            <div className="flex flex-col gap-3 p-4">
              <p className="text-body text-ink-2">Logotipos e imagens do template. No HTML, use <code className="font-mono text-ink">{"{{ asset('logo.png') }}"}</code>.</p>
              <ul className="flex flex-col divide-y divide-rule">
                {tpl.assets.map((a) => (
                  <li key={a.id} className="flex justify-between py-1.5 text-body"><span className="font-mono">{a.name}</span><span className="text-ink-3">{fmtSize(a.size)}</span></li>
                ))}
              </ul>
              {!readOnly && (
                <>
                  <input ref={assetInput} type="file" accept="image/png,image/jpeg,image/webp,image/gif" hidden onChange={(e) => e.target.files[0] && addAsset(e.target.files[0])} />
                  <div><Button icon={ImagePlus} onClick={() => assetInput.current.click()}>Enviar imagem</Button></div>
                </>
              )}
            </div>
          )}
        </div>
        <details className="border-t border-rule px-4 py-2 text-label text-ink-2">
          <summary className="cursor-pointer">Variáveis disponíveis</summary>
          <p className="mt-1 leading-relaxed">
            <code className="font-mono">project</code> (name, client_name, engagement_type, start_date, end_date, testers, classification, scope, out_of_scope), <code className="font-mono">report</code> (executive_summary, methodology, conclusion), <code className="font-mono">findings</code> (title, severity, severity_label, severity_color, cvss_score, cvss_vector, summary, description, impact, recommendation, assets, evidences, references, kev), <code className="font-mono">stats</code> (counts, total, assets_total, assets_affected, chart), <code className="font-mono">assets</code>, <code className="font-mono">checklist</code>, <code className="font-mono">generated_at</code>, <code className="font-mono">version_label</code>, <code className="font-mono">t()</code> para textos traduzidos e <code className="font-mono">asset()</code> para imagens do template. Campos Markdown já chegam como HTML sanitizado. Recursos externos (http, file) são bloqueados.
          </p>
        </details>
      </div>
      <div className="flex min-h-0 flex-col">
        <div className="flex items-center gap-2 border-b border-rule px-4 py-2">
          <Select value={projectId} onChange={(e) => setProjectId(e.target.value)} aria-label="Projeto usado na prévia" className="h-7 flex-1">
            {projects.data?.length === 0 && <option value="">Nenhum projeto</option>}
            {projects.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
          <Button size="sm" variant="primary" icon={Play} loading={preview.loading} onClick={render}>Renderizar</Button>
        </div>
        {preview.error && <pre className="whitespace-pre-wrap border-b border-rule px-4 py-2 font-mono text-label text-bad">{preview.error}</pre>}
        {preview.blocked > 0 && <p className="border-b border-rule px-4 py-2 text-label text-warn">{preview.blocked} recurso(s) externo(s) bloqueado(s).</p>}
        {preview.omitted > 0 && <p className="border-b border-rule px-4 py-2 text-label text-ink-2">Prévia com os 10 primeiros achados; {preview.omitted} ficaram de fora.</p>}
        <div className="min-h-0 flex-1 bg-[#525659]">
          {preview.url ? <iframe title="Prévia do template" src={preview.url} className="h-full w-full border-0" /> : <p className="p-6 text-body text-ink-2">Escolha um projeto e renderize para ver o PDF.</p>}
        </div>
      </div>
    </div>
  );
}

export function ReportTemplatesPage() {
  const qc = useQueryClient();
  const templates = useQuery({ queryKey: qk.reportTemplates(), queryFn: () => get("/library/report-templates") });
  const [current, setCurrent] = useState(null);
  const tpl = templates.data?.find((x) => x.id === current) || templates.data?.[0];
  const update = (x) => qc.setQueryData(qk.reportTemplates(), (xs) => xs.map((y) => (y.id === x.id ? x : y)));

  return (
    <div className="flex h-full flex-col">
      <PageHeader title="Templates de relatório" sub="HTML e CSS com Jinja, renderizados em PDF pelo WeasyPrint.">
        <Select value={tpl?.id || ""} onChange={(e) => setCurrent(e.target.value)} aria-label="Template" className="w-72">
          {templates.data?.map((x) => <option key={x.id} value={x.id}>{x.name}{x.is_builtin ? " (padrão)" : ""}</option>)}
        </Select>
      </PageHeader>
      <div className={cx("min-h-0 flex-1 border-t border-rule")}>
        {tpl ? (
          <TemplateWorkbench
            key={tpl.id}
            tpl={tpl}
            onChanged={update}
            onDeleted={() => { setCurrent(null); qc.invalidateQueries({ queryKey: qk.reportTemplates() }); }}
            onDuplicated={(x) => { qc.setQueryData(qk.reportTemplates(), (xs) => [...xs, x]); setCurrent(x.id); }}
          />
        ) : (
          templates.isSuccess && <EmptyState title="Nenhum template" />
        )}
      </div>
    </div>
  );
}
