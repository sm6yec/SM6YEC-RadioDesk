"""Real browser + HTTP + simulated TCP radio acceptance test."""
import json,sys,threading,time,os
from pathlib import Path
from playwright.sync_api import sync_playwright
from test_spot_publisher import Radio, spots, until, SpotPublisher, FlexConnection, AppError, panadapter_command, SpotterServer, RES
sys.path.insert(0,str(RES))
from spotter import BANDS
r=Radio();server=SpotterServer(0,r.server_address[1])
server.spot_publisher.close(.1)
data=spots(120)
for i,s in enumerate(data):
 s.update(id='DX:'+str(i),band='20 m',continent='Europe',latitude=55,longitude=12,park='',freshUntil=time.time()+3600)
activations=[dict(s,program='POTA',id='POTA:'+str(i),call='N'+str(i)+'AA',reference='US-1234') for i,s in enumerate(data)]
class Feed:
 def panadapter_spots(self,f):return list(data if f.get('program')=='DX' else activations)
 def snapshot(self,dx=False,filters=None):return dict(spots=data if dx else activations,updated=int(time.time()),error=None,bands=[b[0] for b in BANDS],bandRanges=BANDS,retryIn=60,received=120)
server.feed=Feed()
server.spot_publisher=SpotPublisher(lambda host:FlexConnection('127.0.0.1',r.server_address[1]),server.feed.panadapter_spots,panadapter_command,AppError,interval=.03,pace=0)
t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
errors=[]
try:
 with sync_playwright() as p:
  browser=p.chromium.launch(executable_path=os.environ.get('SPOTTER_TEST_CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox'])
  page=browser.new_page(viewport={'width':1500,'height':1000});page.on('pageerror',lambda e:errors.append(str(e)))
  page.route('**/api/qrz',lambda route:route.fulfill(json={'connected':False,'remembered':False}))
  page.route('**/api/propagation',lambda route:route.fulfill(json={'solar':{'available':False},'stations':[]}))
  page.goto(server.origin);page.wait_for_selector('#rows tr')
  assert page.locator('#panadapter-limit').count()==0
  # Connect the real UI to the loopback emulator via the normal HTTP endpoint.
  page.locator('#host').fill('127.0.0.1');page.locator('#connect').click()
  page.wait_for_function("document.getElementById('panadapter').disabled===false")
  page.locator('#panadapter').check()
  until(lambda:len(r.spots)==120)
  page.locator('#layout-dx').click()
  until(lambda:len(r.spots)==120 and all(f['callsign'].startswith('K') for f in r.spots.copy().values()))
  # Keep a foreign-program marker through stop/restart and rapid view changes.
  foreign=r.foreign()
  page.locator('#panadapter').uncheck();until(lambda:len(r.spots)==1)
  assert foreign in r.spots
  page.locator('#panadapter').check();until(lambda:len(r.spots)==121)
  page.locator('#layout-station-toggle').click();until(lambda:len(r.spots)==1)
  page.locator('#layout-station-toggle').click();until(lambda:len(r.spots)==121)
  for _ in range(3):
   page.locator('#layout-pota').click();page.locator('#layout-dx').click()
  until(lambda:len(r.spots)==121 and all(f['callsign'].startswith('K') or i==foreign for i,f in r.spots.copy().items()))
  page.screenshot(path=str(Path(__file__).parent/'spot-ui-desktop.png'),full_page=True)
  page.set_viewport_size({'width':650,'height':950});page.wait_for_timeout(300)
  page.reload();page.wait_for_selector('#rows tr');assert page.locator('#panadapter-limit').count()==0
  until(lambda:len(r.spots)==1)
  assert not errors,errors
  browser.close()
  print('PASS: real browser/HTTP/TCP; all 120 spots, no count selector; explicit stop; DX/Activations switches; foreign marker retained; station controls off/on; rapid changes; reload cleanup; compact/mobile UI; no page errors.')
finally:
 server.shutdown();server.server_close();t.join(1);r.stop()
