"use client";

import { FileText, LogOut, MessageSquareText, Settings, Users } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import type { Job, Me } from "../../lib/api";
import { isWorking } from "../../lib/job";
import { Stepper } from "../report/stepper";

/* One line: wordmark on the left; steps, Voice rules and the account on the right. */
/* Avatar button with a dropdown: who is signed in, Settings, Sign out. */
function AccountMenu({ me, onVoice, onAm, onClients, onSettings, onSignOut }: { me: Me; onVoice: boolean; onAm: boolean; onClients: boolean; onSettings: () => void; onSignOut: () => void }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", away);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);

  const item = "flex w-full items-center gap-2 rounded-[var(--radius-md)] px-3 py-2 text-left text-sm font-semibold !text-ink hover:bg-grey-100";
  return (
    <div ref={box} className="relative">
      <button type="button" onClick={() => setOpen((o) => !o)} aria-haspopup="menu" aria-expanded={open} aria-label="Account menu" className="flex items-center gap-3 rounded-full text-sm font-semibold text-white">
        <span className="hidden max-w-48 truncate sm:inline">{me.name || me.email}</span>
        <span className="flex size-9 shrink-0 items-center justify-center overflow-hidden rounded-full border border-white/25 bg-white/10 hover:bg-white/20">
          {me.picture ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={me.picture} alt="" referrerPolicy="no-referrer" className="size-full object-cover" />
          ) : (
            (me.name || me.email).charAt(0).toUpperCase()
          )}
        </span>
      </button>
      {open && (
        <div role="menu" className="absolute right-0 top-full z-20 mt-2 w-64 rounded-[var(--radius-lg)] bg-white p-2 shadow-lg">
          <p className="truncate px-3 py-2 text-sm text-ink">{me.email}</p>
          <Link role="menuitem" href="/voice" aria-current={onVoice ? "page" : undefined} className={`${item} !no-underline ${onVoice ? "bg-brand-050" : ""}`} onClick={() => setOpen(false)}>
            <MessageSquareText size={14} />
            Voice rules
          </Link>
          <Link role="menuitem" href="/clients" aria-current={onClients ? "page" : undefined} className={`${item} !no-underline ${onClients ? "bg-brand-050" : ""}`} onClick={() => setOpen(false)}>
            <Users size={14} />
            Clients
          </Link>
          <Link role="menuitem" href="/am-report" aria-current={onAm ? "page" : undefined} className={`${item} !no-underline ${onAm ? "bg-brand-050" : ""}`} onClick={() => setOpen(false)}>
            <FileText size={14} />
            AM report
          </Link>
          <button role="menuitem" type="button" className={item} onClick={() => (setOpen(false), onSettings())}>
            <Settings size={14} />
            Settings
          </button>
          {!me.demo && (
            <button role="menuitem" type="button" className={item} onClick={onSignOut}>
              <LogOut size={14} />
              Sign out
            </button>
          )}
        </div>
      )}
    </div>
  );
}

export function Header({ me, signedOut, job, onSignOut, onSettings }: { me: Me | null; signedOut: boolean; job: Job | null; onSignOut: () => void; onSettings: () => void }) {
  const path = usePathname();
  const step = path === "/" || path.startsWith("/setup") ? 1 : path.startsWith("/report") ? (job && isWorking(job) ? 2 : 3) : 0;
  const onVoice = path.startsWith("/voice");
  const onAm = path.startsWith("/am-report");
  const onClients = path.startsWith("/clients");

  return (
    <header className="bg-navy pt-[env(safe-area-inset-top)]">
      <div className="mx-auto grid w-full max-w-[var(--container-max)] grid-cols-[1fr_auto] items-center gap-x-4 gap-y-3 px-4 py-4 md:grid-cols-[1fr_auto_1fr] md:gap-6 md:px-8 md:py-5">
        {/* Official wordmark, never redrawn */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/brand/wordmark-white.svg" alt="Saigon Digital" className="h-6 w-auto shrink-0 justify-self-start" />
        {!signedOut && (
          <>
            {/* on a phone the steps take their own row, under the logo and the account */}
            <div className="order-last col-span-2 justify-self-center md:order-none md:col-span-1">
              <Stepper step={step} hasReport={!!job} />
            </div>
            <div className="flex justify-end">
              {me && <AccountMenu me={me} onVoice={onVoice} onAm={onAm} onClients={onClients} onSettings={onSettings} onSignOut={onSignOut} />}
            </div>
          </>
        )}
      </div>
    </header>
  );
}
