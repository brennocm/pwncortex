import { Link, useParams } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { DatabaseZap, Undo2 } from "lucide-react";
import { get, post } from "../lib/api";
import { fmtDate, fmtDateTime, plural } from "../lib/format";
import { WORKFLOWS } from "../lib/i18n";
import { importSummary } from "../lib/importSummary";
import { qk, useAssets, useFindings, useProject, useSettings } from "../lib/queries";
import { useToast } from "../lib/toast";
import { ImportDropzone } from "../components/ImportDropzone";
import { SeverityBar } from "../components/SeverityBar";
import { Button, IconButton, PageHeader, SeverityDot, StatusText, useConfirm } from "../components/ui";

function Section({ title, children, aside }) {
  return (
    <section className="flex flex-col gap-3">
      <div className="flex items-baseline justify-between">
        <h2 className="text-lead">{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}

function NextSteps({ pid, project, findings, assets }) {
  const s = project.stats;
  const steps = [];
  if (!assets.length) steps.push({ text: "Importe um scan ou cadastre os ativos do escopo.", to: null });
  if (s.candidates_pending) steps.push({ text: `${plural(s.candidates_pending, "candidato aguarda", "candidatos aguardam")} triagem.`, to: `/p/${pid}/triage` });
  const noEvidence = findings.filter((f) => f.evidence_count === 0 && f.remediation_status === "open").length;
  if (noEvidence) steps.push({ text: `${plural(noEvidence, "achado sem evidência", "achados sem evidência")}.`, to: `/p/${pid}/findings` });
  const noAsset = findings.filter((f) => f.assets.length === 0).length;
  if (noAsset) steps.push({ text: `${plural(noAsset, "achado sem ativo vinculado", "achados sem ativo vinculado")}.`, to: `/p/${pid}/findings` });
  const drafts = findings.filter((f) => f.workflow_status !== "ready").length;
  if (drafts) steps.push({ text: `${plural(drafts, "achado ainda não está pronto", "achados ainda não estão prontos")} e ficarão fora do relatório.`, to: `/p/${pid}/findings` });
  if (!project.start_date || !project.client_name) steps.push({ text: "Preencha cliente e período do teste para a capa do relatório.", to: `/p/${pid}/report` });
  if (!steps.length) steps.push({ text: "Tudo pronto. Gere a versão do relatório.", to: `/p/${pid}/report` });
  return (
    <ul className="flex flex-col divide-y divide-rule rounded-panel border border-rule">
      {steps.map((x) => (
        <li key={x.text} className="px-3 py-2 text-body">
          {x.to ? <Link to={x.to} className="text-ink hover:underline">{x.text}</Link> : <span className="text-ink">{x.text}</span>}
        </li>
      ))}
    </ul>
  );
}

export function OverviewPage() {
  const { pid } = useParams();
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const project = useProject(pid);
  const findings = useFindings(pid, {});
  const assets = useAssets(pid);
  const settings = useSettings();
  const imports = useQuery({ queryKey: qk.imports(pid), queryFn: () => get(`/projects/${pid}/imports`) });

  const enrich = useMutation({
    mutationFn: async (kind) => {
      let job = await post(`/projects/${pid}/enrich/${kind}`);
      while (job.status === "queued" || job.status === "running") {
        await new Promise((r) => setTimeout(r, 1000));
        job = await get(`/jobs/${job.id}`);
      }
      return job;
    },
    onSuccess: (job, kind) => {
      if (job.status === "failed") return toast.error(job.error);
      const r = job.result || {};
      toast.success(
        kind === "nvd"
          ? `NVD: ${plural(r.cpes || 0, "versão consultada", "versões consultadas")}, ${plural(r.candidates_created || 0, "candidato novo", "candidatos novos")}.`
          : `EPSS atualizado para ${plural(r.updated || 0, "CVE", "CVEs")}.`,
      );
      qc.invalidateQueries({ queryKey: ["p", pid] });
    },
    onError: (e) => toast.error(e),
  });

  const undo = async (imp) => {
    const ok = await confirm({
      title: `Desfazer import de ${imp.filename}`,
      message: "Remove os ativos, serviços e candidatos que vieram só deste arquivo. Achados já aceitos permanecem, sem os ativos deste import.",
      confirmLabel: "Desfazer import",
      danger: true,
    });
    if (!ok) return;
    try {
      await post(`/projects/${pid}/imports/${imp.id}/undo`);
      qc.invalidateQueries({ queryKey: ["p", pid] });
      toast.success(`Import de ${imp.filename} desfeito.`);
    } catch (e) {
      toast.error(e);
    }
  };

  const p = project.data;
  if (!p) return null;
  const fs = findings.data || [];
  const byWorkflow = Object.fromEntries(WORKFLOWS.map((w) => [w, fs.filter((f) => f.workflow_status === w).length]));
  const topAssets = [...(assets.data || [])].filter((a) => a.findings_open > 0).sort((a, b) => b.findings_open - a.findings_open).slice(0, 6);
  const offline = settings.data?.offline;

  return (
    <div className="pb-16">
      <PageHeader
        title={p.name}
        sub={[p.client_name, p.start_date && `${fmtDate(p.start_date)} a ${fmtDate(p.end_date) || "…"}`].filter(Boolean).join(", ") || undefined}
      >
        <Button icon={DatabaseZap} loading={enrich.isPending && enrich.variables === "nvd"} disabled={offline || enrich.isPending} title={offline ? "Modo offline ativo" : undefined} onClick={() => enrich.mutate("nvd")}>
          Buscar CVEs no NVD
        </Button>
        {settings.data?.epss_enabled && (
          <Button loading={enrich.isPending && enrich.variables === "epss"} disabled={offline || enrich.isPending} onClick={() => enrich.mutate("epss")}>
            Atualizar EPSS
          </Button>
        )}
      </PageHeader>

      <div className="flex flex-wrap gap-x-10 gap-y-8 px-6">
        <div className="flex min-w-0 flex-[2_1_28rem] flex-col gap-8">
          <Section title="Achados abertos" aside={<Link to={`/p/${pid}/findings`} className="text-body text-ink-2 hover:text-ink hover:underline">Ver achados</Link>}>
            <SeverityBar counts={p.stats.findings} showLegend />
            <dl className="flex gap-6 text-body">
              {WORKFLOWS.map((w) => (
                <div key={w} className="flex gap-1.5">
                  <dt><StatusText group="workflow" value={w} /></dt>
                  <dd className="font-medium tabular">{byWorkflow[w]}</dd>
                </div>
              ))}
            </dl>
          </Section>

          <Section title="Importar">
            <ImportDropzone pid={pid} />
          </Section>

          <Section title="Ativos com mais achados">
            {topAssets.length === 0 ? (
              <p className="text-body text-ink-3">Nenhum ativo com achado aberto.</p>
            ) : (
              <table className="w-full text-body">
                <tbody>
                  {topAssets.map((a) => (
                    <tr key={a.id} className="border-b border-rule last:border-0">
                      <td className="py-1.5"><Link to={`/p/${pid}/assets/${a.id}`} className="font-mono hover:underline">{a.label}</Link></td>
                      <td className="py-1.5 text-ink-2">{a.hostname !== a.label && a.hostname}</td>
                      <td className="py-1.5"><SeverityDot severity={a.risk} /></td>
                      <td className="py-1.5 text-right tabular">{plural(a.findings_open, "achado", "achados")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Section>
        </div>

        <div className="flex min-w-0 flex-[1_1_18rem] flex-col gap-8">
          <Section title="Próximos passos">
            {findings.data && assets.data && <NextSteps pid={pid} project={p} findings={fs} assets={assets.data} />}
          </Section>
          <Section title="Imports">
            {imports.data?.length === 0 && <p className="text-body text-ink-3">Nenhum arquivo importado.</p>}
            <ul className="flex flex-col gap-3">
              {imports.data?.slice(0, 12).map((imp) => (
                <li key={imp.id} className="flex gap-2">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-body" title={imp.filename}>{imp.filename}</p>
                    <p className="text-label text-ink-3">
                      {imp.importer_label}, {fmtDateTime(imp.created_at)}
                      {imp.status === "failed" && <span className="text-bad">, falhou</span>}
                    </p>
                    {imp.status === "done" && <p className="text-label text-ink-2">{importSummary(imp.counts)}</p>}
                    {imp.status === "undone" && <p className="text-label text-ink-3">Desfeito</p>}
                  </div>
                  {imp.status === "done" && <IconButton icon={Undo2} label={`Desfazer import de ${imp.filename}`} onClick={() => undo(imp)} />}
                </li>
              ))}
            </ul>
          </Section>
        </div>
      </div>
    </div>
  );
}
