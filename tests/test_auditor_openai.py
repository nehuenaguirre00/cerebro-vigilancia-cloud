import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from auditor_openai.config import AuditorConfig
from auditor_openai.engine import OpenAIAuditor
from auditor_openai.memory import AuditMemory
from auditor_openai.models import AuditPayload
from auditor_openai.reportes import parse_audit_payload, render_markdown
from auditor_openai.tools import RepositoryTools


def make_config(root: Path, **overrides):
    values = dict(
        api_key="test-key", model="test-model", reasoning_effort="high",
        timeout_seconds=10, max_retries=0, max_tool_calls=4,
        max_output_tokens=2000, max_file_bytes=40000,
        max_tool_result_chars=10000, audit_dir=root / ".auditor_openai",
        allow_tests=False, github_token="", github_repository="",
    )
    values.update(overrides)
    return AuditorConfig(**values)


class FakeResponses:
    def __init__(self, responses):
        self.responses_list = list(responses)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.responses_list.pop(0)


class AuditorTests(unittest.TestCase):
    def test_config_defaults_and_effort_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AuditorConfig.from_env(Path(tmp))
            self.assertEqual(cfg.reasoning_effort, "high")
            self.assertEqual(cfg.model, "gpt-6.3-astra")
            old = os.environ.get("OPENAI_REASONING_EFFORT")
            os.environ["OPENAI_REASONING_EFFORT"] = "turbo"
            try:
                with self.assertRaises(ValueError):
                    AuditorConfig.from_env(Path(tmp))
            finally:
                if old is None:
                    os.environ.pop("OPENAI_REASONING_EFFORT", None)
                else:
                    os.environ["OPENAI_REASONING_EFFORT"] = old

    def test_secret_files_are_not_readable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env").write_text("OPENAI_API_KEY=sk-super-secret", encoding="utf-8")
            tools = RepositoryTools(root, make_config(root))
            result = tools.execute("read_file", {"path": ".env", "start_line": None, "end_line": None, "max_chars": 1000})
            self.assertIn("error", result)

    def test_path_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tools = RepositoryTools(root, make_config(root))
            self.assertIn("error", tools.execute("read_file", {"path": "../outside", "start_line": 1, "end_line": 2, "max_chars": 500}))

    def test_memory_persists_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            memory = AuditMemory(root / "history.sqlite3")
            report = {"audit_id": "a1", "created_at": "2026-01-01T00:00:00Z", "repository": "owner/repo",
                      "commit_sha": "abc", "model": "m", "findings": []}
            memory.save(report)
            self.assertEqual(memory.recent(1)[0]["audit_id"], "a1")

    def test_report_schema_and_markdown(self):
        data = {
            "overall_status": "HEALTHY", "summary": "Sin problemas demostrados.", "findings": []
        }
        parsed = parse_audit_payload(json.dumps(data))
        self.assertEqual(parsed.overall_status, "HEALTHY")
        md = render_markdown({
            "audit_id": "a", "created_at": "now", "repository": "r", "commit_sha": "c",
            "model": "m", "reasoning_effort": "high", "overall_status": "HEALTHY",
            "summary": "OK", "findings": [], "usage": {}, "tool_calls": [],
        })
        self.assertIn("No se registraron hallazgos", md)

    def test_function_call_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("Proyecto de prueba", encoding="utf-8")
            call = SimpleNamespace(type="function_call", name="list_files", call_id="call-1",
                                   arguments=json.dumps({"path": ".", "max_files": 20}))
            first = SimpleNamespace(output=[call], usage=None, output_text="")
            final_payload = {
                "overall_status": "HEALTHY", "summary": "Sin hallazgos.", "findings": []
            }
            second = SimpleNamespace(output=[], output_text=json.dumps(final_payload),
                                     usage=SimpleNamespace(input_tokens=10, output_tokens=20,
                                         input_tokens_details=SimpleNamespace(cached_tokens=0),
                                         output_tokens_details=SimpleNamespace(reasoning_tokens=5)),
                                     _request_id="req-test")
            fake = SimpleNamespace(responses=FakeResponses([first, second]))
            config = make_config(root)
            report = OpenAIAuditor(root, config, client=fake).audit("Analiza el proyecto")
            self.assertEqual(report["overall_status"], "HEALTHY")
            self.assertEqual(len(report["tool_calls"]), 1)
            self.assertEqual(report["usage"]["reasoning_tokens"], 5)
            self.assertEqual(len(fake.responses.calls), 2)
            self.assertEqual(fake.responses.calls[1]["input"][-1]["type"], "function_call_output")

    def test_tests_are_disabled_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = RepositoryTools(root, make_config(root)).run_tests()
            self.assertTrue(result["blocked"])


if __name__ == "__main__":
    unittest.main()
