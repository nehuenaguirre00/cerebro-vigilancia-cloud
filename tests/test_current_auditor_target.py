import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class CurrentAuditorTargetTests(unittest.TestCase):
    def read(self, relative_path):
        return (ROOT / relative_path).read_text(encoding="utf-8")

    def test_config_defaults_to_current_auditor_repository(self):
        config = self.read("core/config.py")
        self.assertIn('os.getenv("REPO2_OWNER", "nehuenaguirre2002")', config)
        self.assertIn('os.getenv("REPO2_NAME", "auditor")', config)
        self.assertNotIn('"nehuenaguirre1998"', config)
        self.assertNotIn('"auditor-normalizador-cloud"', config)

    def test_cloud_workflow_pins_auditor_target_not_legacy_secrets(self):
        workflow = self.read(".github/workflows/cerebro_cloud.yml")
        self.assertIn("REPO2_OWNER: nehuenaguirre2002", workflow)
        self.assertIn("REPO2_NAME: auditor", workflow)
        self.assertIn("REPO2_TOKEN: ${{ secrets.REPO2_TOKEN }}", workflow)
        self.assertNotIn("secrets.REPO2_OWNER", workflow)
        self.assertNotIn("secrets.REPO2_NAME", workflow)

    def test_inspector_checks_the_scheduled_auditor_run(self):
        inspector = self.read("recolectores/github_inspector.py")
        self.assertIn('run.get("event") == "schedule"', inspector)
        self.assertIn("minutos_desde_ultima_corrida_programada", inspector)
        self.assertIn("/actions/runs?event=schedule&per_page=1", inspector)

    def test_auditor_uses_current_source_files(self):
        inspector = self.read("recolectores/github_inspector.py")
        self.assertIn('"main_auditor.py"', inspector)
        self.assertIn('"core/supabase_dual.py"', inspector)
        self.assertIn('"core/config.py"', inspector)
        self.assertNotIn('"main.py"', inspector)

    def test_gemini_context_names_current_auditor(self):
        prompt = self.read("analizador/cerebro_gemini.py")
        self.assertIn("nehuenaguirre2002/auditor", prompt)
        self.assertNotIn("auditor-normalizador-cloud", prompt)

    def test_cerebro_logs_observed_repositories(self):
        main = self.read("main_cerebro.py")
        self.assertIn("[GITHUB TARGETS]", main)
        self.assertIn("[AUDITOR SCHEDULE]", main)


if __name__ == "__main__":
    unittest.main()
