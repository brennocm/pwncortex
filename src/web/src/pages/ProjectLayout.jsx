import { useMemo, useState } from "react";
import { Outlet, useParams } from "react-router";
import { Sparkles } from "lucide-react";
import { useHotkeys } from "../lib/hotkeys";
import { FocusContext } from "../lib/focus";
import { useProject } from "../lib/queries";
import { AIDrawer } from "../components/AIDrawer";
import { ErrorState, Kbd, SkeletonRows } from "../components/ui";

export function ProjectLayout() {
  const { pid } = useParams();
  const project = useProject(pid);
  const [drawer, setDrawer] = useState(() => localStorage.getItem("pwncortex.drawer") === "1");
  const [focus, setFocus] = useState(null);
  const ctx = useMemo(() => ({ focus, setFocus }), [focus]);

  const toggle = (v) => {
    const next = typeof v === "boolean" ? v : !drawer;
    setDrawer(next);
    localStorage.setItem("pwncortex.drawer", next ? "1" : "0");
  };
  useHotkeys({ "mod+j": () => toggle() });

  if (project.isPending) return <SkeletonRows />;
  if (project.isError) return <ErrorState error={project.error} onRetry={project.refetch} />;

  return (
    <FocusContext.Provider value={ctx}>
      <div className="flex h-full min-h-0">
        <main className="relative min-h-0 min-w-0 flex-1 overflow-y-auto">
          <Outlet />
          {!drawer && (
            <button
              onClick={() => toggle(true)}
              className="fixed bottom-4 right-4 z-drawer flex h-9 items-center gap-2 rounded-full border border-rule bg-surface px-3.5 text-body text-ink-2 shadow-[0_4px_14px_rgb(0_0_0/0.4)] hover:text-ink"
            >
              <Sparkles size={15} aria-hidden className="text-signal" />
              Assistente <Kbd>Ctrl J</Kbd>
            </button>
          )}
        </main>
        <AIDrawer pid={pid} open={drawer} onClose={() => toggle(false)} focus={focus} />
      </div>
    </FocusContext.Provider>
  );
}
