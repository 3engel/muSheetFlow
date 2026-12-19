"""Confirmed split-dialog assignments must reach the job, the preview and the ZIP."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import fitz
from fastapi.testclient import TestClient

import api
import api_jobs
import core.processor
from core.voice_assignments import load_confirmed_assignment
from core.voice_split import split_pdf_by_groups

# Every OCR call in these tests returns this deliberately wrong suggestion.
WRONG_OCR = ({"instrument": "Trompete", "voice": "3", "key": "C"}, "Trompete 3 in C")
CROP = {"x": 0, "y": 0, "width": 100, "height": 100}


def make_score(path, headers):
    with fitz.open() as pdf:
        for header in headers:
            page = pdf.new_page()
            page.insert_text((72, 60), header, fontsize=18)
            page.insert_text((72, 400), "synthetic notes")
        pdf.set_metadata({"title": "Synthetische Serenade", "author": "Test Composer"})
        pdf.save(path)


class SplitSidecarTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.source = self.dir / "set.pdf"
        make_score(self.source, ["Horn 1 in F", "Horn 1 in F", "Flöte", "Unbekannt"])

    def test_keeps_assignment_per_generated_file_including_empty_fields(self):
        created = split_pdf_by_groups(str(self.source), [
            {"name": "Horn 1 F", "pages": [0], "assignment": {"instrument": "Horn", "voice": "1", "key": "F", "clef": ""}},
            # Same name, different content and a different confirmed voice.
            {"name": "Horn 1 F", "pages": [1], "assignment": {"instrument": "Horn", "voice": "2", "key": "F", "clef": ""}},
            # Intentionally empty voice and key must stay empty.
            {"name": "Flöte", "pages": [2], "assignment": {"instrument": "Flöte", "voice": "", "key": "", "clef": "Violin"}},
        ], str(self.dir), self.source.name)

        self.assertEqual(created, ["set_Horn 1 F.pdf", "set_Horn 1 F (2).pdf", "set_Flöte.pdf"])
        self.assertEqual(load_confirmed_assignment(self.dir, created[0])["voice"], "1")
        self.assertEqual(load_confirmed_assignment(self.dir, created[1])["voice"], "2")
        self.assertEqual(load_confirmed_assignment(self.dir, created[2]),
                         {"instrument": "Flöte", "voice": "", "key": "", "clef": "Violin"})

    def test_name_only_or_unknown_instrument_is_not_a_confirmation(self):
        created = split_pdf_by_groups(str(self.source), [
            {"name": "Horn 1 F", "pages": [0]},
            {"name": "Unknown", "pages": [3], "assignment": {"instrument": "Unknown_Instrument", "voice": "1"}},
            {"name": "Leer", "pages": [2], "assignment": {"instrument": "  "}},
        ], str(self.dir), self.source.name)
        for filename in created:
            self.assertIsNone(load_confirmed_assignment(self.dir, filename))
        self.assertFalse(any((self.dir / ".voice-assignments").glob("*.json")))

    def test_replaced_file_with_same_name_loses_confirmation(self):
        [created] = split_pdf_by_groups(str(self.source), [
            {"name": "Flöte", "pages": [2], "assignment": {"instrument": "Flöte"}},
        ], str(self.dir), self.source.name)
        make_score(self.dir / created, ["Oboe"])
        self.assertIsNone(load_confirmed_assignment(self.dir, created))


class ConfirmedAssignmentFlowTests(unittest.TestCase):
    """Run the regular API flow on synthetic PDFs with OCR stubbed to a wrong answer."""

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        uploads, exports = root / "uploads", root / "exports"
        uploads.mkdir()
        exports.mkdir()
        for target in (
            patch.object(api, "UPLOAD_DIR", str(uploads)), patch.object(api, "OUTPUT_DIR", str(exports)),
            patch.object(api_jobs, "UPLOAD_DIR", str(uploads)), patch.object(api_jobs, "OUTPUT_DIR", str(exports)),
            patch.dict(api_jobs.jobs_db, clear=True),
            patch.object(core.processor, "extract_instrument_name_ocr", return_value=WRONG_OCR),
        ):
            target.start()
            self.addCleanup(target.stop)
        self.exports = exports
        self.project = uploads / "Serenade"
        self.client = TestClient(api.app)
        self.client.post("/projects/", json={"name": "Serenade"})

    def upload(self, filename, headers):
        path = self.project.parent / f"_{filename}"
        make_score(path, headers)
        with path.open("rb") as stream:
            response = self.client.post("/projects/Serenade/upload", files={"files": (filename, stream, "application/pdf")})
        self.assertEqual(response.status_code, 200, response.text)

    def run_job(self):
        response = self.client.post("/projects/Serenade/export", json={"crop": CROP, "auto_deskew": False, "auto_enhance": False})
        job_id = response.json()["job_id"]
        self.assertEqual(api_jobs.jobs_db[job_id]["status"], "awaiting_assignment")
        results = self.client.get(f"/jobs/{job_id}/results").json()
        return job_id, {r["original_filename"]: r for r in results}

    def finalize(self, job_id, results):
        assignments = {r["temp_file"]: {f: r.get(f, "") for f in ("instrument", "voice", "key", "clef")}
                       for r in results.values()}
        request = {"assignments": assignments, "options": {}}
        preview = self.client.post(f"/jobs/{job_id}/export-preview", json=request).json()
        response = self.client.post(f"/jobs/{job_id}/finalize", json={**request, "preview_id": preview["preview_id"]})
        self.assertEqual(response.status_code, 200, response.text)
        with ZipFile(self.exports / response.json()["file"]) as archive:
            return [v["path"] for v in preview["manifest"]["voices"]], archive.namelist(), json.loads(archive.read("manifest.json"))

    def test_corrected_voice_reaches_job_preview_and_zip(self):
        self.upload("set.pdf", ["Klarinette 1 in B", "Klarinette 1 in B", "Horn in F"])
        # The analysis proposed "Klarinette 1 B" for both pages; the user corrects page 2 to voice 2.
        response = self.client.post("/projects/Serenade/files/set.pdf/split-voices", json={"groups": [
            {"name": "Klarinette 1 B", "pages": [0], "assignment": {"instrument": "Klarinette", "voice": "1", "key": "B", "clef": ""}},
            {"name": "Klarinette 2 B", "pages": [1], "assignment": {"instrument": "Klarinette", "voice": "2", "key": "B", "clef": ""}},
            {"name": "Horn", "pages": [2], "assignment": {"instrument": "Horn", "voice": "", "key": "", "clef": ""}},
        ]})
        self.assertEqual(response.status_code, 200, response.text)

        job_id, results = self.run_job()
        self.assertEqual(set(results), {"set_Klarinette 1 B.pdf", "set_Klarinette 2 B.pdf", "set_Horn.pdf"})
        second = results["set_Klarinette 2 B.pdf"]
        self.assertEqual((second["instrument"], second["voice"], second["key"], second["assignment_source"]),
                         ("Klarinette", "2", "B", "confirmed"))
        # OCR must not refill the intentionally empty voice and key.
        self.assertEqual((results["set_Horn.pdf"]["voice"], results["set_Horn.pdf"]["key"]), ("", ""))

        paths, names, manifest = self.finalize(job_id, results)
        expected = {"Unassigned/Synthetische Serenade - Klarinette 1.pdf",
                    "Unassigned/Synthetische Serenade - Klarinette 2.pdf",
                    "Unassigned/Synthetische Serenade - Horn.pdf"}
        self.assertEqual(set(paths), expected)
        self.assertTrue(expected <= set(names))
        self.assertEqual({v["voice"] for v in manifest["voices"] if v["instrument"] == "Klarinette"}, {"1", "2"})

    def test_language_change_keeps_confirmed_assignment(self):
        self.upload("set.pdf", ["Horn in F"])
        self.client.post("/projects/Serenade/files/set.pdf/split-voices", json={"groups": [
            {"name": "Horn", "pages": [0], "assignment": {"instrument": "Horn", "voice": "2", "key": "F", "clef": ""}},
        ]})
        job_id, _ = self.run_job()
        self.client.post(f"/jobs/{job_id}/language", json={"language": "English"})
        [result] = self.client.get(f"/jobs/{job_id}/results").json()
        self.assertEqual((result["instrument"], result["voice"], result["key"]), ("Horn", "2", "F"))

    def test_older_import_without_confirmation_uses_ocr_suggestion(self):
        # An older split client sent only names; a plain upload was never split.
        self.upload("set.pdf", ["Flöte", "Oboe"])
        self.client.post("/projects/Serenade/files/set.pdf/split-voices",
                         json={"groups": [{"name": "Flöte", "pages": [0]}, {"name": "Oboe", "pages": [1]}]})
        self.upload("single.pdf", ["Tuba"])

        job_id, results = self.run_job()
        for result in results.values():
            self.assertEqual(result["assignment_source"], "ocr")
            self.assertEqual(result["instrument"], "Trompete")
        # Manual correction in the job review remains possible.
        edited = [{**r, "instrument": "Tuba", "voice": ""} if name == "single.pdf" else r for name, r in results.items()]
        self.client.post(f"/jobs/{job_id}/results", json=edited)
        stored = {r["original_filename"]: r for r in self.client.get(f"/jobs/{job_id}/results").json()}
        self.assertEqual(stored["single.pdf"]["instrument"], "Tuba")

    def test_confirmation_survives_restart_and_deleting_file_removes_it(self):
        self.upload("set.pdf", ["Posaune 1", "Posaune 1"])
        self.client.post("/projects/Serenade/files/set.pdf/split-voices", json={"groups": [
            {"name": "Posaune 1", "pages": [0], "assignment": {"instrument": "Posaune", "voice": "1", "key": "", "clef": "Bass"}},
            {"name": "Posaune 1", "pages": [1], "assignment": {"instrument": "Posaune", "voice": "2", "key": "", "clef": "Tenor"}},
        ]})
        # Simulate a restart: in-memory job state is gone, only disk state remains.
        api_jobs.jobs_db.clear()
        api_jobs.load_jobs(recover_interrupted=True)
        _, results = self.run_job()
        self.assertEqual(results["set_Posaune 1.pdf"]["voice"], "1")
        self.assertEqual(results["set_Posaune 1.pdf"]["clef"], "Bass")
        self.assertEqual(results["set_Posaune 1 (2).pdf"]["voice"], "2")
        self.assertEqual(results["set_Posaune 1 (2).pdf"]["clef"], "Tenor")

        self.client.request("DELETE", "/projects/Serenade/files", json=["set_Posaune 1.pdf"])
        self.assertFalse((self.project / ".voice-assignments" / "set_Posaune 1.pdf.json").exists())


if __name__ == "__main__":
    unittest.main()
