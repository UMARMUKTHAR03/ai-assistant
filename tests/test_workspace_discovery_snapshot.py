"""The signed-in discovery preview is derived only from the archived metadata."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class WorkspaceDiscoverySnapshotTests(unittest.TestCase):
    def test_exact_archived_id_name_category_counts_without_provider_routes(self):
        source = (ROOT / "web/js/profile.js").read_text(encoding="utf-8")
        preview = json.JSONDecoder().raw_decode(
            source.split("const workspaceDiscovery=", 1)[1].replace("{total:", '{"total":', 1).replace(",sections:", ',"sections":', 1)
        )[0]
        archived = (ROOT / "guest/before-login/data/plugin-catalog.js").read_text(encoding="utf-8")
        manifest = json.JSONDecoder().raw_decode(archived.split("const referenceManifest = ", 1)[1])[0]
        by_id = {r["id"]: r for r in manifest["records"]}
        assert set(preview) == {"total", "sections"}
        self.assertEqual(preview["total"], len(by_id))
        self.assertEqual(preview["total"], 6900)
        self.assertEqual(len(preview["sections"]), len(manifest["categories"]))
        for section, original in zip(preview["sections"], manifest["categories"]):
            self.assertEqual(section, {
                "slug": original["slug"], "name": original["name"], "count": len(original["order"]),
                "examples": [[id_, by_id[id_]["name"]] for id_ in original["overview"] if id_ in by_id],
            })


if __name__ == "__main__":
    unittest.main()
