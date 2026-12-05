import { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { FileUp } from "lucide-react";
import { get, upload } from "../lib/api";
import { importSummary } from "../lib/importSummary";
import { useToast } from "../lib/toast";
import { Progress, cx } from "./ui";

const ACCEPT = ".xml,.nessus,.json,.jsonl,.csv,.txt,.md,.log";

async function waitJob(jobId, onProgress) {
  for (;;) {
    const j = await get(`/jobs/${jobId}`);
    onProgress(j);
    if (j.status === "done" || j.status === "failed") return j;
    await new Promise((r) => setTimeout(r, 800));
  }
}

/**
 * Drop scan files (Nmap, Nessus, Nuclei, Burp, OpenVAS, masscan, CSV) or text
 * notes. Each file becomes an import job; the result lands in Triage.
 */
export function ImportDropzone({ pid, compact = false, onImported }) {
  const qc = useQueryClient();
  const toast = useToast();
  const input = useRef(null);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState([]);

  const setStatus = (name, patch) => setBusy((xs) => xs.map((x) => (x.name === name ? { ...x, ...patch } : x)));

  const importFile = async (file, force = false) => {
    setBusy((xs) => [...xs.filter((x) => x.name !== file.name), { name: file.name, progress: 0, message: "Enviando" }]);
    try {
      const started = await upload(`/projects/${pid}/imports`, file, { force: force ? "true" : undefined }, (p) =>
        setStatus(file.name, { progress: Math.round(p / 3), message: "Enviando" }),
      );
      if (started.note_id) {
        toast.success(`${file.name}: virou uma nota.`);
        qc.invalidateQueries({ queryKey: ["p", pid, "notes"] });
      } else {
        const job = await waitJob(started.job_id, (j) =>
          setStatus(file.name, { progress: 33 + Math.round((j.progress || 0) * 0.67), message: j.message || "Processando" }),
        );
        if (job.status === "failed") toast.error(`${file.name}: ${job.error}`);
        else toast.success(`${file.name} (${started.importer}): ${importSummary(job.result?.counts || job.result)}`);
      }
      qc.invalidateQueries({ queryKey: ["p", pid] });
      onImported?.();
    } catch (e) {
      if (e.response?.status === 409) {
        toast.info(e.response.data.detail, {
          action: { label: "Importar de novo", onClick: () => importFile(file, true) },
          duration: 12000,
        });
      } else toast.error(e);
    } finally {
      setBusy((xs) => xs.filter((x) => x.name !== file.name));
    }
  };

  const onFiles = (files) => [...files].forEach((f) => importFile(f));

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        onFiles(e.dataTransfer.files);
      }}
      className={cx(
        "rounded-panel border border-dashed transition-colors duration-150",
        over ? "border-signal bg-signal-soft/30" : "border-rule-strong",
        compact ? "px-3 py-2" : "px-4 py-5",
      )}
    >
      <input ref={input} type="file" multiple accept={ACCEPT} hidden onChange={(e) => onFiles(e.target.files)} />
      <div className={cx("flex gap-3", compact ? "items-center" : "items-start")}>
        <FileUp size={compact ? 16 : 20} className="mt-0.5 shrink-0 text-ink-2" aria-hidden />
        <div className="min-w-0 flex-1">
          <p className="text-body">
            Arraste arquivos de scan aqui ou{" "}
            <button className="font-medium text-signal underline-offset-2 hover:underline" onClick={() => input.current.click()}>
              escolha no computador
            </button>
          </p>
          {!compact && (
            <p className="mt-1 text-label text-ink-3">
              Nmap XML, Nessus, Nuclei JSONL, Burp, OpenVAS, masscan JSON e CSV. Arquivos .txt e .md viram notas.
            </p>
          )}
        </div>
      </div>
      {busy.length > 0 && (
        <ul className="mt-3 flex flex-col gap-2">
          {busy.map((b) => (
            <li key={b.name}>
              <div className="flex justify-between text-label">
                <span className="truncate text-ink">{b.name}</span>
                <span className="text-ink-3">{b.message}</span>
              </div>
              <Progress value={b.progress} className="mt-1" label={`Importando ${b.name}`} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
