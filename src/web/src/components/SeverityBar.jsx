import { SEVERITIES, t } from "../lib/i18n";

/** Proportional bar of finding counts by severity, with an accessible text equivalent. */
export function SeverityBar({ counts = {}, className = "", showLegend = false }) {
  const total = SEVERITIES.reduce((n, s) => n + (counts[s] || 0), 0);
  const summary = SEVERITIES.filter((s) => counts[s])
    .map((s) => `${counts[s]} ${t(`severity.${s}`).toLowerCase()}`)
    .join(", ");
  return (
    <div className={className}>
      <div className="flex h-2 overflow-hidden rounded-full bg-raised" role="img" aria-label={summary || "Nenhum achado"}>
        {total > 0 &&
          SEVERITIES.map((s) =>
            counts[s] ? (
              <span key={s} style={{ width: `${(100 * counts[s]) / total}%`, background: `var(--sev-${s})` }} />
            ) : null,
          )}
      </div>
      {showLegend && (
        <dl className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
          {SEVERITIES.map((s) => (
            <div key={s} className="flex items-center gap-1.5 text-body">
              <span className="size-2.5 rounded-[2px]" style={{ background: `var(--sev-${s})` }} aria-hidden />
              <dt className="text-ink-2">{t(`severity.${s}`)}</dt>
              <dd className="font-medium tabular">{counts[s] || 0}</dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}
