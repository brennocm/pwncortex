import { plural } from "./format";

export function importSummary(counts = {}) {
  const parts = [];
  if (counts.assets_created) parts.push(plural(counts.assets_created, "ativo novo", "ativos novos"));
  if (counts.assets_updated) parts.push(plural(counts.assets_updated, "ativo atualizado", "ativos atualizados"));
  if (counts.services_created) parts.push(plural(counts.services_created, "serviço novo", "serviços novos"));
  if (counts.candidates_created) parts.push(plural(counts.candidates_created, "candidato para triagem", "candidatos para triagem"));
  if (counts.finding_assets_added) parts.push(plural(counts.finding_assets_added, "ativo somado a achado existente", "ativos somados a achados existentes"));
  return parts.length ? parts.join(", ") : "Nada novo neste arquivo.";
}
