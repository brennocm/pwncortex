import { useQuery } from "@tanstack/react-query";
import { get } from "./api";

/* Query keys are arrays rooted at the project so one invalidate refreshes a project. */
export const qk = {
  projects: (status) => ["projects", status],
  project: (pid) => ["p", pid],
  assets: (pid) => ["p", pid, "assets"],
  asset: (pid, id) => ["p", pid, "assets", id],
  graph: (pid) => ["p", pid, "graph"],
  findings: (pid, filters) => ["p", pid, "findings", filters || {}],
  finding: (pid, id) => ["p", pid, "finding", id],
  candidates: (pid, status) => ["p", pid, "candidates", status],
  notes: (pid, q) => ["p", pid, "notes", q || ""],
  checklist: (pid) => ["p", pid, "checklist"],
  report: (pid) => ["p", pid, "report"],
  versions: (pid) => ["p", pid, "versions"],
  imports: (pid) => ["p", pid, "imports"],
  jobs: (pid) => ["p", pid, "jobs"],
  chat: (pid) => ["p", pid, "chat"],
  findingTemplates: (q) => ["library", "findings", q || ""],
  reportTemplates: () => ["library", "reports"],
  settings: () => ["settings"],
};

export const useProject = (pid) => useQuery({ queryKey: qk.project(pid), queryFn: () => get(`/projects/${pid}`) });
export const useAssets = (pid) => useQuery({ queryKey: qk.assets(pid), queryFn: () => get(`/projects/${pid}/assets`) });
export const useFindings = (pid, filters) =>
  useQuery({ queryKey: qk.findings(pid, filters), queryFn: () => get(`/projects/${pid}/findings`, filters) });
export const useFindingTemplates = (q) =>
  useQuery({ queryKey: qk.findingTemplates(q), queryFn: () => get("/library/finding-templates", q ? { q } : undefined) });
export const useSettings = () => useQuery({ queryKey: qk.settings(), queryFn: () => get("/settings") });
