import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Network, Plus, ShieldPlus, Sparkles, Table2, Trash2 } from "lucide-react";
import { del, get, patch, post } from "../lib/api";
import { fmtDateTime } from "../lib/format";
import { SEVERITIES, t } from "../lib/i18n";
import { useAIFocus } from "../lib/focus";
import { qk, useAssets, useFindings } from "../lib/queries";
import { useToast } from "../lib/toast";
import { AssetGraph } from "../components/AssetGraph";
import { ImportDropzone } from "../components/ImportDropzone";
import { Markdown } from "../components/Markdown";
import { VirtualTable, useSorted } from "../components/VirtualTable";
import {
  Button, Checkbox, EmptyState, ErrorState, Field, IconButton, Input, Modal, PageHeader, Segmented, Select,
  SeverityChip, SeverityDot, SkeletonRows, StatusText, Textarea, useConfirm,
} from "../components/ui";

const PORT_STATE = { closed: "fechadas", filtered: "filtradas", "open|filtered": "abertas ou filtradas", unfiltered: "não filtradas" };
const RISK_ORDER = { critical: 5, high: 4, medium: 3, low: 2, info: 1 };

function NewAssetModal({ pid, open, onClose }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [f, setF] = useState({ kind: "host", ip_address: "", hostname: "", url: "", os_info: "" });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const create = useMutation({
    mutationFn: () => post(`/projects/${pid}/assets`, Object.fromEntries(Object.entries(f).map(([k, v]) => [k, v || null]))),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["p", pid] });
      toast.success("Ativo adicionado.");
      onClose();
    },
    onError: (e) => toast.error(e),
  });
  return (
    <Modal open={open} onClose={onClose} title="Adicionar ativo" footer={<><Button onClick={onClose}>Cancelar</Button><Button variant="primary" type="submit" form="new-asset" loading={create.isPending}>Adicionar ativo</Button></>}>
      <form id="new-asset" className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
        <Field label="Tipo">
          <Select value={f.kind} onChange={set("kind")}>
            <option value="host">Host</option>
            <option value="web">Aplicação web</option>
            <option value="cloud">Recurso de nuvem</option>
            <option value="other">Outro</option>
          </Select>
        </Field>
        {f.kind === "web" ? (
          <Field label="URL"><Input mono autoFocus value={f.url} onChange={set("url")} placeholder="https://app.cliente.com.br" /></Field>
        ) : (
          <Field label="Endereço IP"><Input mono autoFocus value={f.ip_address} onChange={set("ip_address")} placeholder="10.0.0.5" /></Field>
        )}
        <Field label="Hostname"><Input mono value={f.hostname} onChange={set("hostname")} /></Field>
        <Field label="Sistema operacional"><Input value={f.os_info} onChange={set("os_info")} /></Field>
      </form>
    </Modal>
  );
}

function AssetList({ pid }) {
  const navigate = useNavigate();
  const assets = useAssets(pid);
  const [view, setView] = useState(() => localStorage.getItem("pwncortex.assetsView") || "table");
  const [q, setQ] = useState("");
  const [risk, setRisk] = useState("");
  const [sort, setSort] = useState({ key: "risk", dir: -1 });
  const [adding, setAdding] = useState(false);
  const graph = useQuery({ queryKey: qk.graph(pid), queryFn: () => get(`/projects/${pid}/assets/graph`), enabled: view === "graph" });

  const columns = useMemo(
    () => [
      { key: "label", header: "Ativo", width: "minmax(9rem,1.1fr)", sortable: true, sortValue: (a) => a.ip_address?.split(".").map((x) => x.padStart(3, "0")).join(".") || a.label, render: (a) => <span className="font-mono">{a.label}</span> },
      { key: "hostname", header: "Hostname", width: "minmax(8rem,1.2fr)", sortable: true, sortValue: (a) => a.hostname, render: (a) => <span className="text-ink-2">{a.hostname !== a.label ? a.hostname : ""}</span> },
      { key: "os", header: "Sistema", width: "minmax(8rem,1fr)", render: (a) => <span className="text-ink-2" title={a.os_info}>{a.os_info}</span> },
      { key: "ports", header: "Portas abertas", width: "7rem", sortable: true, sortValue: (a) => a.open_ports, className: "text-right tabular", render: (a) => a.open_ports },
      { key: "risk", header: "Maior severidade", width: "9.5rem", sortable: true, sortValue: (a) => RISK_ORDER[a.risk] || 0, render: (a) => <SeverityDot severity={a.risk} /> },
      { key: "findings", header: "Achados", width: "5.5rem", sortable: true, sortValue: (a) => a.findings_open, className: "text-right tabular", render: (a) => a.findings_open || "" },
      { key: "tags", header: "Tags", width: "minmax(6rem,0.8fr)", render: (a) => <span className="text-ink-2">{[!a.in_scope && "fora do escopo", ...a.tags].filter(Boolean).join(", ")}</span> },
    ],
    [],
  );

  const filtered = useMemo(() => {
    const term = q.trim().toLowerCase();
    return (assets.data || []).filter(
      (a) =>
        (!risk || a.risk === risk) &&
        (!term || [a.label, a.hostname, a.os_info, ...a.tags, ...a.os_info].join(" ").toLowerCase().includes(term)),
    );
  }, [assets.data, q, risk]);
  const rows = useSorted(filtered, sort, columns);

  const changeView = (v) => {
    setView(v);
    localStorage.setItem("pwncortex.assetsView", v);
  };

  return (
    <div className="flex h-full flex-col">
      <PageHeader title="Ativos" sub={assets.data && `${filtered.length} de ${assets.data.length}`}>
        <Input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="IP, hostname ou sistema" aria-label="Buscar ativos" className="w-64" />
        <Select value={risk} onChange={(e) => setRisk(e.target.value)} aria-label="Filtrar por severidade" className="w-52">
          <option value="">Todas as severidades</option>
          {SEVERITIES.map((s) => <option key={s} value={s}>{t(`severity.${s}`)}</option>)}
        </Select>
        <Segmented label="Visualização" value={view} onChange={changeView} options={[{ value: "table", label: "Tabela", icon: Table2 }, { value: "graph", label: "Grafo", icon: Network }]} />
        <Button icon={Plus} onClick={() => setAdding(true)}>Adicionar ativo</Button>
      </PageHeader>
      <div className="min-h-0 flex-1">
        {assets.isPending && <SkeletonRows />}
        {assets.isError && <ErrorState error={assets.error} onRetry={assets.refetch} />}
        {assets.data?.length === 0 && (
          <div className="max-w-2xl px-6">
            <EmptyState title="Nenhum ativo ainda">Importe um scan ou adicione os ativos do escopo à mão.</EmptyState>
            <ImportDropzone pid={pid} />
          </div>
        )}
        {assets.data?.length > 0 && view === "table" && (
          <VirtualTable
            label="Ativos"
            rows={rows}
            columns={columns}
            rowKey={(a) => a.id}
            sort={sort}
            onSort={(key) => setSort((s) => ({ key, dir: s.key === key ? -s.dir : 1 }))}
            onRowClick={(a) => navigate(`/p/${pid}/assets/${a.id}`)}
          />
        )}
        {assets.data?.length > 0 && view === "graph" && graph.data && (
          <div className="relative h-full">
            <AssetGraph elements={graph.data.elements} onOpen={(id) => navigate(`/p/${pid}/assets/${id}`)} />
            <div className="absolute bottom-4 left-4 flex gap-3 rounded-control bg-surface/90 px-3 py-2">
              {SEVERITIES.map((s) => <SeverityDot key={s} severity={s} />)}
              <SeverityDot severity="none" />
            </div>
          </div>
        )}
      </div>
      <NewAssetModal key={adding ? 1 : 0} pid={pid} open={adding} onClose={() => setAdding(false)} />
    </div>
  );
}

function Explanation({ pid, assetId }) {
  const qc = useQueryClient();
  const toast = useToast();
  const key = [...qk.asset(pid, assetId), "explanation"];
  const current = useQuery({ queryKey: key, queryFn: () => get(`/projects/${pid}/assets/${assetId}/explanation`) });
  const run = useMutation({
    mutationFn: () => post(`/projects/${pid}/assets/${assetId}/explain?refresh=true`),
    onSuccess: (r) => qc.setQueryData(key, r),
    onError: (e) => toast.error(e),
  });
  const data = current.data;
  return (
    <section className="flex flex-col gap-2">
      <div className="flex items-center justify-between">
        <h2 className="text-lead">Análise da IA</h2>
        <Button size="sm" icon={Sparkles} loading={run.isPending} onClick={() => run.mutate()}>
          {data ? "Gerar de novo" : "Explicar com IA"}
        </Button>
      </div>
      {run.isPending && <p className="text-body text-ink-3">Analisando serviços e achados… modelos locais podem levar um minuto.</p>}
      {data && !run.isPending && (
        <>
          <p className="text-label text-ink-3">
            Gerada em {fmtDateTime(data.generated_at)}
            {data.stale && <span className="text-warn">. O ativo mudou desde então.</span>}
          </p>
          <Markdown projectId={pid}>{data.explanation}</Markdown>
        </>
      )}
      {!data && !run.isPending && <p className="text-body text-ink-3">Superfície de ataque, caminhos prováveis e o que testar primeiro, a partir dos serviços deste ativo.</p>}
    </section>
  );
}

function AssetDetail({ pid, assetId }) {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const navigate = useNavigate();
  const asset = useQuery({ queryKey: qk.asset(pid, assetId), queryFn: () => get(`/projects/${pid}/assets/${assetId}`) });
  const findings = useFindings(pid, { node_id: assetId });
  const notes = useQuery({ queryKey: [...qk.notes(pid), "node", assetId], queryFn: () => get(`/projects/${pid}/notes`, { node_id: assetId }) });
  const [portForm, setPortForm] = useState(null);
  const a = asset.data;
  useAIFocus(a ? `ativo ${a.label}${a.hostname && a.hostname !== a.label ? ` (${a.hostname})` : ""}` : null);

  const save = async (body) => {
    try {
      const r = await patch(`/projects/${pid}/assets/${assetId}`, body);
      qc.setQueryData(qk.asset(pid, assetId), r);
      qc.invalidateQueries({ queryKey: qk.assets(pid) });
    } catch (e) {
      toast.error(e);
    }
  };

  const remove = async () => {
    if (!(await confirm({ title: `Apagar ${a.label}`, message: "Serviços, vínculos com achados e a análise da IA deste ativo serão apagados.", confirmLabel: "Apagar ativo", danger: true }))) return;
    await del(`/projects/${pid}/assets/${assetId}`).catch(toast.error);
    qc.invalidateQueries({ queryKey: ["p", pid] });
    navigate(`/p/${pid}/assets`);
  };

  const addPort = async (e) => {
    e.preventDefault();
    try {
      await post(`/projects/${pid}/assets/${assetId}/ports`, { ...portForm, port_number: Number(portForm.port_number) });
      setPortForm(null);
      qc.invalidateQueries({ queryKey: qk.asset(pid, assetId) });
      qc.invalidateQueries({ queryKey: qk.assets(pid) });
    } catch (err) {
      toast.error(err);
    }
  };

  const removePort = async (p) => {
    await del(`/projects/${pid}/assets/${assetId}/ports/${p.id}`).catch(toast.error);
    qc.invalidateQueries({ queryKey: qk.asset(pid, assetId) });
  };

  if (asset.isPending) return <SkeletonRows />;
  if (asset.isError) return <ErrorState error={asset.error} onRetry={asset.refetch} />;
  const open = a.ports.filter((p) => p.state === "open");
  const other = a.ports.filter((p) => p.state !== "open");
  const extraports = a.extraports || [];
  const hostScripts = Object.entries(a.host_scripts || {});

  return (
    <div className="pb-16">
      <div className="px-6 pt-4">
        <Link to={`/p/${pid}/assets`} className="inline-flex items-center gap-1 text-body text-ink-2 hover:text-ink">
          <ArrowLeft size={14} aria-hidden /> Ativos
        </Link>
      </div>
      <PageHeader title={<span className="font-mono">{a.label}</span>} sub={[a.hostname !== a.label && a.hostname, a.os_info].filter(Boolean).join(", ")}>
        <Button variant="primary" icon={ShieldPlus} onClick={() => navigate(`/p/${pid}/findings?new=1&asset=${a.id}`)}>Novo achado neste ativo</Button>
        <IconButton icon={Trash2} label="Apagar ativo" onClick={remove} className="hover:text-bad" />
      </PageHeader>

      <div className="flex flex-wrap gap-x-10 gap-y-8 px-6">
        <div className="flex min-w-0 flex-[2_1_28rem] flex-col gap-8">
          <section className="flex flex-col gap-2">
            <div className="flex items-center justify-between">
              <h2 className="text-lead">Serviços</h2>
              <Button size="sm" icon={Plus} onClick={() => setPortForm({ port_number: "", protocol: "tcp", service: "", product: "", version: "" })}>Adicionar porta</Button>
            </div>
            {portForm && (
              <form onSubmit={addPort} className="flex flex-wrap items-end gap-2 rounded-panel border border-rule p-3">
                <Field label="Porta" className="w-24"><Input mono required type="number" min={0} max={65535} autoFocus value={portForm.port_number} onChange={(e) => setPortForm({ ...portForm, port_number: e.target.value })} /></Field>
                <Field label="Protocolo" className="w-24">
                  <Select value={portForm.protocol} onChange={(e) => setPortForm({ ...portForm, protocol: e.target.value })}><option>tcp</option><option>udp</option></Select>
                </Field>
                <Field label="Serviço" className="w-32"><Input value={portForm.service} onChange={(e) => setPortForm({ ...portForm, service: e.target.value })} /></Field>
                <Field label="Produto" className="flex-1"><Input value={portForm.product} onChange={(e) => setPortForm({ ...portForm, product: e.target.value })} /></Field>
                <Field label="Versão" className="w-28"><Input value={portForm.version} onChange={(e) => setPortForm({ ...portForm, version: e.target.value })} /></Field>
                <Button type="submit" variant="primary">Adicionar</Button>
                <Button onClick={() => setPortForm(null)}>Cancelar</Button>
              </form>
            )}
            {open.length === 0 && !portForm && <p className="text-body text-ink-3">Nenhuma porta aberta registrada.</p>}
            <ul className="flex flex-col divide-y divide-rule">
              {open.map((p) => {
                const scripts = Object.entries(p.scripts || {});
                return (
                  <li key={p.id} className="group grid grid-cols-[5.5rem_6.5rem_minmax(0,1fr)_auto] items-baseline gap-x-3 py-2">
                    <span className="font-mono">{p.port_number}/{p.protocol}</span>
                    <span className="truncate text-ink-2">{p.service}</span>
                    <span className="min-w-0 break-words">{[p.product, p.version, p.extrainfo && `(${p.extrainfo})`].filter(Boolean).join(" ")}</span>
                    <IconButton icon={Trash2} size={14} label={`Remover porta ${p.port_number}`} onClick={() => removePort(p)} className="size-6 opacity-0 group-hover:opacity-100 focus:opacity-100" />
                    {p.cpe && <p className="col-start-3 col-end-5 break-all font-mono text-label text-ink-3">{p.cpe}</p>}
                    {scripts.length > 0 && (
                      <details className="col-start-1 col-end-5 mt-1">
                        <summary className="cursor-pointer text-label text-ink-2 hover:text-ink">Saída de {scripts.length} script(s) NSE</summary>
                        {scripts.map(([id, out]) => (
                          <div key={id} className="mt-2">
                            <p className="font-mono text-label text-ink-2">{id}</p>
                            <pre className="mt-1 max-h-72 overflow-auto whitespace-pre-wrap rounded-control border border-rule bg-canvas p-2 font-mono text-[12px] text-ink">{out}</pre>
                          </div>
                        ))}
                      </details>
                    )}
                  </li>
                );
              })}
            </ul>
            {(other.length > 0 || extraports.length > 0) && (
              <p className="text-label text-ink-3">
                {[
                  other.length > 0 && `${other.length} porta(s) filtrada(s) ou fechada(s) registrada(s)`,
                  extraports.length > 0 && `outras ${extraports.map((x) => `${x.count} ${PORT_STATE[x.state] || x.state}`).join(", ")}`,
                ].filter(Boolean).join("; ")}.
              </p>
            )}
            {hostScripts.length > 0 && (
              <details>
                <summary className="cursor-pointer text-label text-ink-2 hover:text-ink">Scripts do host ({hostScripts.length})</summary>
                {hostScripts.map(([id, out]) => (
                  <div key={id} className="mt-2">
                    <p className="font-mono text-label text-ink-2">{id}</p>
                    <pre className="mt-1 max-h-72 overflow-auto whitespace-pre-wrap rounded-control border border-rule bg-canvas p-2 font-mono text-[12px]">{String(out)}</pre>
                  </div>
                ))}
              </details>
            )}
          </section>

          <section className="flex flex-col gap-2">
            <h2 className="text-lead">Achados neste ativo</h2>
            {findings.data?.length === 0 && <p className="text-body text-ink-3">Nenhum achado vinculado.</p>}
            <ul className="flex flex-col divide-y divide-rule">
              {findings.data?.map((f) => (
                <li key={f.id} className="flex items-center gap-3 py-2">
                  <SeverityChip severity={f.severity} />
                  <Link to={`/p/${pid}/findings/${f.id}`} className="min-w-0 flex-1 truncate hover:underline">{f.title}</Link>
                  <StatusText group="remediation" value={f.remediation_status} />
                </li>
              ))}
            </ul>
          </section>

          <Explanation pid={pid} assetId={assetId} />
        </div>

        <div className="flex min-w-0 flex-[1_1_18rem] flex-col gap-6">
          <section className="flex flex-col gap-3">
            <h2 className="text-lead">Dados</h2>
            <Field label="Hostname"><Input mono defaultValue={a.hostname || ""} onBlur={(e) => e.target.value !== (a.hostname || "") && save({ hostname: e.target.value || null })} /></Field>
            <Field label="Sistema operacional"><Input defaultValue={a.os_info || ""} onBlur={(e) => e.target.value !== (a.os_info || "") && save({ os_info: e.target.value || null })} /></Field>
            <Field label="Tags" hint="Separadas por vírgula."><Input defaultValue={a.tags.join(", ")} onBlur={(e) => save({ tags: e.target.value.split(",").map((x) => x.trim()).filter(Boolean) })} /></Field>
            <Checkbox label="Dentro do escopo" checked={a.in_scope} onChange={(e) => save({ in_scope: e.target.checked })} />
            <Field label="Anotações do ativo"><Textarea rows={4} defaultValue={a.notes || ""} onBlur={(e) => e.target.value !== (a.notes || "") && save({ notes: e.target.value })} /></Field>
          </section>
          <section className="flex flex-col gap-2">
            <h2 className="text-lead">Notas vinculadas</h2>
            {notes.data?.length === 0 && <p className="text-body text-ink-3">Notas que citam este ativo aparecem aqui.</p>}
            <ul className="flex flex-col gap-1">
              {notes.data?.map((n) => (
                <li key={n.id}><Link to={`/p/${pid}/notes?id=${n.id}`} className="text-body hover:underline">{n.title}</Link></li>
              ))}
            </ul>
          </section>
        </div>
      </div>
    </div>
  );
}

export function AssetsPage() {
  const { pid, assetId } = useParams();
  return assetId ? <AssetDetail key={assetId} pid={pid} assetId={assetId} /> : <AssetList pid={pid} />;
}
