import unittest

from backend.app import _outline_from_prep
from backend.schemas import SessionPrepOutput


class PrepOutlineTests(unittest.TestCase):
    def test_every_generated_section_reaches_the_gm(self):
        outline = _outline_from_prep(SessionPrepOutput(
            title="t", summary="s", opening_scene="Fog rolls in",
            main_beats=[{"title": "Search", "description": "Check the mill"}],
            npcs=["Mara"], faction_moves=["The guild doubles the tariff"],
            encounters=["Wolves"], clues=["Silver amulet"],
            open_questions_for_gm=["Who took him?"],
        ))
        self.assertEqual(outline, [
            "Opening: Fog rolls in",
            "Search: Check the mill",
            "NPC: Mara",
            "Faction move: The guild doubles the tariff",
            "Encounter: Wolves",
            "Clue: Silver amulet",
            "Open question: Who took him?",
        ])

    def test_summary_is_used_when_no_sections_were_generated(self):
        self.assertEqual(_outline_from_prep(SessionPrepOutput(title="t", summary="Only this")), ["Only this"])


if __name__ == "__main__":
    unittest.main()
