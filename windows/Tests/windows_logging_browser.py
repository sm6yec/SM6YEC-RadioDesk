import sys,json,threading,socket,os
from pathlib import Path
from playwright.sync_api import sync_playwright
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'Resources'))
from spotter import SpotterServer,BANDS
server=SpotterServer(0,4992);t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
try:
 with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as udp,sync_playwright() as p:
  udp.bind(('127.0.0.1',0));udp.settimeout(2)
  options={'headless':True}
  if os.environ.get('SPOTTER_TEST_CHROMIUM'):options['executable_path']=os.environ['SPOTTER_TEST_CHROMIUM']
  if sys.platform.startswith('linux'):options['args']=['--no-sandbox']
  browser=p.chromium.launch(**options)
  page=browser.new_page(viewport={'width':1600,'height':1050});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  def api(route):
   path=route.request.url.split(server.origin)[-1]
   if path=='/api/qso/log':route.continue_();return
   data={'spots':[],'bands':[b[0] for b in BANDS],'bandRanges':BANDS,'updated':0,'retryIn':60} if path.startswith('/api/spots') else {}
   route.fulfill(status=200,content_type='application/json',body=json.dumps(data))
  page.route('**/api/**',api);page.goto(server.origin);page.wait_for_timeout(500)
  page.locator('.spot-log-options>summary').click()
  page.locator('#log4om-adif-port').fill(str(udp.getsockname()[1]));page.locator('#log4om-adif-port').dispatch_event('change')
  page.locator('#qso-form [name=call]').fill('SM6YEC');page.locator('#qso-form [name=frequency]').fill('14.250000');page.locator('#qso-form [name=mode]').select_option('USB')
  page.locator('#qso-form [name=program]').select_option('POTA');page.locator('#qso-form [name=reference]').fill('SE-1000')
  page.locator('#qso-submit').click();page.wait_for_timeout(300)
  data=udp.recv(4096).decode();assert '<CALL:6>SM6YEC' in data and '<POTA_REF:7>SE-1000' in data,data
  assert 'sent to Log4OM via ADIF' in page.locator('#qso-status').inner_text();assert page.locator('#qso-submit').is_disabled()
  assert not errors,errors
  page.reload();page.wait_for_timeout(350);assert page.locator('#log4om-adif-port').input_value()==str(udp.getsockname()[1])
  browser.close();print('PASS: actual form → token-protected HTTP → ADIF UDP; reference preserved, double submission blocked, Windows port retained.')
finally:server.shutdown();server.server_close();t.join(1)
