import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, ShieldPlus, Trash2 } from "lucide-react";
import { del, get, patch, post } from "../lib/api";
import { fmtDateTime } from "../lib/format";
import { t } from "../lib/i18n";
import { useAutosave } from "../lib/useDebounced";
import { qk, useAssets } from "../lib/queries";
import { useToast } from "../lib/toast";
import { MarkdownEditor } from "../components/MarkdownEditor";
import {
  Button, EmptyState, IconButton, Input, PageHeader, SaveIndicator, Select, SkeletonRows, StatusText, cx, useConfirm,
} from "../components/ui";

function NoteEditor({ pid, note, onChanged }) {
  const toast = useToast();
  const confirm = useConfirm();
  const navigate = useNavigate();
  const assets = useAssets(pid);
  const [title, setTitle] = useState(note.title);
  const [body, setBody] = useState(note.body);
  const { queue, flush, state } = useAutosave(async (data) => {
    await patch(`/projects/${pid}/notes/${note.id}`, data);
    onChanged();
  });

  const promote = async () => {
    await flush();
    try {
      const f = await post(`/projects/${pid}/notes/${note.id}/promote`);
      onChanged(true);
      navigate(`/p/${pid}/findings/${f.id}`);
    } catch (e) {
      toast.error(e);
    }
  };
  const remove = async () => {
    if (!(await confirm({ title: "Apagar nota", message: `“${note.title}” será apagada.`, confirmLabel: "Apagar", danger: true }))) return;
    await del(`/projects/${pid}/notes/${note.id}`).catch(toast.error);
    onChanged(true, true);
  };
  const setField = async (data) => {
    await flush();
    await patch(`/projects/${pid}/notes/${note.id}`, data).catch(toast.error);
    onChanged();
  };

  return (
    <div className="flex flex-col gap-3 px-6 pb-16 pt-5">
      <div className="flex items-center gap-2">
        <Input value={title} onChange={(e) => { setTitle(e.target.value); if (e.target.value.trim()) queue({ title: e.target.value }); }} aria-label="Título da nota" className="h-9 flex-1 text-lead font-medium" />
        <SaveIndicator state={state} />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Select value={note.status} onChange={(e) => setField({ status: e.target.value })} aria-label="Status" className="h-7 w-36">
          {["draft", "verified", "reported"].map((s) => <option key={s} value={s}>{t(`note.${s}`)}</option>)}
        </Select>
        <Select value={note.linked_node_id || ""} onChange={(e) => setField({ linked_node_id: e.target.value ? Number(e.target.value) : null })} aria-label="Ativo vinculado" className="h-7 w-56">
          <option value="">Sem ativo vinculado</option>
          {assets.data?.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
        </Select>
        {note.finding_id ? (
          <Link to={`/p/${pid}/findings/${note.finding_id}`} className="text-body underline">Ver achado criado desta nota</Link>
        ) : (
          <Button size="sm" variant="primary" icon={ShieldPlus} onClick={promote}>Promover a achado</Button>
        )}
        <IconButton icon={Trash2} label="Apagar nota" onClick={remove} className="ml-auto hover:text-bad" />
      </div>
      <MarkdownEditor projectId={pid} value={body} onChange={(v) => { setBody(v); queue({ body: v }); }} minHeight={360} defaultMode="split" placeholder="Comandos, saídas, hipóteses. Cole prints com Ctrl+V." />
      <p className="text-label text-ink-3">Criada em {fmtDateTime(note.created_at)}.</p>
    </div>
  );
}

export function NotesPage() {
  const { pid } = useParams();
  const qc = useQueryClient();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  const notes = useQuery({ queryKey: qk.notes(pid, term), queryFn: () => get(`/projects/${pid}/notes`, term ? { q: term } : undefined) });
  const current = params.get("id");
  const note = notes.data?.find((n) => n.id === current);

  useEffect(() => {
    const id = setTimeout(() => setTerm(q.trim()), 250);
    return () => clearTimeout(id);
  }, [q]);

  const open = (id) => setParams(id ? { id } : {}, { replace: true });
  const create = async () => {
    try {
      const n = await post(`/projects/${pid}/notes`, { title: "Nova nota", body: "" });
      await qc.invalidateQueries({ queryKey: ["p", pid, "notes"] });
      open(n.id);
    } catch (e) {
      toast.error(e);
    }
  };
  const changed = (structural, deleted) => {
    qc.invalidateQueries({ queryKey: ["p", pid, "notes"] });
    if (structural) qc.invalidateQueries({ queryKey: ["p", pid] });
    if (deleted) open(null);
  };

  return (
    <div className="grid h-full grid-cols-[22rem_minmax(0,1fr)]">
      <div className="flex min-h-0 flex-col border-r border-rule">
        <PageHeader title="Notas">
          <Button variant="primary" icon={Plus} onClick={create}>Nova nota</Button>
        </PageHeader>
        <div className="px-4 pb-2">
          <Input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar no título e no texto" aria-label="Buscar notas" />
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {notes.isPending && <SkeletonRows />}
          {notes.data?.length === 0 && (
            <EmptyState title={term ? `Nada com “${term}”` : "Nenhuma nota"}>
              {!term && "Anotações rápidas durante o teste. Arquivos .txt e .md importados também viram notas; /note no assistente cria uma."}
            </EmptyState>
          )}
          <ul>
            {notes.data?.map((n) => (
              <li key={n.id}>
                <button onClick={() => open(n.id)} aria-current={n.id === current} className={cx("block w-full border-b border-rule px-4 py-2 text-left", n.id === current ? "bg-raised" : "hover:bg-surface")}>
                  <span className="block truncate text-body">{n.title}</span>
                  <span className="flex gap-2 text-label">
                    <StatusText group="note" value={n.status} className="text-label" />
                    <span className="text-ink-3">{fmtDateTime(n.updated_at)}</span>
                    {n.finding_id && <span className="text-ink-3">virou achado</span>}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      </div>
      <div className="min-h-0 overflow-y-auto">
        {note ? <NoteEditor key={note.id} pid={pid} note={note} onChanged={changed} /> : <EmptyState title={notes.data?.length ? "Selecione uma nota" : ""} />}
      </div>
    </div>
  );
}
