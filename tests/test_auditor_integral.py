import tempfile, unittest
from pathlib import Path
from auditor_integral.scanner import collect, static_checks
from auditor_integral.engine import AuditorIntegral
from auditor_integral.models import Sintesis
class Tests(unittest.TestCase):
 def test_gemini_uses_json_mode_without_unsupported_response_schema(self):
  class Response:
   text='{"estado":"HEALTHY","resumen":"ok","areas_cubiertas":[],"areas_no_verificadas":[],"prioridades":[]}'
  class Models:
   def generate_content(self, **kwargs):
    self.kwargs=kwargs
    assert kwargs['config'].response_mime_type == 'application/json'
    assert kwargs['config'].response_schema is None
    return Response()
  auditor=AuditorIntegral.__new__(AuditorIntegral); auditor.client=type('Client',(),{})(); auditor.client.models=Models(); auditor.models=['fake-model']
  data,model=auditor.generate('prompt',Sintesis)
  self.assertEqual(model,'fake-model'); self.assertEqual(data['estado'],'HEALTHY')
 def test_secret_and_venv_excluded(self):
  with tempfile.TemporaryDirectory() as t:
   r=Path(t); (r/'.env').write_text('TOKEN=secret'); (r/'.env.example').write_text('TOKEN='); (r/'.venv').mkdir(); (r/'.venv'/'bad.py').write_text('x')
   items,_=collect(r); paths={x['path'] for x in items}; self.assertNotIn('.env',paths); self.assertNotIn('.venv/bad.py',paths); self.assertIn('.env.example',paths)
 def test_syntax_error_confirmed(self):
  with tempfile.TemporaryDirectory() as t:
   r=Path(t); (r/'bad.py').write_text('def broken(:\n pass'); items,_=collect(r); f=static_checks(r,items); self.assertTrue(any(x['clasificacion']=='CONFIRMED_ERROR' for x in f))
 def test_secret_pattern_is_potential(self):
  with tempfile.TemporaryDirectory() as t:
   r=Path(t); (r/'settings.py').write_text("api_key = 'abcdefghijklmnopqrstu'"); items,_=collect(r); f=static_checks(r,items); self.assertTrue(any(x['clasificacion']=='POTENTIAL_RISK' for x in f))
if __name__=='__main__': unittest.main()
