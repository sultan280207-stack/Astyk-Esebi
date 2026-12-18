import tempfile
import unittest
from pathlib import Path
import main as app

class IntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original_db = app.DB
        app.DB = Path(self.temp.name) / "test.db"
        app.init()
        self.data = dict(grain="Бидай", weight=25.5, humidity=12, supplier="Demo farm", received="2026-12-17")

    def tearDown(self):
        app.DB = self.original_db
        self.temp.cleanup()

    def test_save_and_verify(self):
        row_id = app.add_record(self.data)
        row = app.records()[0]
        self.assertEqual(row["id"], row_id)
        self.assertTrue(row["ok"])
        self.assertEqual([len(row["actual"][a]) for a in app.ALGORITHMS], [32,64,128])

    def test_change_detected(self):
        row_id = app.add_record(self.data)
        app.demo_change(row_id)
        row = app.records()[0]
        self.assertEqual(row["weight"],26.5)
        self.assertFalse(row["ok"])
        self.assertFalse(any(row["checks"].values()))

    def test_invalid(self):
        self.data["weight"] = -10
        with self.assertRaises(ValueError):
            app.add_record(self.data)

    def test_compare(self):
        row_id = app.add_record(self.data)
        result = app.compare(row_id)
        self.assertEqual([r["bits"] for r in result], [128,256,512])
        self.assertTrue(all(r["ms"] > 0 for r in result))

    def test_persistence(self):
        app.add_record(self.data)
        app.init()
        self.assertEqual(len(app.records()),1)

if __name__ == "__main__":
    unittest.main()
