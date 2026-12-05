/* Interface strings. pt-BR is the default; en mirrors the keys. */
const pt = {
  severity: { critical: "Crítica", high: "Alta", medium: "Média", low: "Baixa", info: "Informativa", none: "Sem achados" },
  workflow: { draft: "Rascunho", in_review: "Em revisão", ready: "Pronto" },
  remediation: { open: "Aberto", fixed: "Corrigido", accepted_risk: "Risco aceito", false_positive: "Falso positivo" },
  checklist: { pending: "Pendente", in_progress: "Em andamento", done: "Feito", "n/a": "Não se aplica" },
  note: { draft: "Rascunho", verified: "Verificada", reported: "Reportada" },
  engagement: { external: "Externo", internal: "Interno", web: "Aplicação web", ad: "Active Directory", mixed: "Misto" },
  candidate: { pending: "Pendente", accepted: "Aceito", merged: "Mesclado", discarded: "Descartado", deferred: "Adiado" },
  job: { queued: "Na fila", running: "Rodando", done: "Concluído", failed: "Falhou" },
  source: {
    manual: "Manual", nmap: "Nmap", nessus: "Nessus", nuclei: "Nuclei", burp: "Burp", openvas: "OpenVAS",
    nvd: "NVD", ai: "IA", legacy: "Versão anterior", template: "Template", note: "Anotação", masscan: "masscan",
    csv: "CSV", pwncortex: "PwnCortex",
  },
};

const en = {
  severity: { critical: "Critical", high: "High", medium: "Medium", low: "Low", info: "Info", none: "No findings" },
  workflow: { draft: "Draft", in_review: "In review", ready: "Ready" },
  remediation: { open: "Open", fixed: "Fixed", accepted_risk: "Accepted risk", false_positive: "False positive" },
  checklist: { pending: "Pending", in_progress: "In progress", done: "Done", "n/a": "N/A" },
  note: { draft: "Draft", verified: "Verified", reported: "Reported" },
  engagement: { external: "External", internal: "Internal", web: "Web application", ad: "Active Directory", mixed: "Mixed" },
  candidate: { pending: "Pending", accepted: "Accepted", merged: "Merged", discarded: "Discarded", deferred: "Deferred" },
  job: { queued: "Queued", running: "Running", done: "Done", failed: "Failed" },
  source: pt.source,
};

const dicts = { "pt-BR": pt, en };
const stored = () => {
  try {
    return globalThis.localStorage?.getItem?.("pwncortex.lang");
  } catch {
    return null;
  }
};
let lang = stored() || "pt-BR";

export function setLang(l) {
  lang = dicts[l] ? l : "pt-BR";
  try {
    localStorage.setItem("pwncortex.lang", lang);
  } catch {
    /* storage unavailable: keep the choice for this session only */
  }
}

/** t("severity.high") → "Alta". Unknown keys fall back to the last segment. */
export function t(key) {
  const parts = key.split(".");
  let cur = dicts[lang];
  for (const p of parts) cur = cur?.[p];
  return typeof cur === "string" ? cur : parts[parts.length - 1];
}

export const SEVERITIES = ["critical", "high", "medium", "low", "info"];
export const WORKFLOWS = ["draft", "in_review", "ready"];
export const REMEDIATIONS = ["open", "fixed", "accepted_risk", "false_positive"];
