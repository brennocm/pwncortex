/* CVSS base metrics, in vector order, with pt-BR names. */
export const METRICS = {
  "3.1": [
    ["AV", "Vetor de ataque", [["N", "Rede"], ["A", "Rede adjacente"], ["L", "Local"], ["P", "Físico"]]],
    ["AC", "Complexidade", [["L", "Baixa"], ["H", "Alta"]]],
    ["PR", "Privilégios exigidos", [["N", "Nenhum"], ["L", "Baixos"], ["H", "Altos"]]],
    ["UI", "Interação do usuário", [["N", "Nenhuma"], ["R", "Exigida"]]],
    ["S", "Escopo", [["U", "Inalterado"], ["C", "Alterado"]]],
    ["C", "Confidencialidade", [["H", "Alta"], ["L", "Baixa"], ["N", "Nenhuma"]]],
    ["I", "Integridade", [["H", "Alta"], ["L", "Baixa"], ["N", "Nenhuma"]]],
    ["A", "Disponibilidade", [["H", "Alta"], ["L", "Baixa"], ["N", "Nenhuma"]]],
  ],
  "4.0": [
    ["AV", "Vetor de ataque", [["N", "Rede"], ["A", "Rede adjacente"], ["L", "Local"], ["P", "Físico"]]],
    ["AC", "Complexidade", [["L", "Baixa"], ["H", "Alta"]]],
    ["AT", "Requisitos de ataque", [["N", "Nenhum"], ["P", "Presentes"]]],
    ["PR", "Privilégios exigidos", [["N", "Nenhum"], ["L", "Baixos"], ["H", "Altos"]]],
    ["UI", "Interação do usuário", [["N", "Nenhuma"], ["P", "Passiva"], ["A", "Ativa"]]],
    ["VC", "Confidencialidade (sistema vulnerável)", [["H", "Alta"], ["L", "Baixa"], ["N", "Nenhuma"]]],
    ["VI", "Integridade (sistema vulnerável)", [["H", "Alta"], ["L", "Baixa"], ["N", "Nenhuma"]]],
    ["VA", "Disponibilidade (sistema vulnerável)", [["H", "Alta"], ["L", "Baixa"], ["N", "Nenhuma"]]],
    ["SC", "Confidencialidade (sistemas subsequentes)", [["H", "Alta"], ["L", "Baixa"], ["N", "Nenhuma"]]],
    ["SI", "Integridade (sistemas subsequentes)", [["H", "Alta"], ["L", "Baixa"], ["N", "Nenhuma"]]],
    ["SA", "Disponibilidade (sistemas subsequentes)", [["H", "Alta"], ["L", "Baixa"], ["N", "Nenhuma"]]],
  ],
};

/** "CVSS:3.1/AV:N/..." → { version, values: {AV: "N"}, extra: ["E:F"] } */
export function parseVector(vector) {
  if (!vector) return null;
  const parts = vector.trim().split("/");
  const m = /^CVSS:(3\.[01]|4\.0)$/.exec(parts[0] || "");
  if (!m) return null;
  const version = m[1] === "3.0" ? "3.1" : m[1];
  const known = new Set(METRICS[version].map(([k]) => k));
  const values = {};
  const extra = [];
  for (const p of parts.slice(1)) {
    const [k, v] = p.split(":");
    if (known.has(k)) values[k] = v;
    else if (k && v) extra.push(p);
  }
  return { version, prefix: m[1], values, extra };
}

/** Builds a vector, or null while any base metric is missing. */
export function buildVector(version, values, extra = [], prefix = version) {
  const defs = METRICS[version];
  if (defs.some(([k]) => !values[k])) return null;
  return [`CVSS:${prefix}`, ...defs.map(([k]) => `${k}:${values[k]}`), ...extra].join("/");
}
