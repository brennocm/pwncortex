import { useState } from "react";
import { NavLink, Outlet, useLocation, useMatch, useNavigate } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookMarked, ClipboardCheck, FileText, FolderKanban, Inbox, LayoutDashboard, ListChecks, LogOut,
  NotebookPen, Server, Settings, ShieldAlert, Search,
} from "lucide-react";
import { useHotkeys } from "../lib/hotkeys";
import { qk } from "../lib/queries";
import { get, post } from "../lib/api";
import { CommandPalette } from "./CommandPalette";
import { ErrorBoundary } from "./ErrorBoundary";
import { Kbd, cx } from "./ui";

function NavItem({ to, icon: Icon, label, count, end, tone }) {
  return (
    <NavLink
      to={to}
      end={end}
      className={({ isActive }) =>
        cx(
          "flex h-8 items-center gap-2.5 rounded-control px-2.5 text-body transition-colors duration-150",
          isActive ? "bg-raised text-ink" : "text-ink-2 hover:bg-raised/60 hover:text-ink",
        )
      }
    >
      <Icon size={16} aria-hidden className="shrink-0" />
      <span className="flex-1 truncate">{label}</span>
      {count > 0 && (
        <span className={cx("text-label tabular", tone === "signal" ? "font-semibold text-signal" : "text-ink-3")}>
          {count}
        </span>
      )}
    </NavLink>
  );
}

function ProjectNav({ pid }) {
  const { data: p } = useQuery({ queryKey: qk.project(pid), queryFn: () => get(`/projects/${pid}`) });
  const s = p?.stats;
  const openFindings = s ? Object.values(s.findings || {}).reduce((a, b) => a + b, 0) : 0;
  const base = `/p/${pid}`;
  return (
    <nav aria-label="Projeto" className="flex flex-col gap-0.5">
      <NavLink to={base} end className="mb-2 block px-2.5">
        <span className="block truncate text-body font-semibold text-ink" title={p?.name}>
          {p?.name || "…"}
        </span>
        {p?.client_name && <span className="block truncate text-label text-ink-3">{p.client_name}</span>}
      </NavLink>
      <NavItem to={base} end icon={LayoutDashboard} label="Visão geral" />
      <NavItem to={`${base}/assets`} icon={Server} label="Ativos" count={s?.assets} />
      <NavItem to={`${base}/findings`} icon={ShieldAlert} label="Achados" count={openFindings} />
      <NavItem to={`${base}/triage`} icon={Inbox} label="Triagem" count={s?.candidates_pending} tone="signal" />
      <NavItem to={`${base}/notes`} icon={NotebookPen} label="Notas" />
      <NavItem to={`${base}/checklist`} icon={ListChecks} label="Checklist" />
      <NavItem to={`${base}/report`} icon={FileText} label="Relatório" />
    </nav>
  );
}

export function AppShell() {
  const project = useMatch("/p/:pid/*");
  const pid = project?.params.pid;
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [palette, setPalette] = useState(false);
  const location = useLocation();

  useHotkeys(
    {
      "mod+k": () => setPalette((x) => !x),
      "g p": () => navigate("/"),
      "g a": () => pid && navigate(`/p/${pid}/assets`),
      "g f": () => pid && navigate(`/p/${pid}/findings`),
      "g t": () => pid && navigate(`/p/${pid}/triage`),
      "g r": () => pid && navigate(`/p/${pid}/report`),
      "g n": () => pid && navigate(`/p/${pid}/notes`),
    });

  const logout = async () => {
    await post("/auth/logout").catch(() => {});
    qc.clear();
    qc.setQueryData(["auth"], { configured: true, authenticated: false });
  };

  return (
    <div className="grid h-full grid-cols-[15rem_minmax(0,1fr)]">
      <aside className="flex min-h-0 flex-col gap-5 border-r border-rule bg-surface px-2.5 py-4">
        <NavLink to="/" className="px-2.5 text-lead font-semibold">
          Pwn<span className="text-signal">Cortex</span>
        </NavLink>
        <button
          onClick={() => setPalette(true)}
          className="flex h-8 items-center gap-2 rounded-control border border-rule bg-canvas px-2.5 text-body text-ink-3 hover:border-rule-strong hover:text-ink-2"
        >
          <Search size={14} aria-hidden />
          <span className="flex-1 text-left">Buscar ou ir para…</span>
          <Kbd>Ctrl K</Kbd>
        </button>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {pid && <ProjectNav pid={pid} />}
          <nav aria-label="Geral" className={cx("flex flex-col gap-0.5", pid && "mt-6 border-t border-rule pt-4")}>
            <NavItem to="/" end icon={FolderKanban} label="Projetos" />
            <NavItem to="/library/findings" icon={BookMarked} label="Biblioteca de achados" />
            <NavItem to="/library/report-templates" icon={ClipboardCheck} label="Templates de relatório" />
            <NavItem to="/settings" icon={Settings} label="Configurações" />
          </nav>
        </div>
        <button onClick={logout} className="flex h-8 items-center gap-2.5 rounded-control px-2.5 text-body text-ink-2 hover:bg-raised hover:text-ink">
          <LogOut size={16} aria-hidden />
          Sair
        </button>
      </aside>
      <div className="min-h-0 min-w-0">
        <ErrorBoundary resetKey={location.pathname}>
          <Outlet />
        </ErrorBoundary>
      </div>
      <CommandPalette open={palette} onClose={() => setPalette(false)} pid={pid} />
    </div>
  );
}
