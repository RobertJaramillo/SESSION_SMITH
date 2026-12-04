"""Create an isolated, repeatable visibility demo for an existing local account.

Run: python -m backend.seed_visibility_demo --owner-email you@example.com
No AI calls, account changes, invitations, or overwrites of existing rows.
"""
from __future__ import annotations

import argparse
import hashlib
import json

from backend.db import connect

CANON = [
    ("NPCs", "Mira Ashfall runs the Lantern Inn and offers travelers a safe room.", "shared"),
    ("NPCs", "Mira Ashfall secretly reports to the Black Veil; her coded ledger is hidden beneath the bar.", "private"),
    ("Regions", "The Moonbridge connects Lantern Harbor to the old forest and closes at midnight.", "shared"),
    ("Regions", "A concealed staircase under the Moonbridge leads into the royal vault.", "private"),
    ("Government Organizations", "The Silver Watch protects the harbor and pays for information about missing ships.", "shared"),
    ("Government Organizations", "Captain Vale of the Silver Watch is financing the disappearances to hide a smuggling route.", "private"),
    ("World Artifacts", "The party recovered the Starfall Compass, which glows near ancient ruins.", "shared"),
    ("World Artifacts", "The Starfall Compass also tracks its bearer for the sleeping dragon beneath the city.", "private"),
    ("Magic Systems", "Harbor healers use moonwater to mend minor wounds once per day.", "shared"),
    ("Magic Systems", "Moonwater loses its power during the eclipse planned for the next session.", "private"),
    ("General Overview", "The Lantern Festival begins in three days; visitors arrive from every coastal town.", "shared"),
    ("General Overview", "The festival fireworks are cover for an attempted assassination of the harbor council.", "private"),
]
PROPOSALS = [
    ("Regions", "A new safe route", "The party discovered a safe trail from Lantern Harbor to the Sunken Library."),
    ("NPCs", "A hidden allegiance", "Archivist Nella is the missing heir and is hiding her identity from the party."),
    ("World Artifacts", "A discovered ability", "The Starfall Compass opens the Sunken Library when held beneath moonlight."),
    ("Government Organizations", "An uncertain accusation", "A dockworker accused the Silver Watch of stealing festival supplies; the claim is unconfirmed."),
]
ENTRIES = [
    ("regions", "Lantern Harbor", "A foggy coastal town built around a lighthouse and the Moonbridge."),
    ("npcs", "Mira Ashfall — GM background", "Friendly innkeeper with a secret Black Veil connection. Reveal her public role first."),
    ("world_artifacts", "Starfall Compass — GM background", "Public: finds ruins. Secret: lets the dragon track the bearer."),
]


def seed(owner_email: str) -> dict:
    with connect() as connection:
        owner = connection.execute("SELECT id, email FROM app_users WHERE lower(email) = %s", (owner_email.strip().lower(),)).fetchone()
        if owner is None:
            raise ValueError("No existing local account has that email. Sign in to the app first.")
        if not connection.execute("SELECT 1 FROM information_schema.columns WHERE table_name='canon_events' AND column_name='visibility'").fetchone():
            raise ValueError("Apply migration 011_canon_visibility.sql before seeding.")
        prefix = "visibility_demo_" + hashlib.sha256(owner["id"].encode()).hexdigest()[:12]
        campaign_id = "campaign_" + prefix
        connection.execute(
            """INSERT INTO campaigns (id, name, description, status, role, world_status, last_session_number, next_session_label)
               VALUES (%s, 'Lantern Harbor — Visibility Test', 'Fake test data: shared knowledge, private GM secrets, and pending canon proposals.', 'active', 'owner', 'draft', 1, 'Test sharing before Session 2')
               ON CONFLICT (id) DO NOTHING""", (campaign_id,),
        )
        # Never grant access if ownership of an existing demo has been transferred.
        existing = connection.execute("SELECT user_id FROM campaign_access WHERE campaign_id=%s AND role='owner'", (campaign_id,)).fetchone()
        if existing and existing["user_id"] != owner["id"]:
            raise ValueError("This demo has a different owner; no data was changed.")
        connection.execute("INSERT INTO campaign_access (campaign_id, user_id, role) VALUES (%s,%s,'owner') ON CONFLICT DO NOTHING", (campaign_id, owner["id"]))
        for index, (category, summary, visibility) in enumerate(CANON, 1):
            connection.execute(
                """INSERT INTO canon_events (id, campaign_id, category, summary, visibility, model_provider, model_name, prompt_version)
                   VALUES (%s,%s,%s,%s,%s,'manual','visibility-test-fixture','note_extraction.v1') ON CONFLICT (id) DO NOTHING""",
                (f"canon_{prefix}_{index}", campaign_id, category, summary, visibility),
            )
        for index, (category, title, summary) in enumerate(PROPOSALS, 1):
            connection.execute(
                """INSERT INTO memory_proposals (id, campaign_id, category, title, proposed_summary, confidence, source, prompt_version)
                   VALUES (%s,%s,%s,%s,%s,0.85,'Fake Session 1 notes','note_extraction.v1') ON CONFLICT (id) DO NOTHING""",
                (f"proposal_{prefix}_{index}", campaign_id, category, title, summary),
            )
        for index, (category, title, note) in enumerate(ENTRIES, 1):
            connection.execute(
                "INSERT INTO world_entries (id, campaign_id, category, title, note) VALUES (%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING",
                (f"entry_{prefix}_{index}", campaign_id, category, title, note),
            )
        session_id = f"session_{prefix}_1"
        connection.execute("INSERT INTO sessions (id,campaign_id,session_number,title,status) VALUES (%s,%s,1,'Arrival at Lantern Harbor','completed') ON CONFLICT DO NOTHING", (session_id,campaign_id))
        connection.execute(
            "INSERT INTO session_notes (id,session_id,content) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
            (f"note_{prefix}_1",session_id,"FAKE TEST NOTES. The party met Mira at the Lantern Inn, crossed the Moonbridge, and recovered the Starfall Compass. GM SECRET: Mira serves the Black Veil. Next session: the festival assassination plot. Keep secrets private during canon review."),
        )
        rows = connection.execute("SELECT visibility,count(*) AS count FROM canon_events WHERE campaign_id=%s GROUP BY visibility", (campaign_id,)).fetchall()
        pending = connection.execute("SELECT count(*) AS count FROM memory_proposals WHERE campaign_id=%s AND status='pending'", (campaign_id,)).fetchone()["count"]
    return {"campaignId":campaign_id,"ownerEmail":owner["email"],"canon":{row["visibility"]:row["count"] for row in rows},"pendingProposals":pending}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner-email", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(seed(args.owner_email), indent=2))
    except ValueError as error:
        parser.exit(1, f"{error}\n")


if __name__ == '__main__':
    main()
