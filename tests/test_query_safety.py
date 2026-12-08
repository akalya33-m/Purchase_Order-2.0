import ast
import unittest
from pathlib import Path

from backend.matching_service import HybridMatcher


class _RecordingCursor:
    def __init__(self):
        self.calls = []

    def execute(self, query, parameters=None):
        self.calls.append((query, parameters))

    def fetchall(self):
        return []


class _RecordingDatabase:
    def __init__(self):
        self.recording_cursor = _RecordingCursor()

    def cursor(self):
        return self.recording_cursor


class QuerySafetyTests(unittest.TestCase):
    def test_user_search_text_is_bound_instead_of_joined_into_sql(self):
        injected_text = "' OR 1=1 --"
        database = _RecordingDatabase()

        HybridMatcher().retrieve_candidates(database, injected_text)

        self.assertEqual(len(database.recording_cursor.calls), 2)
        for query, parameters in database.recording_cursor.calls:
            self.assertNotIn(injected_text, query)
            self.assertIn(injected_text, parameters)

    def test_backend_does_not_pass_f_strings_directly_to_execute(self):
        backend_dir = Path(__file__).resolve().parents[1] / "backend"
        for source_path in backend_dir.glob("*.py"):
            tree = ast.parse(source_path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "execute"
                    and node.args
                ):
                    self.assertNotIsInstance(
                        node.args[0],
                        ast.JoinedStr,
                        f"Interpolated SQL passed directly to execute at {source_path.name}:{node.lineno}",
                    )
