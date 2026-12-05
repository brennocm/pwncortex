import { useMemo, useState } from "react";
import CodeMirror from "@uiw/react-codemirror";
import { markdown, markdownLanguage } from "@codemirror/lang-markdown";
import { EditorView } from "@codemirror/view";
import { Columns2, Eye, PenLine } from "lucide-react";
import { upload } from "../lib/api";
import { useToast } from "../lib/toast";
import { Markdown } from "./Markdown";
import { cx } from "./ui";

export const editorTheme = EditorView.theme(
  {
    "&": { backgroundColor: "var(--canvas)", color: "var(--ink)", fontSize: "13px" },
    ".cm-content": { fontFamily: "'JetBrains Mono', monospace", caretColor: "var(--signal)", padding: "8px 0" },
    ".cm-line": { padding: "0 10px" },
    "&.cm-focused": { outline: "none" },
    ".cm-cursor": { borderLeftColor: "var(--signal)" },
    "&.cm-focused .cm-selectionBackground, .cm-selectionBackground, ::selection": {
      backgroundColor: "var(--signal-soft) !important",
    },
    ".cm-gutters": { backgroundColor: "var(--canvas)", color: "var(--ink-3)", border: "none" },
    ".cm-activeLine": { backgroundColor: "transparent" },
    ".cm-placeholder": { color: "var(--ink-3)" },
  },
  { dark: true },
);

/** Upload pasted or dropped images as attachments and insert their Markdown. */
function attachmentHandlers(projectId, toast) {
  const handle = (files, view, pos) => {
    const images = [...files].filter((f) => f.type.startsWith("image/"));
    if (!images.length || !projectId) return false;
    images.forEach(async (file) => {
      const marker = `![Enviando ${file.name || "imagem"}…]()`;
      view.dispatch({ changes: { from: pos, insert: marker } });
      try {
        const att = await upload(`/projects/${projectId}/attachments`, file);
        const doc = view.state.doc.toString();
        const at = doc.indexOf(marker);
        if (at >= 0) view.dispatch({ changes: { from: at, to: at + marker.length, insert: att.markdown } });
      } catch (e) {
        const doc = view.state.doc.toString();
        const at = doc.indexOf(marker);
        if (at >= 0) view.dispatch({ changes: { from: at, to: at + marker.length, insert: "" } });
        toast.error(e);
      }
    });
    return true;
  };
  return EditorView.domEventHandlers({
    paste(e, view) {
      if (handle(e.clipboardData?.files || [], view, view.state.selection.main.head)) e.preventDefault();
    },
    drop(e, view) {
      const pos = view.posAtCoords({ x: e.clientX, y: e.clientY }) ?? view.state.selection.main.head;
      if (handle(e.dataTransfer?.files || [], view, pos)) e.preventDefault();
    },
  });
}

/**
 * Markdown field with write / split / preview modes. Pasting or dropping a
 * screenshot uploads it to the project and inserts `![](attachment:id)`.
 */
export function MarkdownEditor({ value, onChange, projectId, label, placeholder, minHeight = 140, defaultMode = "write" }) {
  const toast = useToast();
  const [mode, setMode] = useState(defaultMode);
  const extensions = useMemo(
    () => [markdown({ base: markdownLanguage }), EditorView.lineWrapping, editorTheme, attachmentHandlers(projectId, toast)],
    [projectId, toast],
  );
  const modes = [
    { value: "write", icon: PenLine, label: "Escrever" },
    { value: "split", icon: Columns2, label: "Lado a lado" },
    { value: "preview", icon: Eye, label: "Prévia" },
  ];
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center justify-between">
        {label && <span className="text-label font-medium text-ink-2">{label}</span>}
        <div className="ml-auto flex gap-0.5" role="radiogroup" aria-label={`Modo de ${label || "edição"}`}>
          {modes.map((m) => (
            <button
              key={m.value}
              role="radio"
              aria-checked={mode === m.value}
              title={m.label}
              aria-label={m.label}
              onClick={() => setMode(m.value)}
              className={cx("grid size-6 place-items-center rounded-chip", mode === m.value ? "bg-raised text-ink" : "text-ink-3 hover:text-ink")}
            >
              <m.icon size={13} aria-hidden />
            </button>
          ))}
        </div>
      </div>
      <div className={cx("grid overflow-hidden rounded-control border border-rule focus-within:border-signal", mode === "split" && "grid-cols-2")}>
        {mode !== "preview" && (
          <CodeMirror
            value={value || ""}
            onChange={onChange}
            extensions={extensions}
            theme="none"
            placeholder={placeholder}
            aria-label={label}
            basicSetup={{ lineNumbers: false, foldGutter: false, highlightActiveLine: false, highlightActiveLineGutter: false }}
            minHeight={`${minHeight}px`}
          />
        )}
        {mode !== "write" && (
          <div className={cx("overflow-auto bg-surface px-3 py-2", mode === "split" && "border-l border-rule")} style={{ minHeight }}>
            {value ? <Markdown projectId={projectId}>{value}</Markdown> : <p className="text-ink-3">Nada para mostrar.</p>}
          </div>
        )}
      </div>
    </div>
  );
}
