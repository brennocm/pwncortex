import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, patch, post, upload } from "../lib/api";
import { fmtDateTime } from "../lib/format";
import { SEVERITIES, t } from "../lib/i18n";
import { qk, useSettings } from "../lib/queries";
import { useToast } from "../lib/toast";
import { Button, Checkbox, Field, Input, PageHeader, Segmented, Select, SkeletonRows } from "../components/ui";

function Section({ title, children, intro }) {
  return (
    <section className="grid gap-4 border-t border-rule py-6 md:grid-cols-[16rem_minmax(0,36rem)]">
      <div>
        <h2 className="text-lead">{title}</h2>
        {intro && <p className="mt-1 text-body text-ink-2">{intro}</p>}
      </div>
      <div className="flex flex-col gap-4">{children}</div>
    </section>
  );
}

function AISection({ s, save }) {
  const toast = useToast();
  const [provider, setProvider] = useState(s.llm_provider);
  const [ollamaModel, setOllamaModel] = useState(s.ollama_model);
  const [orModel, setOrModel] = useState(s.openrouter_model);
  const [key, setKey] = useState("");
  const models = useQuery({ queryKey: ["ollama-models"], queryFn: () => get("/settings/ollama-models"), enabled: provider === "ollama", retry: false });
  const test = useMutation({
    mutationFn: () => post("/settings/llm-test", { llm_provider: provider, ollama_model: ollamaModel, openrouter_model: orModel, openrouter_api_key: key || undefined }),
    onSuccess: (r) => (r.ok ? toast.success(r.message) : toast.error(r.message)),
    onError: (e) => toast.error(e),
  });
  const list = models.data?.models || [];

  return (
    <Section title="Assistente de IA" intro="Ollama roda na sua máquina; nada sai da rede. OpenRouter envia o contexto do projeto para um provedor externo.">
      <Segmented label="Provedor" value={provider} onChange={setProvider} options={[{ value: "ollama", label: "Ollama (local)" }, { value: "openrouter", label: "OpenRouter" }]} />
      {provider === "ollama" ? (
        <Field label="Modelo" hint={models.isError ? "Não foi possível listar os modelos do Ollama. Confira se o container está rodando." : list.length === 0 && models.isSuccess ? "Nenhum modelo instalado. Rode: docker compose exec ollama ollama pull qwen2.5:3b" : undefined}>
          {list.length ? (
            <Select value={ollamaModel} onChange={(e) => setOllamaModel(e.target.value)}>
              {!list.includes(ollamaModel) && <option value={ollamaModel}>{ollamaModel} (não instalado)</option>}
              {list.map((m) => <option key={m} value={m}>{m}</option>)}
            </Select>
          ) : (
            <Input mono value={ollamaModel} onChange={(e) => setOllamaModel(e.target.value)} />
          )}
        </Field>
      ) : (
        <>
          <Field label="Modelo"><Input mono value={orModel} onChange={(e) => setOrModel(e.target.value)} /></Field>
          <Field label="Chave de API" hint={s.openrouter_api_key_set ? "Há uma chave salva (cifrada). Preencha só para trocar." : "Guardada cifrada no banco. Nunca volta para o navegador."}>
            <Input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder={s.openrouter_api_key_set ? "••••••••" : "sk-or-…"} />
          </Field>
          {s.offline && <p className="text-body text-warn">O modo offline está ativo: o OpenRouter fica bloqueado.</p>}
        </>
      )}
      <Field label="Tempo máximo de resposta (segundos)" className="w-72">
        <Input type="number" min={10} max={600} defaultValue={s.llm_timeout} onBlur={(e) => Number(e.target.value) !== s.llm_timeout && save({ llm_timeout: Number(e.target.value) })} />
      </Field>
      <div className="flex gap-2">
        <Button variant="primary" onClick={() => save({ llm_provider: provider, ollama_model: ollamaModel, openrouter_model: orModel, ...(key ? { openrouter_api_key: key } : {}) }, "Configuração de IA salva.").then(() => setKey(""))}>
          Salvar
        </Button>
        <Button loading={test.isPending} onClick={() => test.mutate()}>Testar conexão</Button>
      </div>
    </Section>
  );
}

function EnrichmentSection({ s, save }) {
  const toast = useToast();
  const qc = useQueryClient();
  const [nvdKey, setNvdKey] = useState("");
  const kevFile = useRef(null);
  const kev = useMutation({
    mutationFn: async () => {
      let job = await post("/enrichment/kev/update");
      while (job.status === "queued" || job.status === "running") {
        await new Promise((r) => setTimeout(r, 1000));
        job = await get(`/jobs/${job.id}`);
      }
      if (job.status === "failed") throw new Error(job.error);
      return job.result;
    },
    onSuccess: (r) => {
      toast.success(`Catálogo KEV atualizado: ${r.entries} CVEs.`);
      qc.invalidateQueries({ queryKey: qk.settings() });
    },
    onError: (e) => toast.error(e.response ? e : e.message),
  });
  const uploadKev = async (f) => {
    try {
      const r = await upload("/enrichment/kev/upload", f);
      toast.success(`Catálogo KEV importado: ${r.entries} CVEs.`);
      qc.invalidateQueries({ queryKey: qk.settings() });
    } catch (e) {
      toast.error(e);
    }
  };

  return (
    <Section title="Enriquecimento" intro="CVEs do NVD a partir das versões dos serviços, CVEs exploradas ativamente (CISA KEV) e probabilidade de exploração (EPSS).">
      <Checkbox
        label={s.offline_forced ? "Modo offline (forçado por PWNCORTEX_OFFLINE)" : "Modo offline: nenhuma chamada à internet"}
        checked={s.offline}
        disabled={s.offline_forced}
        onChange={(e) => save({ offline: e.target.checked }, e.target.checked ? "Modo offline ativado." : "Modo offline desativado.")}
      />
      <Checkbox label="Buscar CVEs no NVD automaticamente após cada import" checked={s.auto_enrich} onChange={(e) => save({ auto_enrich: e.target.checked })} />
      <Checkbox label="Consultar EPSS" checked={s.epss_enabled} onChange={(e) => save({ epss_enabled: e.target.checked })} />
      <div className="grid grid-cols-2 gap-4">
        <Field label="Severidade mínima do NVD" hint="CVEs abaixo disso não viram candidatos.">
          <Select value={s.nvd_min_severity} onChange={(e) => save({ nvd_min_severity: e.target.value })}>
            {SEVERITIES.map((x) => <option key={x} value={x}>{t(`severity.${x}`)}</option>)}
          </Select>
        </Field>
        <Field label="Severidade mínima dos imports" hint="Achados de scanner abaixo disso são ignorados.">
          <Select value={s.import_min_severity} onChange={(e) => save({ import_min_severity: e.target.value })}>
            {SEVERITIES.map((x) => <option key={x} value={x}>{t(`severity.${x}`)}</option>)}
          </Select>
        </Field>
      </div>
      <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); save({ nvd_api_key: nvdKey }, nvdKey ? "Chave do NVD salva." : "Chave do NVD removida.").then(() => setNvdKey("")); }}>
        <Field label="Chave de API do NVD" className="flex-1" hint={s.nvd_api_key_set ? "Há uma chave salva. Envie vazio para remover." : "Opcional. Sem chave, o NVD limita a 5 consultas a cada 30 s."}>
          <Input type="password" autoComplete="off" value={nvdKey} onChange={(e) => setNvdKey(e.target.value)} />
        </Field>
        <Button type="submit">Salvar chave</Button>
      </form>
      <div className="flex flex-col gap-2">
        <p className="text-body">
          Catálogo KEV: {s.kev_entries ? `${s.kev_entries.toLocaleString("pt-BR")} CVEs, atualizado em ${fmtDateTime(s.kev_updated_at)}` : "não carregado"}.
        </p>
        <div className="flex gap-2">
          <Button loading={kev.isPending} disabled={s.offline} onClick={() => kev.mutate()}>Baixar da CISA</Button>
          <Button onClick={() => kevFile.current.click()}>Importar arquivo JSON</Button>
          <input ref={kevFile} type="file" accept=".json" hidden onChange={(e) => e.target.files[0] && uploadKev(e.target.files[0])} />
        </div>
      </div>
    </Section>
  );
}

function PasswordSection() {
  const toast = useToast();
  const [f, setF] = useState({ current_password: "", new_password: "", confirm: "" });
  const mismatch = f.confirm && f.confirm !== f.new_password;
  const change = useMutation({
    mutationFn: () => post("/auth/password", { current_password: f.current_password, new_password: f.new_password }),
    onSuccess: () => {
      toast.success("Senha alterada. As outras sessões foram encerradas.");
      setF({ current_password: "", new_password: "", confirm: "" });
    },
    onError: (e) => toast.error(e),
  });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  return (
    <Section title="Senha do operador" intro="Trocar a senha encerra todas as outras sessões.">
      <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); if (!mismatch) change.mutate(); }}>
        <Field label="Senha atual"><Input type="password" autoComplete="current-password" value={f.current_password} onChange={set("current_password")} required /></Field>
        <Field label="Nova senha" hint="Pelo menos 10 caracteres."><Input type="password" autoComplete="new-password" minLength={10} value={f.new_password} onChange={set("new_password")} required /></Field>
        <Field label="Repita a nova senha" error={mismatch ? "As senhas não conferem." : undefined}><Input type="password" autoComplete="new-password" value={f.confirm} onChange={set("confirm")} required /></Field>
        <div><Button type="submit" variant="primary" loading={change.isPending} disabled={mismatch || f.new_password.length < 10}>Trocar senha</Button></div>
      </form>
    </Section>
  );
}

export function SettingsPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const settings = useSettings();
  const save = async (data, message) => {
    try {
      const s = await patch("/settings", data);
      qc.setQueryData(qk.settings(), s);
      if (message) toast.success(message);
    } catch (e) {
      toast.error(e);
      throw e;
    }
  };
  const safeSave = (data, message) => save(data, message).catch(() => {});

  return (
    <div className="h-full overflow-y-auto pb-16">
      <PageHeader title="Configurações" />
      <div className="px-6">
        {settings.isPending && <SkeletonRows />}
        {settings.data && (
          <>
            <AISection key={settings.data.llm_provider} s={settings.data} save={safeSave} />
            <EnrichmentSection s={settings.data} save={safeSave} />
            <PasswordSection />
          </>
        )}
      </div>
    </div>
  );
}
