"use client";

import { Plus } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { api, type ClientConfig, type ClientOptions } from "../../lib/api";
import { Card } from "../ui/card";
import { Combobox } from "../ui/combobox";
import { Alert, Skeleton } from "../ui/feedback";
import { TagInput, joinTags, splitTags } from "../ui/tag-input";

/* "sc-domain:huynchi.com" or "https://www.huynchi.com/" both suggest "Huynchi". */
const suggestName = (site: string) => {
  const host = site.replace(/^sc-domain:|^https?:\/\//, "").replace(/^www\./, "").split(/[./]/)[0];
  return host.charAt(0).toUpperCase() + host.slice(1);
};

export function AddClient(props: { clients: ClientConfig[]; categories: string[]; onAdded: (c: ClientConfig) => void; onCancel: () => void }) {
  const { clients, categories, onAdded, onCancel } = props;
  const [options, setOptions] = useState<ClientOptions | null>(null);
  const [property, setProperty] = useState("");
  const [name, setName] = useState("");
  const [typedName, setTypedName] = useState(false);
  const [category, setCategory] = useState("");
  const [contact, setContact] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api.clientOptions().then(setOptions).catch((e) => setOptions({ sites: [], sites_error: (e as Error).message, tab: "", sheet_names: null, sheet_error: "" }));
  }, []);

  function pickSite(site: string) {
    setProperty(site);
    if (!typedName) setName(suggestName(site));
  }

  const wanted = name.trim().toLowerCase();
  const inSheet = options?.sheet_names?.some((n) => n.toLowerCase() === wanted);
  const used = clients.find((c) => c.property === property);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onAdded(await api.addClient({ name, property, category, contact }));
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <Card title="Add client" i={0}>
      <form onSubmit={submit} className="space-y-4">
        <div className="grid gap-4 lg:grid-cols-2">
          <div>
            {!options ? (
              <>
                <span className="label">Website (Search Console)</span>
                <Skeleton className="h-[46px]" />
              </>
            ) : options.sites.length ? (
              <Combobox label="Website (Search Console)" value={property} onChange={pickSite} options={options.sites.map((s) => ({ value: s, label: s }))} placeholder="Search websites…" />
            ) : (
              <>
                <label className="label" htmlFor="new-site">Website (Search Console)</label>
                <input id="new-site" className="field" value={property} onChange={(e) => pickSite(e.target.value)} placeholder="sc-domain:example.com" />
              </>
            )}
            <p className="mt-1 text-sm text-grey-600">
              {options?.sites_error
                ? `Could not load your websites (${options.sites_error}). Type the address as Search Console shows it.`
                : options && !options.sites.length
                  ? "Your account has no Search Console websites yet. Ask the site owner to add you, or type the address."
                  : "Not listed? Ask the site owner to add your email in Search Console, then reload this page."}
            </p>
            {used && <p className="mt-1 text-sm text-danger">{used.name} already uses this website.</p>}
          </div>
          <div>
            <label className="label" htmlFor="new-name">Client name</label>
            <input id="new-name" className="field" value={name} maxLength={60} onChange={(e) => (setTypedName(true), setName(e.target.value))} />
            <p className="mt-1 text-sm text-grey-600">Use the name in the SEO sheet&rsquo;s first column. It cannot be changed later.</p>
          </div>
          <TagInput label="Category (optional)" values={splitTags(category)} onChange={(tags) => setCategory(joinTags(tags))} suggestions={categories} placeholder="Add a category…" />
          <div>
            <label className="label" htmlFor="new-contact">Greeting name (optional)</label>
            <input id="new-contact" className="field" value={contact} maxLength={60} placeholder="e.g. Ben" onChange={(e) => setContact(e.target.value)} />
            <p className="mt-1 text-sm text-grey-600">Email starts: <strong className="text-ink">Hi {contact.trim() || `${name.trim() || "client"} team`},</strong></p>
          </div>
        </div>
        {wanted && options?.sheet_names && (
          <Alert tone="info">
            {inSheet
              ? `Found “${name.trim()}” on the sheet tab “${options.tab}”.`
              : `No row called “${name.trim()}” on the sheet tab “${options.tab}”. You can still add the client, but its email will have no SEO notes until the sheet has that row.`}
          </Alert>
        )}
        {options?.sheet_error && <p className="text-sm text-grey-600">Could not check the SEO sheet ({options.sheet_error}).</p>}
        {error && <Alert>{error}</Alert>}
        <div className="flex gap-3">
          <button type="submit" disabled={busy || !wanted || !property.trim()} className="btn btn-primary !text-white">
            <Plus size={16} />
            {busy ? "Adding" : "Add client"}
          </button>
          <button type="button" onClick={onCancel} className="btn btn-outline">Cancel</button>
        </div>
      </form>
    </Card>
  );
}
