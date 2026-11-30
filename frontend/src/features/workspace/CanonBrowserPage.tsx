import { useEffect, useState } from "react";
import { listCanonEvents } from "../../api/client";
import type { ApiCanonEvent } from "../../api/types";
import { PageHeader } from "../../components/Layout";

export function CanonBrowserPage({ campaignId }: { campaignId: string }) {
  const [canon, setCanon] = useState<ApiCanonEvent[]>([]);
  const [loading, setLoading] = useState(true);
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
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [campaignId]);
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
        body="Browse the approved memory the AI is allowed to draw on when generating prep and answers."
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
        {loading ? (
          <p className="empty-state" role="status">
            Loading canon…
          </p>
        ) : canon.length === 0 ? (
          <p className="empty-state">
            No approved canon yet. Approve proposals in the review queue to
            build this campaign's memory.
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
