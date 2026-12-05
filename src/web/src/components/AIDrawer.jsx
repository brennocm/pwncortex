import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Eraser, SendHorizontal, X } from "lucide-react";
import { del, get, post } from "../lib/api";
import { qk } from "../lib/queries";
import { useToast } from "../lib/toast";
import { useConfirm, IconButton, Textarea, cx } from "./ui";
import { Markdown } from "./Markdown";

/**
 * Project assistant. `/note texto` saves a draft note instead of calling the model.
 * The open finding or asset goes along as context.
 */
export function AIDrawer({ pid, open, onClose, focus }) {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const [text, setText] = useState("");
  const list = useRef(null);
  const input = useRef(null);
  const chat = useQuery({ queryKey: qk.chat(pid), queryFn: () => get(`/projects/${pid}/chat`), enabled: open });

  const send = useMutation({
    mutationFn: async (content) => {
      const note = /^\/note\s+([\s\S]+)/.exec(content);
      if (note) {
        const body = note[1].trim();
        await post(`/projects/${pid}/notes`, { title: body.split("\n")[0].slice(0, 120), body });
        return { note: true };
      }
      return post(`/projects/${pid}/chat`, { content, focus: focus || undefined });
    },
    onSuccess: (r) => {
      setText("");
      if (r.note) {
        toast.success("Nota salva como rascunho.");
        qc.invalidateQueries({ queryKey: ["p", pid, "notes"] });
      } else {
        qc.setQueryData(qk.chat(pid), (old) => [...(old || []), ...r]);
      }
    },
    onError: (e) => toast.error(e),
  });

  useEffect(() => {
    if (open) setTimeout(() => input.current?.focus(), 0);
  }, [open]);

  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight });
  }, [chat.data, send.isPending]);

  const clear = async () => {
    if (!(await confirm({ title: "Limpar conversa", message: "O histórico do assistente neste projeto será apagado.", confirmLabel: "Limpar", danger: true }))) return;
    await del(`/projects/${pid}/chat`);
    qc.setQueryData(qk.chat(pid), []);
  };

  const submit = (e) => {
    e?.preventDefault();
    const v = text.trim();
    if (v && !send.isPending) send.mutate(v);
  };

  if (!open) return null;
  return (
    <aside
      aria-label="Assistente de IA"
      className="flex h-full w-[26rem] shrink-0 flex-col border-l border-rule bg-surface"
    >
      <header className="flex items-center gap-1 border-b border-rule px-3 py-2">
        <h2 className="flex-1 text-body font-semibold">Assistente</h2>
        <IconButton icon={Eraser} label="Limpar conversa" onClick={clear} />
        <IconButton icon={X} label="Fechar assistente (Ctrl J)" onClick={onClose} />
      </header>
      {focus && (
        <p className="border-b border-rule px-3 py-1.5 text-label text-ink-3">
          Contexto: <span className="text-ink-2">{focus}</span>
        </p>
      )}
      <div ref={list} className="flex-1 overflow-y-auto px-3 py-3">
        {chat.data?.length === 0 && !send.isPending && (
          <div className="text-body text-ink-2">
            <p>Pergunte sobre os ativos, serviços e achados deste projeto. O que estiver aberto na tela vai junto como contexto.</p>
            <p className="mt-2">
              <code className="font-mono text-ink">/note texto</code> salva uma nota sem chamar o modelo.
            </p>
          </div>
        )}
        <ol className="flex flex-col gap-3">
          {chat.data?.map((m) => (
            <li key={m.id} className={cx(m.role === "user" ? "ml-8 rounded-panel bg-raised px-3 py-2" : "")}>
              {m.role === "user" ? (
                <p className="whitespace-pre-wrap text-body">{m.content}</p>
              ) : (
                <Markdown projectId={pid}>{m.content}</Markdown>
              )}
            </li>
          ))}
          {send.isPending && (
            <li className="flex flex-col gap-2">
              <p className="ml-8 whitespace-pre-wrap rounded-panel bg-raised px-3 py-2 text-body">{send.variables}</p>
              <p className="text-body text-ink-3">Pensando… modelos locais podem levar um minuto.</p>
            </li>
          )}
        </ol>
      </div>
      <form onSubmit={submit} className="flex items-end gap-2 border-t border-rule p-3">
        <Textarea
          ref={input}
          rows={3}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) submit(e);
          }}
          placeholder="Mensagem ou /note texto. Enter envia, Shift+Enter quebra linha."
          aria-label="Mensagem para o assistente"
          className="resize-none"
        />
        <IconButton type="submit" icon={SendHorizontal} label="Enviar" disabled={!text.trim() || send.isPending} className="text-signal" />
      </form>
    </aside>
  );
}
