"use client";

import { ArrowLeft, Download, Upload } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api, type Job, type Voice } from "../../lib/api";
import { isWorking } from "../../lib/job";
import { Alert } from "../ui/feedback";
import { ClientCard } from "./client-card";
import { EmailDialog } from "./email-dialog";

/* Steps 2-3: progress, per-client review, Word download. */
export function Run({ job, onJob, onBack, onReset }: { job: Job; onJob: (j: Job) => void; onBack: () => void; onReset: () => void }) {
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [saved, setSaved] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploaded, setUploaded] = useState<{ url: string; name: string; folder: string; updated: boolean } | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [voice, setVoice] = useState<Voice | null>(null);

  useEffect(() => {
    api.voice().then(setVoice).catch(() => {});
  }, []);

  const working = isWorking(job);

  useEffect(() => {
    if (!working || job.status === "error") return;
    const t = setInterval(() => api.job(job.id).then(onJob).catch(() => {}), 1500);
    return () => clearInterval(t);
  }, [working, job.id, job.status, onJob]);

  const refresh = useCallback(() => api.job(job.id).then(onJob), [job.id, onJob]);

  async function download() {
    setSaving(true);
    setSaveError("");
    setSaved("");
    try {
      setSaved(await api.downloadDocx(job.id));
      await refresh();
    } catch (e) {
      setSaveError((e as Error).message);
    } finally {
      setSaving(false);
    }
  }

  async function upload() {
    setUploading(true);
    setSaveError("");
    setUploaded(null);
    try {
      setUploaded(await api.uploadDocx(job.id));
      await refresh();
    } catch (e) {
      setSaveError((e as Error).message);
    } finally {
      setUploading(false);
    }
  }

  if (job.status === "error")
    return (
      <div className="max-w-2xl space-y-4">
        <Alert>Something went wrong: {job.error}</Alert>
        <button onClick={onReset} className="btn btn-outline">Back to setup</button>
      </div>
    );

  const done = job.clients.filter((c) => c.status === "ok" || c.status === "failed").length;
  const selected = job.clients.filter((c) => c.include && c.status === "ok" && c.ready).length;      // ticked and every part reviewed
  const ready = job.status === "ready" && !working;

  return (
    <div className="space-y-8 pb-24">
      <section className="card rise p-6" aria-live="polite">
        <div className="mb-3 flex items-baseline justify-between gap-4">
          <span className="font-semibold text-indigo">{job.message}</span>
          <span className="font-display text-sm font-semibold text-grey-600">{done}/{job.clients.length}</span>
        </div>
        <div className="h-2 overflow-hidden rounded-full bg-grey-100">
          <div
            className="h-full origin-left bg-brand transition-transform duration-[var(--dur-slow)] ease-[var(--ease-out)]"
            style={{ transform: `scaleX(${job.clients.length ? done / job.clients.length : 0})` }}
          />
        </div>
        {job.status === "signing_in" && (
          <p className="mt-3 text-brand-600">A Google sign-in window should open. Log in with the team account and press Allow.</p>
        )}
      </section>

      <div className="space-y-8">
        {job.clients.map((c, i) => (
          <ClientCard
            key={c.name}
            i={Math.min(i, 6)}
            job={job}
            c={c}
            text={c.body}
            onOpen={() => setOpen(c.name)}
            onInclude={(v) => api.patch(job.id, c.name, { include: v }).then(refresh)}
            onRetry={() => {
              // retrying takes as long as generating: show it running straight away
              onJob({ ...job, clients: job.clients.map((x) => (x.name === c.name ? { ...x, status: "running", error: "" } : x)) });
              return api.retry(job.id, c.name).finally(refresh);
            }}
          />
        ))}
      </div>

      {job.clients.map((c) =>
        c.name === open ? (
          <EmailDialog
            key={c.name}
            job={job}
            c={c}
            onChanged={refresh}
            styles={voice?.styles ?? []}
            onRegenerate={async (prompt, styleId) => {
              await api.regenerate(job.id, c.name, prompt, styleId);
              await refresh();
            }}
            onClose={() => setOpen(null)}
          />
        ) : null,
      )}

      {saveError && <Alert>{saveError}</Alert>}
      {job.error && ready && <Alert>{job.error}</Alert>}
      {saved && <Alert tone="info">Downloaded {saved}. Open a client card to review its email, then download again if anything needs changing.</Alert>}

      {uploaded && (
        <Alert tone="info">
          {uploaded.updated ? "Updated" : "Uploaded"} {uploaded.name} in folder {uploaded.folder}.{" "}
          <a href={uploaded.url} target="_blank" rel="noreferrer" className="font-semibold underline">Open in Drive</a>
        </Alert>
      )}

      <div className="pointer-events-none fixed inset-x-0 bottom-[max(0.5rem,env(safe-area-inset-bottom))] z-[100] flex justify-center px-2 sm:bottom-6 sm:px-4">
        <div className="pointer-events-auto flex max-w-full flex-wrap items-center justify-center gap-x-3 gap-y-2 rounded-[var(--radius-lg)] border border-grey-200 bg-white/95 p-2.5 sm:flex-nowrap sm:gap-x-5 sm:rounded-full sm:pr-6 shadow-[var(--shadow-lg)] backdrop-blur">
          {/* on a phone the buttons keep one row: shorter words, and the back arrow alone */}
          <button type="button" onClick={onBack} aria-label="Setup" className="btn btn-outline max-sm:px-3">
            <ArrowLeft size={16} />
            <span className="max-sm:hidden">Setup</span>
          </button>
          <button type="button" disabled={!ready || saving || selected === 0} onClick={download} className="btn btn-primary max-sm:px-4">
            <Download size={18} />
            {saving ? "Preparing" : <><span className="max-sm:hidden">Download Word file</span><span className="sm:hidden">Word</span></>}
          </button>
          <button type="button" disabled={!ready || uploading || selected === 0} onClick={upload} className="btn btn-outline max-sm:px-4">
            <Upload size={18} />
            {uploading ? "Uploading…" : <><span className="max-sm:hidden">Upload to Drive</span><span className="sm:hidden">Drive</span></>}
          </button>
          <span className="hidden text-sm text-grey-600 sm:inline">{selected} of {job.clients.length} included</span>
          <button type="button" onClick={onReset} className="btn-link whitespace-nowrap text-sm">Start over</button>
        </div>
      </div>
    </div>
  );
}
