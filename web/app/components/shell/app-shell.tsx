"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api, ApiError, type Config, type Job, type Me } from "../../lib/api";
import { Login } from "../report/login";
import { Alert, Skeleton } from "../ui/feedback";
import { Header } from "./header";
import { SettingsDialog } from "./settings-dialog";

/* What every page can read: who is signed in, the config, and the report job being worked on. */
type App = { me: Me; config: Config; job: Job | null; setJob: (j: Job | null) => void; refreshConfig: () => Promise<void> };
const AppContext = createContext<App | null>(null);

export function useApp(): App {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useApp must be used inside AppShell");
  return ctx;
}

// The open report's id, kept in the browser so a refresh can pick it up again from the server.
const JOB_KEY = "wut_job";
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/* Header, sign-in gate and shared state. Layouts persist across navigation, so the job survives page changes. */
export function AppShell({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [config, setConfig] = useState<Config | null>(null);
  const [job, setJobState] = useState<Job | null>(null);
  const [jobLost, setJobLost] = useState(false);
  const setJob = useCallback((j: Job | null) => {
    if (j) localStorage.setItem(JOB_KEY, j.id);
    else localStorage.removeItem(JOB_KEY);
    setJobLost(false);
    setJobState(j);
  }, []);
  const [needLogin, setNeedLogin] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [secretMissing, setSecretMissing] = useState(false);
  const [authError] = useState(() =>
    typeof window === "undefined" ? "" : (new URLSearchParams(window.location.search).get("auth_error") ?? ""),
  );

  // Who am I? 401 means no session: show the login screen. Otherwise load the config.
  useEffect(() => {
    api
      .me()
      .then(async (m) => {
        setMe(m);
        // Restore before the pages render, so /report never flashes "No report yet".
        const id = localStorage.getItem(JOB_KEY);
        if (id) {
          try {
            setJobState(await api.job(id));
          } catch (e) {
            if (e instanceof ApiError && e.status === 404) {          // the server was restarted
              localStorage.removeItem(JOB_KEY);
              setJobLost(true);
            }
          }
        }
        setConfig(await api.config());
      })
      .catch((e) => (e instanceof ApiError && e.status === 401 ? setNeedLogin(true) : setLoadError(e.message)));
  }, []);

  // Generation: this browser asks the server for one client at a time, so no request runs longer than one client
  // (needed on Vercel). It lives here, not on the report page, so it keeps going on other pages and resumes after a refresh.
  const driving = useRef<string | null>(null);
  const [driveTick, setDriveTick] = useState(0);
  const jobId = job?.id;
  const jobRunning = job?.status === "running";
  useEffect(() => {
    if (!jobId || !jobRunning || driving.current === jobId) return;
    driving.current = jobId;
    let failed = false;
    (async () => {
      try {
        for (;;) {
          const j = await api.job(jobId);
          if (localStorage.getItem(JOB_KEY) !== jobId) return;               // the person started over
          setJobState(j);
          if (j.status !== "running") return;
          // pending first; a "running" one may be another tab's (the server answers 409) or cut off (it runs it again)
          const next = j.clients.find((c) => c.status === "pending") ?? j.clients.find((c) => c.status === "running");
          if (!next) return;
          try {
            await api.generate(jobId, next.name);
          } catch (e) {
            if (!(e instanceof ApiError && e.status === 409)) throw e;
            await sleep(3000);
          }
        }
      } catch (e) {
        failed = true;
        if (e instanceof ApiError && e.status === 401) setNeedLogin(true);
        else await sleep(5000);                                               // network hiccup: try again shortly
      } finally {
        driving.current = null;
        if (failed) setDriveTick((t) => t + 1);
      }
    })();
  }, [jobId, jobRunning, driveTick]);

  // No Google client secret yet: nobody can sign in, so point at Settings (checked again after each import).
  const checkSetup = () => api.setupStatus().then((s) => setSecretMissing(!s.client_secret)).catch(() => {});
  useEffect(() => {
    if (needLogin) checkSetup();
  }, [needLogin]);

  async function signOut() {
    await api.logout().catch(() => {});
    window.location.reload();
  }

  return (
    <>
      <Header me={me} signedOut={needLogin} job={job} onSignOut={signOut} onSettings={() => setSettingsOpen(true)} />
      <main className="mx-auto w-full max-w-[var(--container-max)] flex-1 px-4 py-6 sm:px-8 sm:py-10">
        {needLogin ? (
          <Login reason={authError} secretMissing={secretMissing} onSettings={() => setSettingsOpen(true)} />
        ) : loadError ? (
          <Alert>Could not reach the backend ({loadError}). Is the Python server running on port 8000?</Alert>
        ) : !me || !config ? (
          <div className="grid gap-8 lg:grid-cols-12">
            <Skeleton className="h-56 lg:col-span-5" />
            <Skeleton className="h-72 lg:col-span-7" />
          </div>
        ) : (
          <AppContext.Provider value={{ me, config, job, setJob, refreshConfig: () => api.config().then(setConfig) }}>
            {jobLost && (
              <div className="mb-8">
                <Alert tone="info">Your last report is no longer on the server (it was restarted). Please generate it again.</Alert>
              </div>
            )}
            {children}
          </AppContext.Provider>
        )}
      </main>
      <SettingsDialog open={settingsOpen} onClose={() => setSettingsOpen(false)} onChanged={checkSetup} />
    </>
  );
}
