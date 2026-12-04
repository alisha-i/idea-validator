import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { MotionConfig } from "motion/react";
import { lazy, StrictMode, Suspense, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { api } from "./api/client";
import { Shell, Skeleton } from "./components/Shell";
import { AuthProvider, useAuth } from "./lib/auth";
import { AuthPage } from "./pages/Auth";
import { ComparePage, HistoryPage, IdeaPage } from "./pages/IdeasPages";
import { Landing } from "./pages/Landing";
import { ProfilePage } from "./pages/ProfilePage";
import { DiscoverPage, RunPage, ValidatePage } from "./pages/RunPages";

// route-level code splitting: the dashboards load only when opened
const NichesPage = lazy(() => import("./pages/NichesPage").then((m) => ({ default: m.NichesPage })));
const OpsPage = lazy(() => import("./pages/OpsPage").then((m) => ({ default: m.OpsPage })));
import "./styles/index.css";

// dark is the default look; a saved "light" choice wins
let theme: string | null = null;
try { theme = localStorage.getItem("theme"); } catch { /* no storage */ }
document.documentElement.classList.toggle("dark", theme !== "light");

const qc = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } });

function Private({ children, needsProfile = true }: { children: ReactNode; needsProfile?: boolean }) {
  const { user, loading } = useAuth();
  const loc = useLocation();
  const profile = useQuery({ queryKey: ["profile"], queryFn: api.getProfile, enabled: !!user });
  if (loading || (user && profile.isLoading)) return <div className="mx-auto max-w-3xl p-10"><Skeleton lines={4} /></div>;
  if (!user) return <Navigate to="/login" state={{ from: loc.pathname }} replace />;
  if (needsProfile && profile.data === null) return <Navigate to="/profile?welcome=1" replace />;
  return <Shell><Suspense fallback={<Skeleton lines={6} />}>{children}</Suspense></Shell>;
}

export function App() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/login" element={<AuthPage mode="login" />} />
      <Route path="/register" element={<AuthPage mode="register" />} />
      <Route path="/profile" element={<Private needsProfile={false}><ProfilePage /></Private>} />
      <Route path="/validate" element={<Private><ValidatePage /></Private>} />
      <Route path="/discover" element={<Private><DiscoverPage /></Private>} />
      <Route path="/runs/:runId" element={<Private><RunPage /></Private>} />
      <Route path="/ideas" element={<Private><HistoryPage /></Private>} />
      <Route path="/ideas/:ideaId" element={<Private><IdeaPage /></Private>} />
      <Route path="/compare" element={<Private><ComparePage /></Private>} />
      <Route path="/niches" element={<Private><NichesPage /></Private>} />
      <Route path="/ops" element={<Private><OpsPage /></Private>} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

const root = document.getElementById("root");
if (root) {
  createRoot(root).render(
    <StrictMode>
      <QueryClientProvider client={qc}>
        <MotionConfig reducedMotion="user">
          <AuthProvider>
            <BrowserRouter><App /></BrowserRouter>
          </AuthProvider>
        </MotionConfig>
      </QueryClientProvider>
    </StrictMode>,
  );
}
