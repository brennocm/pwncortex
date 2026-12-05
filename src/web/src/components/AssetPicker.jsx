import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { get } from "../lib/api";
import { qk, useAssets } from "../lib/queries";
import { Button, Input, Modal, cx } from "./ui";

/** Pick assets (and optionally one port each) to link to a finding. */
export function AssetPicker({ pid, open, onClose, onPick, exclude = [], title = "Vincular ativos" }) {
  const assets = useAssets(pid);
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState({});
  const excluded = useMemo(() => new Set(exclude.map((x) => `${x.node_id}|${x.port_id || ""}`)), [exclude]);

  const shown = useMemo(() => {
    const term = q.trim().toLowerCase();
    return (assets.data || []).filter((a) => !term || `${a.label} ${a.hostname || ""}`.toLowerCase().includes(term)).slice(0, 300);
  }, [assets.data, q]);

  const toggle = (a) =>
    setPicked((p) => {
      const n = { ...p };
      if (n[a.id] !== undefined) delete n[a.id];
      else n[a.id] = "";
      return n;
    });

  const refs = Object.entries(picked).map(([node_id, port_id]) => ({ node_id: Number(node_id), port_id: port_id ? Number(port_id) : null }));

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={title}
      width="36rem"
      footer={
        <>
          <span className="mr-auto self-center text-label text-ink-3">{refs.length} selecionado(s)</span>
          <Button onClick={onClose}>Cancelar</Button>
          <Button variant="primary" disabled={!refs.length} onClick={() => onPick(refs)}>Vincular</Button>
        </>
      }
    >
      <Input type="search" autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filtrar por IP, URL ou hostname" aria-label="Filtrar ativos" />
      <ul className="mt-3 flex max-h-[50vh] flex-col overflow-y-auto">
        {assets.data?.length === 0 && <li className="py-4 text-body text-ink-3">O projeto ainda não tem ativos.</li>}
        {shown.map((a) => (
          <PickerRow key={a.id} pid={pid} a={a} on={picked[a.id] !== undefined} port={picked[a.id]} disabled={excluded.has(`${a.id}|`)}
            onToggle={() => toggle(a)} onPort={(v) => setPicked({ ...picked, [a.id]: v })} />
        ))}
      </ul>
    </Modal>
  );
}

/* The asset list omits ports; load them only for checked rows. */
function PickerRow({ pid, a, on, port, disabled, onToggle, onPort }) {
  const detail = useQuery({ queryKey: qk.asset(pid, a.id), queryFn: () => get(`/projects/${pid}/assets/${a.id}`), enabled: on && a.open_ports > 0 });
  const openPorts = (detail.data?.ports || []).filter((p) => p.state === "open");
  return (
    <li className={cx("flex items-center gap-3 rounded-control px-2 py-1.5", on && "bg-raised")}>
      <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2.5">
        <input type="checkbox" className="size-4" checked={on} onChange={onToggle} disabled={disabled} />
        <span className="truncate font-mono text-body">{a.label}</span>
        {a.hostname && a.hostname !== a.label && <span className="truncate text-label text-ink-3">{a.hostname}</span>}
      </label>
      {on && openPorts.length > 0 && (
        <select aria-label={`Porta de ${a.label}`} value={port} onChange={(e) => onPort(e.target.value)} className="h-7 rounded-control border border-rule bg-canvas px-1.5 font-mono text-label">
          <option value="">Ativo inteiro</option>
          {openPorts.map((p) => <option key={p.id} value={p.id}>{p.port_number}/{p.protocol} {p.service || ""}</option>)}
        </select>
      )}
    </li>
  );
}
