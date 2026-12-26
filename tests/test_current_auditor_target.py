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

    def test_auditor_manual_run_does_not_hide_stale_schedule(self):
        from main_cerebro import _detectar_alertas_duras

        repos = {
            "repo1": {"minutos_desde_ultima_corrida": 2},
            "repo2": {
                "minutos_desde_ultima_corrida": 2,
                "minutos_desde_ultima_corrida_programada": 60,
                "ultima_corrida_programada": {"url": "https://example.test/scheduled-run"},
            },
        }
        supabase = {"scrapers_db": {}, "maestro_db": {}}
        alerts = _detectar_alertas_duras(repos["repo1"], repos["repo2"], supabase)

        auditor_alerts = [a for a in alerts if a.id_unico == "hard_trigger_muerto_repo_auditor"]
        self.assertEqual(len(auditor_alerts), 1)
        self.assertIn("60 min", auditor_alerts[0].titulo)
        self.assertIn("scheduled-run", auditor_alerts[0].diagnostico_cruzado)

    def test_recent_manual_run_does_not_create_false_auditor_healthy_signal(self):
        from main_cerebro import _detectar_alertas_duras

        repos = {
            "repo1": {"minutos_desde_ultima_corrida": 2},
            "repo2": {
                "minutos_desde_ultima_corrida": 1,
                "minutos_desde_ultima_corrida_programada": 20,
                "ultima_corrida_programada": {"url": "https://example.test/scheduled-run"},
            },
        }
        supabase = {"scrapers_db": {}, "maestro_db": {}}
        alerts = _detectar_alertas_duras(repos["repo1"], repos["repo2"], supabase)
        self.assertNotIn("hard_trigger_muerto_repo_auditor", [a.id_unico for a in alerts])

    def test_missing_auditor_schedule_is_reported_as_unverified(self):
        from main_cerebro import _detectar_alertas_duras

        repos = {
            "repo1": {"minutos_desde_ultima_corrida": 2},
            "repo2": {
                "minutos_desde_ultima_corrida": 1,
                "minutos_desde_ultima_corrida_programada": None,
            },
        }
        supabase = {"scrapers_db": {}, "maestro_db": {}}
        alerts = _detectar_alertas_duras(repos["repo1"], repos["repo2"], supabase)
        self.assertIn("hard_auditor_schedule_sin_evidencia", [a.id_unico for a in alerts])



if __name__ == "__main__":
    unittest.main()
