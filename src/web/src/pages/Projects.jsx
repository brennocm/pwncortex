import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, ArchiveRestore, Plus, Trash2 } from "lucide-react";
import { del, get, patch, post } from "../lib/api";
import { fmtDate } from "../lib/format";
import { t } from "../lib/i18n";
import { qk } from "../lib/queries";
import { useToast } from "../lib/toast";
import { SeverityBar } from "../components/SeverityBar";
import {
  Button, EmptyState, ErrorState, Field, IconButton, Input, Modal, PageHeader, Segmented, Select,
  SkeletonRows, Textarea, useConfirm,
} from "../components/ui";

const STEPS = ["Projeto e cliente", "Período e tipo", "Escopo"];

function NewProjectModal({ open, onClose }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const toast = useToast();
  const [step, setStep] = useState(0);
  const [f, setF] = useState({ name: "", client_name: "", report_language: "pt-BR", engagement_type: "", start_date: "", end_date: "", testers: "", scope_md: "", out_of_scope_md: "" });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const create = useMutation({
    mutationFn: () =>
      post("/projects", Object.fromEntries(Object.entries(f).map(([k, v]) => [k, v === "" ? null : v]))),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ["projects"] });
      onClose();
      navigate(`/p/${p.id}`);
    },
    onError: (e) => toast.error(e),
  });
  const last = step === STEPS.length - 1;

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Novo projeto"
      footer={
        <>
          {step > 0 && <Button onClick={() => setStep(step - 1)}>Voltar</Button>}
          {!last && (
            <Button variant="ghost" onClick={() => create.mutate()} disabled={!f.name.trim()}>
              Criar agora
            </Button>
          )}
          <Button
            variant="primary"
            type="submit"
            form="new-project"
            loading={create.isPending}
            disabled={!f.name.trim()}
          >
            {last ? "Criar projeto" : "Continuar"}
          </Button>
        </>
      }
    >
      <ol className="mb-4 flex gap-4 text-label">
        {STEPS.map((s, i) => (
          <li key={s} className={i === step ? "text-ink" : "text-ink-3"} aria-current={i === step ? "step" : undefined}>
            {i + 1}. {s}
          </li>
        ))}
      </ol>
      <form
        id="new-project"
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (last) create.mutate();
          else setStep(step + 1);
        }}
      >
        {step === 0 && (
          <>
            <Field label="Nome do projeto">
              <Input autoFocus required value={f.name} onChange={set("name")} placeholder="Ex.: Pentest externo 2027 Q1" />
            </Field>
            <Field label="Cliente">
              <Input value={f.client_name} onChange={set("client_name")} />
            </Field>
            <Field label="Idioma do relatório">
              <Select value={f.report_language} onChange={set("report_language")}>
                <option value="pt-BR">Português (Brasil)</option>
                <option value="en">English</option>
              </Select>
            </Field>
          </>
        )}
        {step === 1 && (
          <>
            <Field label="Tipo de teste">
              <Select autoFocus value={f.engagement_type} onChange={set("engagement_type")}>
                <option value="">Não informado</option>
                {["external", "internal", "web", "ad", "mixed"].map((x) => (
                  <option key={x} value={x}>{t(`engagement.${x}`)}</option>
                ))}
              </Select>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Início"><Input type="date" value={f.start_date} onChange={set("start_date")} /></Field>
              <Field label="Fim"><Input type="date" value={f.end_date} onChange={set("end_date")} /></Field>
            </div>
            <Field label="Equipe" hint="Nomes como devem aparecer no relatório.">
              <Input value={f.testers} onChange={set("testers")} />
            </Field>
          </>
        )}
        {step === 2 && (
          <>
            <Field label="Escopo" hint="Markdown. Faixas de IP, domínios, aplicações.">
              <Textarea autoFocus rows={5} value={f.scope_md} onChange={set("scope_md")} className="font-mono text-[13px]" />
            </Field>
            <Field label="Fora do escopo">
              <Textarea rows={3} value={f.out_of_scope_md} onChange={set("out_of_scope_md")} className="font-mono text-[13px]" />
            </Field>
          </>
        )}
      </form>
    </Modal>
  );
}

export function ProjectsPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const [status, setStatus] = useState("active");
  const [q, setQ] = useState("");
  const [creating, setCreating] = useState(false);
  const projects = useQuery({ queryKey: qk.projects(status), queryFn: () => get("/projects", { status }) });

  const shown = useMemo(() => {
    const term = q.trim().toLowerCase();
    return (projects.data || []).filter((p) => !term || `${p.name} ${p.client_name || ""}`.toLowerCase().includes(term));
  }, [projects.data, q]);

  const archive = async (p) => {
    const next = p.status === "archived" ? "active" : "archived";
    try {
      await patch(`/projects/${p.id}`, { status: next });
      qc.invalidateQueries({ queryKey: ["projects"] });
      toast.success(next === "archived" ? `${p.name} arquivado.` : `${p.name} reativado.`);
    } catch (e) {
      toast.error(e);
    }
  };

  const remove = async (p) => {
    const ok = await confirm({
      title: `Apagar ${p.name}`,
      message: "Ativos, achados, evidências, anexos, imports e versões do relatório deste projeto serão apagados de vez.",
      confirmLabel: "Apagar projeto",
      danger: true,
    });
    if (!ok) return;
    try {
      await del(`/projects/${p.id}`);
      qc.invalidateQueries({ queryKey: ["projects"] });
      toast.success(`${p.name} apagado.`);
    } catch (e) {
      toast.error(e);
    }
  };

  return (
    <div className="h-full overflow-y-auto">
      <PageHeader title="Projetos">
        <Input type="search" placeholder="Buscar por nome ou cliente" value={q} onChange={(e) => setQ(e.target.value)} className="w-64" aria-label="Buscar projetos" />
        <Segmented label="Situação" value={status} onChange={setStatus} options={[{ value: "active", label: "Ativos" }, { value: "archived", label: "Arquivados" }]} />
        <Button variant="primary" icon={Plus} onClick={() => setCreating(true)}>Novo projeto</Button>
      </PageHeader>

      {projects.isPending && <SkeletonRows />}
      {projects.isError && <ErrorState error={projects.error} onRetry={projects.refetch} />}
      {projects.data && shown.length === 0 && (
        q ? (
          <EmptyState title={`Nenhum projeto com “${q}”.`} />
        ) : status === "active" ? (
          <EmptyState title="Nenhum projeto ativo" action={<Button variant="primary" icon={Plus} onClick={() => setCreating(true)}>Novo projeto</Button>}>
            Crie um projeto por engagement. Depois importe os scans e registre os achados.
          </EmptyState>
        ) : (
          <EmptyState title="Nenhum projeto arquivado" />
        )
      )}

      {shown.length > 0 && (
        <table className="w-full text-body">
          <thead className="sticky top-0 bg-canvas text-left text-label text-ink-3">
            <tr className="border-b border-rule">
              <th className="px-6 py-2 font-medium">Projeto</th>
              <th className="px-3 py-2 font-medium">Período</th>
              <th className="w-56 px-3 py-2 font-medium">Achados</th>
              <th className="w-40 px-3 py-2 font-medium">Checklist</th>
              <th className="w-24 px-3 py-2"><span className="sr-only">Ações</span></th>
            </tr>
          </thead>
          <tbody>
            {shown.map((p) => {
              const s = p.stats;
              const total = Object.values(s.findings || {}).reduce((a, b) => a + b, 0);
              return (
                <tr key={p.id} className="group border-b border-rule hover:bg-surface">
                  <td className="max-w-0 px-6 py-3">
                    <Link to={`/p/${p.id}`} className="block truncate font-medium text-ink hover:underline">{p.name}</Link>
                    <span className="block truncate text-label text-ink-3">
                      {[p.client_name, p.engagement_type && t(`engagement.${p.engagement_type}`)].filter(Boolean).join(", ") || "Sem cliente"}
                    </span>
                  </td>
                  <td className="whitespace-nowrap px-3 py-3 text-ink-2 tabular">
                    {p.start_date ? `${fmtDate(p.start_date)} a ${fmtDate(p.end_date) || "…"}` : "—"}
                  </td>
                  <td className="px-3 py-3">
                    <div className="flex items-center gap-2">
                      <SeverityBar counts={s.findings} className="flex-1" />
                      <span className="w-8 text-right text-ink-2 tabular">{total}</span>
                    </div>
                    {s.candidates_pending > 0 && (
                      <span className="text-label text-signal">{s.candidates_pending} na triagem</span>
                    )}
                  </td>
                  <td className="px-3 py-3 text-ink-2 tabular">
                    {s.progress}%<span className="text-ink-3"> ({s.checklist_done}/{s.checklist_total})</span>
                  </td>
                  <td className="px-3 py-3">
                    <div className="flex justify-end opacity-60 group-hover:opacity-100 group-focus-within:opacity-100">
                      <IconButton icon={p.status === "archived" ? ArchiveRestore : Archive} label={p.status === "archived" ? "Reativar" : "Arquivar"} onClick={() => archive(p)} />
                      <IconButton icon={Trash2} label="Apagar projeto" onClick={() => remove(p)} className="hover:text-bad" />
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      <NewProjectModal key={creating ? "open" : "closed"} open={creating} onClose={() => setCreating(false)} />
    </div>
  );
}
