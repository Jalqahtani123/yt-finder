import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, Suspense, useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router";
import { Shell } from "../components/Shell";
import { announceImport } from "../components/Transfer";
import { Empty, LoadError } from "../components/Empty";
import { Toaster } from "../components/Toaster";
import { LinkButton, PageSkeleton } from "../components/ui";
import { ApiError } from "../lib/api";
import { t } from "../lib/i18n";
import { useAuth } from "../lib/session";
import { ThemeProvider } from "../lib/theme";
import Login from "../pages/Login";

const Dashboard = lazy(() => import("../pages/Dashboard"));
const Browser = lazy(() => import("../pages/Browser"));
const Integrations = lazy(() => import("../pages/Integrations"));
const Learning = lazy(() => import("../pages/Learning"));
const WorldMap = lazy(() => import("../pages/Map"));
const Outreach = lazy(() => import("../pages/Outreach"));
const PublicBrief = lazy(() => import("../pages/PublicBrief"));
const Plugins = lazy(() => import("../pages/Plugins"));
const Queue = lazy(() => import("../pages/Queue"));
const Settings = lazy(() => import("../pages/Settings"));
const Onboarding = lazy(() => import("../pages/Onboarding"));

const client = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5_000,
      refetchOnWindowFocus: false,
      networkMode: "always", // the server can be on this network even when the internet is down
      retry: (count, error) => count < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
    },
    mutations: { networkMode: "always" },
  },
});

function Pages() {
  const { data: auth, error, refetch } = useAuth();
  const { pathname } = useLocation();
  if (error && !auth) return <LoadError error={error} retry={() => void refetch()} />;
  if (!auth) return null;
  if (!auth.user) {
    const home = auth.needs_setup ? "/setup" : "/login";
    return pathname === home ? <Login key={home} setup={auth.needs_setup} /> : <Navigate to={home} replace />;
  }
  if (pathname === "/onboarding") return <Onboarding />;
  if (auth.needs_onboarding && auth.user.role === "ADMIN") return <Navigate to="/onboarding" replace />;
  return (
    <Shell>
      <Suspense fallback={<PageSkeleton />}>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/queue" element={<Queue />} />
          <Route path="/map" element={<WorldMap />} />
          <Route path="/browser" element={<Browser />} />
          <Route path="/outreach" element={<Outreach />} />
          <Route path="/learning" element={<Learning />} />
          <Route path="/plugins" element={<Plugins />} />
          <Route path="/integrations" element={<Integrations />} />
          <Route path="/settings/:section?" element={<Settings />} />
          <Route path="/login" element={<Navigate to="/" replace />} />
          <Route path="/setup" element={<Navigate to="/" replace />} />
          <Route
            path="*"
            element={
              <Empty mark="compass-ring" title={t("common.notFound")} action={<LinkButton variant="primary" to="/">{t("common.goHome")}</LinkButton>}>
                {t("common.notFoundHelp")}
              </Empty>
            }
          />
        </Routes>
      </Suspense>
    </Shell>
  );
}

export function App() {
  useEffect(announceImport, []);
  return (
    <ThemeProvider>
      <QueryClientProvider client={client}>
        <BrowserRouter>
          <Suspense fallback={null}>
            <Routes>
              <Route path="/b/:token" element={<PublicBrief />} />
              <Route path="*" element={<Pages />} />
            </Routes>
          </Suspense>
        </BrowserRouter>
        <Toaster />
      </QueryClientProvider>
    </ThemeProvider>
  );
}
