import { Suspense, lazy, useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router";
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, setUnauthorizedHandler } from "./lib/api";
import { ToastProvider } from "./lib/toast";
import { ConfirmProvider, SkeletonRows } from "./components/ui";
import { AppShell } from "./components/AppShell";
import { LoginPage, SetupPage } from "./pages/Auth";

const ProjectsPage = lazy(() => import("./pages/Projects").then((m) => ({ default: m.ProjectsPage })));
const ProjectLayout = lazy(() => import("./pages/ProjectLayout").then((m) => ({ default: m.ProjectLayout })));
const OverviewPage = lazy(() => import("./pages/Overview").then((m) => ({ default: m.OverviewPage })));
const AssetsPage = lazy(() => import("./pages/Assets").then((m) => ({ default: m.AssetsPage })));
const FindingsPage = lazy(() => import("./pages/Findings").then((m) => ({ default: m.FindingsPage })));
const TriagePage = lazy(() => import("./pages/Triage").then((m) => ({ default: m.TriagePage })));
const NotesPage = lazy(() => import("./pages/Notes").then((m) => ({ default: m.NotesPage })));
const ChecklistPage = lazy(() => import("./pages/Checklist").then((m) => ({ default: m.ChecklistPage })));
const ReportPage = lazy(() => import("./pages/Report").then((m) => ({ default: m.ReportPage })));
const FindingLibraryPage = lazy(() => import("./pages/FindingLibrary").then((m) => ({ default: m.FindingLibraryPage })));
const ReportTemplatesPage = lazy(() => import("./pages/ReportTemplates").then((m) => ({ default: m.ReportTemplatesPage })));
const SettingsPage = lazy(() => import("./pages/Settings").then((m) => ({ default: m.SettingsPage })));

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      refetchOnWindowFocus: false,
      retry: (n, e) => n < 1 && ![401, 403, 404, 422].includes(e?.response?.status),
    },
  },
});

function AuthGate({ children }) {
  const location = useLocation();
  const qc = useQueryClient();
  const status = useQuery({ queryKey: ["auth"], queryFn: () => get("/auth/status"), staleTime: Infinity });

  useEffect(() => {
    setUnauthorizedHandler(() => {
      qc.setQueryData(["auth"], (s) => ({ ...(s || { configured: true }), authenticated: false }));
    });
  }, [qc]);

  if (status.isPending) return <SkeletonRows rows={3} />;
  if (status.isError) {
    return (
      <main className="grid h-full place-items-center p-6 text-ink-2">
        A API não respondeu. Confira se o container `api` está rodando e recarregue a página.
      </main>
    );
  }
  const { configured, authenticated } = status.data;
  const path = location.pathname;
  if (!configured && path !== "/setup") return <Navigate to="/setup" replace />;
  if (configured && !authenticated && path !== "/login") {
    return <Navigate to="/login" replace state={{ from: path === "/setup" ? "/" : path }} />;
  }
  if (authenticated && (path === "/login" || path === "/setup")) return <Navigate to="/" replace />;
  return children;
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <ConfirmProvider>
          <BrowserRouter>
            <AuthGate>
                <Suspense fallback={<SkeletonRows rows={4} />}>
                <Routes>
                  <Route path="/login" element={<LoginPage />} />
                  <Route path="/setup" element={<SetupPage />} />
                  <Route element={<AppShell />}>
                    <Route index element={<ProjectsPage />} />
                    <Route path="p/:pid" element={<ProjectLayout />}>
                      <Route index element={<OverviewPage />} />
                      <Route path="assets" element={<AssetsPage />} />
                      <Route path="assets/:assetId" element={<AssetsPage />} />
                      <Route path="findings" element={<FindingsPage />} />
                      <Route path="findings/:findingId" element={<FindingsPage />} />
                      <Route path="triage" element={<TriagePage />} />
                      <Route path="notes" element={<NotesPage />} />
                      <Route path="checklist" element={<ChecklistPage />} />
                      <Route path="report" element={<ReportPage />} />
                    </Route>
                    <Route path="library/findings" element={<FindingLibraryPage />} />
                    <Route path="library/report-templates" element={<ReportTemplatesPage />} />
                    <Route path="settings" element={<SettingsPage />} />
                    <Route path="*" element={<Navigate to="/" replace />} />
                  </Route>
                </Routes>
                </Suspense>
            </AuthGate>
          </BrowserRouter>
        </ConfirmProvider>
      </ToastProvider>
    </QueryClientProvider>
  );
}
