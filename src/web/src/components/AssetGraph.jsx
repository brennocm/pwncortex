import { useEffect, useRef } from "react";
import cytoscape from "cytoscape";
import fcose from "cytoscape-fcose";

cytoscape.use(fcose);

/* Cytoscape only understands hex/rgb, and the tokens are OKLCH: resolve through a canvas pixel. */
function css(name) {
  const value = getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
  const ctx = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  if (!ctx) return value;
  ctx.fillStyle = value;
  ctx.fillRect(0, 0, 1, 1);
  const [r, g, b] = ctx.getImageData(0, 0, 1, 1).data;
  return `rgb(${r}, ${g}, ${b})`;
}

function style() {
  const sev = (s) => css(`sev-${s}`);
  return [
    {
      selector: "node[type='group']",
      style: {
        label: "data(label)",
        "text-valign": "top",
        "text-halign": "left",
        "text-margin-y": -4,
        "font-family": "JetBrains Mono, monospace",
        "font-size": 11,
        color: css("ink-2"),
        "background-color": css("surface"),
        "background-opacity": 1,
        "border-color": css("rule"),
        "border-width": 1,
        shape: "round-rectangle",
        padding: 14,
      },
    },
    {
      selector: "node[type='asset']",
      style: {
        label: "data(display)",
        "text-wrap": "wrap",
        "text-valign": "bottom",
        "text-margin-y": 4,
        "font-family": "JetBrains Mono, monospace",
        "font-size": 10,
        color: css("ink"),
        width: "mapData(open_ports, 0, 30, 14, 30)",
        height: "mapData(open_ports, 0, 30, 14, 30)",
        "background-color": css("raised"),
        "border-color": css("rule-strong"),
        "border-width": 1,
      },
    },
    ...["critical", "high", "medium", "low", "info"].map((s) => ({
      selector: `node[risk='${s}']`,
      style: { "background-color": sev(s), "border-color": sev(s) },
    })),
    { selector: "node[?out_of_scope]", style: { "border-style": "dashed", opacity: 0.6 } },
    { selector: "node:selected", style: { "border-color": css("signal"), "border-width": 3 } },
  ];
}

/**
 * Assets grouped by /24 (or domain). Elements are updated in place, so a
 * refresh after an import keeps zoom and selection (B15).
 */
export function AssetGraph({ elements, onOpen }) {
  const box = useRef(null);
  const cy = useRef(null);
  const ids = useRef("");

  useEffect(() => {
    cy.current = cytoscape({
      container: box.current,
      style: style(),
      wheelSensitivity: 0.3,
      minZoom: 0.15,
      maxZoom: 3,
      boxSelectionEnabled: false,
    });
    return () => cy.current.destroy();
  }, []);

  useEffect(() => {
    const c = cy.current;
    const handler = (e) => onOpen?.(e.target.data("db_id"));
    c.on("tap", "node[type='asset']", handler);
    return () => c.off("tap", "node[type='asset']", handler);
  }, [onOpen]);

  useEffect(() => {
    const c = cy.current;
    const els = elements.map((e) => ({
      data: {
        ...e.data,
        display: e.data.type === "asset" ? [e.data.label, e.data.hostname !== e.data.label && e.data.hostname].filter(Boolean).join("\n") : e.data.label,
        out_of_scope: e.data.type === "asset" && e.data.in_scope === false,
      },
    }));
    const key = els.map((e) => e.data.id).sort().join("|");
    c.json({ elements: els });
    if (key !== ids.current) {
      ids.current = key;
      c.layout({ name: "fcose", animate: false, nodeRepulsion: 6000, idealEdgeLength: 60, packComponents: true, nodeDimensionsIncludeLabels: true, randomize: true }).run();
      c.fit(undefined, 40);
      if (c.zoom() > 1.4) {
        c.zoom(1.4);
        c.center();
      }
    }
  }, [elements]);

  return <div ref={box} className="h-full w-full" role="img" aria-label="Grafo de ativos agrupados por sub-rede. A tabela tem as mesmas informações." />;
}
