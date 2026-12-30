"""Run the entire page in jsdom against the TCP emulator. Requires Node + jsdom."""
from pathlib import Path
import os,subprocess,sys
base=Path(__file__).resolve().parent
server=subprocess.Popen([sys.executable,str(base/'dom_server.py')],stdout=subprocess.PIPE,text=True)
try:
 url=server.stdout.readline().strip()
 if not url.startswith('http://127.0.0.1:'):raise RuntimeError('Test server did not start.')
 env={**os.environ,'RADIODESK_TEST_URL':url}
 raise SystemExit(subprocess.run(['node',str(base/'full_dom.js')],env=env).returncode)
finally:
 server.terminate();server.wait(timeout=5)
