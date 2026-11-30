import { VisibilityToggle } from "../../components/VisibilityToggle";
import { useEffect, useState } from "react";
import { listCanonEvents, updateCanonVisibility } from "../../api/client";
import type { ApiCanonEvent, CanonVisibility } from "../../api/types";
import { PageHeader } from "../../components/Layout";

export function CanonBrowserPage({ campaignId, canManageVisibility = false }: { campaignId: string; canManageVisibility?: boolean }) {
  const [canon, setCanon] = useState<ApiCanonEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState<Set<string>>(() => new Set());
  const [query, setQuery] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");
  useEffect(() => {
    let active = true;
    listCanonEvents(campaignId)
      .then((data) => {
        if (active) {
          setCanon(data);
          setLoading(false);
        }
      })
      .catch(() => {
        if (active) { setLoading(false); setError("Could not load canon. Please try again."); }
      });
    return () => {
      active = false;
    };
  }, [campaignId]);
  const changeVisibility = async (id: string, visibility: CanonVisibility) => {
    setSaving((current) => new Set(current).add(id));
    setError("");
    try {
      await updateCanonVisibility(campaignId, id, visibility);
      setCanon((current) => current.map((item) => item.id === id ? { ...item, visibility } : item));
    } catch {
      setError("Could not update visibility. Please try again.");
    } finally {
      setSaving((current) => { const next = new Set(current); next.delete(id); return next; });
    }
  };
  const needle = submittedQuery.trim().toLowerCase();
  const filtered = needle
    ? canon.filter((item) =>
        `${item.category} ${item.summary}`.toLowerCase().includes(needle),
      )
    : canon;
  const groups = new Map<string, ApiCanonEvent[]>();
  for (const item of filtered) {
    const category = item.category || "Other";
    groups.set(category, [...(groups.get(category) ?? []), item]);
  }
  return (
    <section>
      <PageHeader
        kicker="Canon Memory Browser"
        title="Search approved campaign truth"
        body={canManageVisibility ? "Manage approved canon. Private memories are visible only to you; share individual memories when players can learn them." : "Browse the campaign canon your GM has shared with players."}
      />
      <article className="card full-card">
        <form className="canon-search" role="search" onSubmit={(event) => { event.preventDefault(); setSubmittedQuery(query.trim()); }}>
        <label>
          Search canon
          <input
            onChange={(event) => setQuery(event.target.value)}
            placeholder="NPC, faction, region, artifact, player character..."
            value={query}
          />
        </label>
        <button type="submit">Search</button>
        </form>
        {error && <p role="alert">{error}</p>}
        {loading ? (
          <p className="empty-state" role="status">
            Loading canon…
          </p>
        ) : canon.length === 0 ? (
          <p className="empty-state">
            {canManageVisibility ? "No approved canon yet. Approve proposals in the review queue to build this campaign’s memory." : "No canon has been shared with players yet."}
          </p>
        ) : filtered.length === 0 ? (
          <p className="empty-state" role="status">
            No canon matches “{submittedQuery}”.
          </p>
        ) : (
          <>
            <p className="empty-state" role="status">
              Showing {filtered.length} of {canon.length} approved memories.
            </p>
            <div className="canon-results">
              {Array.from(groups).map(([category, items]) => (
                <section className="canon-category" key={category} aria-label={category}>
                  <h3>{category.replace(/[_-]/g, " ")} <span>({items.length})</span></h3>
                  <div className="canon-list">
                    {items.map((item) => (
                      <article className="canon-item" key={item.id}>
                        <p>{item.summary}</p>
                        {canManageVisibility ? (
                          <VisibilityToggle
                            label={`Visibility for ${item.summary}`}
                            value={item.visibility ?? "private"}
                            disabled={saving.has(item.id)}
                            saving={saving.has(item.id)}
                            onChange={(visibility) => changeVisibility(item.id, visibility)}
                          />
                        ) : <span className="eyebrow">Shared with players</span>}
                      </article>
                    ))}
                  </div>
                </section>
              ))}
            </div>
          </>
        )}
      </article>
    </section>
  );
}
