from __future__ import annotations
import ast, hashlib, re
from collections import Counter
from pathlib import Path
IGNORAR={'.git','.venv','venv','env','__pycache__','node_modules','dist','build','.pytest_cache','.mypy_cache','.ruff_cache','.auditor_openai','.auditor_integral'}
EXT={'.py','.md','.rst','.txt','.toml','.yaml','.yml','.json','.ini','.cfg','.conf','.sql','.sh','.html','.js','.ts','.tsx','.jsx','.css','.lock'}
SECRET_NAMES={'.env','.env.local','.env.production','credentials.json','id_rsa','id_ed25519'}
PATTERNS=[('possible_secret',re.compile(r"(?i)(api[_-]?key|secret|token|password)\s*[:=]\s*['\"][^'\"]{12,}['\"]")),('private_key',re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----')),('debug_mode',re.compile(r'(?i)(debug\s*=\s*true|FLASK_DEBUG\s*=\s*1)'))]
def sensible(p):
 n=p.name.lower()
 return not (n in SECRET_NAMES or (n.startswith('.env') and n not in {'.env.example','.env.template'}) or n.endswith(('.pem','.key','.p12','.pfx')) or any(x.lower() in {'secrets','credentials','private'} for x in p.parts))
def collect(root,max_files=500,max_bytes=60000):
 root=root.resolve(); items=[]; skipped=[]; counts=Counter()
 for p in sorted(root.rglob('*')):
  try: rel=p.relative_to(root)
  except ValueError: continue
  if any(x in IGNORAR for x in rel.parts) or p.is_symlink() or not p.is_file() or not sensible(rel): continue
  if p.name not in {'Dockerfile','Makefile','.gitignore','.env.example','.env.template'} and p.suffix.lower() not in EXT: continue
  if len(items)>=max_files: skipped.append('Se alcanzó el límite de archivos'); break
  try:
   size=p.stat().st_size
   if size>max_bytes: skipped.append(str(rel)+': supera límite'); continue
   raw=p.read_bytes(); content=raw.decode('utf-8')
  except (OSError,UnicodeDecodeError): skipped.append(str(rel)+': no legible UTF-8'); continue
  counts[p.suffix.lower() or p.name]+=1
  items.append({'path':rel.as_posix(),'content':content,'sha256':hashlib.sha256(raw).hexdigest(),'bytes':size})
 return items,{'files_indexed':len(items),'extensions':dict(counts),'skipped':skipped,'truncated':bool(skipped)}
def static_checks(root,items):
 findings=[]
 for item in items:
  path=item['path']; content=item['content']
  if path.endswith('.py'):
   try: ast.parse(content,filename=path)
   except SyntaxError as e: findings.append({'id':'syntax-'+hashlib.sha1(path.encode()).hexdigest()[:8],'titulo':'Error de sintaxis Python','area':'correctness','severidad':'HIGH','clasificacion':'CONFIRMED_ERROR','confianza':1.0,'archivos':[path],'evidencia':[f'{path}:{e.lineno}: {e.msg}'],'descripcion':'El archivo no puede analizarse como Python válido.','impacto':'El módulo no podrá importarse o ejecutarse correctamente.','recomendacion':'Corregir el error de sintaxis.','validacion':['Ejecutar python -m compileall.']})
  for label,rx in PATTERNS:
   for n,line in enumerate(content.splitlines(),1):
    if rx.search(line):
     findings.append({'id':label+'-'+hashlib.sha1((path+str(n)).encode()).hexdigest()[:8],'titulo':'Patrón que requiere revisión: '+label,'area':'security','severidad':'MEDIUM','clasificacion':'POTENTIAL_RISK','confianza':0.55,'archivos':[path],'evidencia':[f'{path}:{n}: [línea redactada]'],'descripcion':'Coincidencia heurística; no demuestra por sí sola una filtración.','impacto':'Si es un secreto real o configuración insegura, puede exponer credenciales.','recomendacion':'Verificar el contexto en entorno seguro; no compartir el valor.','validacion':['Revisar el valor en entorno seguro.','Ejecutar un escáner de secretos dedicado.']})
 return findings
