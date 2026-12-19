import unittest
from unittest.mock import patch

from benchmark_voices import benchmark


class BenchmarkTests(unittest.TestCase):
    def test_reports_groups_and_counts_pages_needing_correction(self):
        clarinet = {"instrument": "Clarinet", "voice": "2", "key": "Bb"}
        unknown = {"instrument": "Unknown_Instrument", "voice": "", "key": ""}
        groups = [
            {**clarinet, "pages": [0]},
            {**unknown, "pages": [1]},
            {**clarinet, "pages": [2]},
        ]
        expected = {"groups": [{**clarinet, "pages": [0, 1]}, {**clarinet, "pages": [2]}]}
        with patch("benchmark_voices.analyze_pdf_voices", return_value={"groups": groups, "page_count": 3}):
            report = benchmark("score.pdf", "English", expected)
            without_reference = benchmark("score.pdf", "English")
            with self.assertRaisesRegex(ValueError, "every page"):
                benchmark("score.pdf", "English", {"groups": groups[:1]})
        self.assertEqual(report["page_count"], 3)
        self.assertEqual(report["detected_parts"], [clarinet])
        self.assertEqual(report["groups"], groups)
        self.assertEqual(report["unknown_pages"], [1])
        self.assertTrue(report["potential_duplicates"])
        self.assertGreaterEqual(report["duration_seconds"], 0)
        self.assertEqual(report["manual_corrections"], 2)
        self.assertIsNone(without_reference["manual_corrections"])
