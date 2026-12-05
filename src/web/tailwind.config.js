/** Colors, type and radii come from CSS variables in src/index.css. */
const v = (name) => `var(--${name})`;

export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    colors: {
      transparent: "transparent",
      current: "currentColor",
      canvas: v("canvas"),
      surface: v("surface"),
      raised: v("raised"),
      overlay: v("overlay"),
      rule: v("rule"),
      "rule-strong": v("rule-strong"),
      ink: v("ink"),
      "ink-2": v("ink-2"),
      "ink-3": v("ink-3"),
      signal: v("signal"),
      "signal-ink": v("signal-ink"),
      "signal-soft": v("signal-soft"),
      ok: v("ok"),
      warn: v("warn"),
      bad: v("bad"),
      sev: {
        critical: v("sev-critical"),
        high: v("sev-high"),
        medium: v("sev-medium"),
        low: v("sev-low"),
        info: v("sev-info"),
      },
    },
    fontFamily: {
      sans: ["Inter", "system-ui", "sans-serif"],
      mono: ["JetBrains Mono", "ui-monospace", "monospace"],
    },
    fontSize: {
      label: ["var(--type-label)", { lineHeight: "1rem", letterSpacing: "0.01em" }],
      body: ["var(--type-body)", { lineHeight: "1.35rem" }],
      lead: ["var(--type-lead)", { lineHeight: "1.5rem" }],
      title: ["var(--type-title)", { lineHeight: "1.75rem", letterSpacing: "-0.01em" }],
      display: ["var(--type-display)", { lineHeight: "2.1rem", letterSpacing: "-0.02em" }],
    },
    borderRadius: {
      none: "0",
      control: "var(--radius-control)",
      panel: "var(--radius-panel)",
      chip: "var(--radius-chip)",
      full: "9999px",
    },
    extend: {
      transitionTimingFunction: { out: "cubic-bezier(0.23, 1, 0.32, 1)" },
      zIndex: { drawer: "40", modal: "50", toast: "60", palette: "55" },
    },
  },
  plugins: [],
};
