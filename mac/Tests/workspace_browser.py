import sys,json,time,threading,os
from pathlib import Path
from datetime import datetime,timezone
from playwright.sync_api import sync_playwright
BASE=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(BASE/'SM6YEC RadioDesk 2.1.app/Contents/Resources'))
from spotter import SpotterServer,BANDS
server=SpotterServer(0,4992)
thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
stamp=datetime.now(timezone.utc).isoformat()
spots=[dict(id=f'POTA:{i}',program='POTA',call=['SM6YEC','SM6UNC','SA6FCC','DL1ABC','G4XYZ'][i%5],reference=f'SE-{1000+i}',park='Nature reserve',hz=14050000+i*1000,band=['80 m','160 m','20 m'][i%3],mode='CW',time=int(time.time())-i*30,continent='Europe',latitude=55+(i%7),longitude=5+(i%16),freshUntil=time.time()+3600) for i in range(40)]
posts=[]
spot_queries=[]
def api(route):
 path=route.request.url.split(server.origin)[-1]
 if route.request.method=='POST':posts.append(path)
 if path.startswith('/api/spots'):
  spot_queries.append(path)
  data=dict(spots=[{**s,'program':'DX','reference':'','location':'Sweden','spotter':'SM6UNC','mode':['SSB','USB','LSB','AM','FM','PHONE','CW','FT8'][i%8],'modeType':'PHONE' if i%8<6 else 'CW' if i%8==6 else 'DATA'} for i,s in enumerate(spots)] if 'program=DX' in path else spots,updated=int(time.time()),error=None,bands=[x[0] for x in BANDS],bandRanges=BANDS,retryIn=60,received=40)
 elif path=='/api/propagation':
  data=dict(solar=dict(available=True,updated=stamp,sfi=91,a=4,k=3,bands=[dict(band=b,day=d,night=n) for b,d,n in [('80–40m','Poor','Fair'),('30–20m','Good','Good'),('17–15m','Fair','Fair'),('12–10m','Poor','Poor')]]),muf=dict(available=True,updated=stamp,value=18.4,confidence=90))
  data['stations']=[dict(code=code,station=name,latitude=lat,longitude=lon,available=True,updated=stamp,value=18.4,confidence=90) for code,name,lat,lon in [('JR055','Juliusruh, Germany',54.6,13.4),('BC840','Boulder, USA',40,-105),('CN53L','Sydney, Australia',-33.9,151.2)]]
 elif path=='/api/qrz':data=dict(connected=False,remembered=False)
 elif path=='/api/version':route.fulfill(status=200,body='81');return
 else:data={}
 route.fulfill(status=200,content_type='application/json',body=json.dumps(data))
try:
 with sync_playwright() as p:
  launch={'headless':True}
  if os.environ.get('SPOTTER_TEST_CHROMIUM'):launch['executable_path']=os.environ['SPOTTER_TEST_CHROMIUM']
  if sys.platform.startswith('linux'):launch['args']=['--no-sandbox']
  browser=p.chromium.launch(**launch)
  page=browser.new_page(viewport={'width':1600,'height':1050})
  errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('console',lambda m: errors.append(m.text) if m.type=='error' else None)
  page.route('**/api/**',api)
  page.goto(server.origin);page.wait_for_timeout(1000)
  assert page.locator('.top').is_hidden()
  assert page.locator('.compact-identity p').inner_text()=='Your companion for DX and park hunting'
  assert page.locator('.compact-header-art').evaluate('(e)=>e.complete&&e.naturalWidth>0')
  assert page.locator('.compact-header #quit').is_visible()
  assert page.locator('.compact-header').bounding_box()['height']<130
  assert page.locator('.workspace-spots .tools .panadapter-option').bounding_box()['height']<30
  def band_single_line():
    return page.locator('#rows td.spot-band').evaluate_all('(cells)=>cells.every(e=>{const r=document.createRange();r.selectNodeContents(e);return r.getClientRects().length===1&&getComputedStyle(e).whiteSpace==="nowrap"})')
  def height():return int(page.locator('#workspace-spots').get_attribute('gs-h'))
  def rows_visible():
    return page.locator('#spot-table').evaluate('(e)=>{const box=e.getBoundingClientRect();return [...e.querySelectorAll("tbody tr")].filter(r=>{const b=r.getBoundingClientRect();return b.top>=box.top&&b.bottom<=box.top+e.clientHeight+1}).length}')
  def hidden_defaults():
    for panel in ['dvk','filters','qrz','propagation']:
      assert page.locator('#workspace-hidden>#workspace-'+panel).count()==1,panel
      assert page.locator('#quick-'+panel).get_attribute('aria-expanded')=='false'
  def extend_spots():
    handle=page.locator('#workspace-spots .ui-resizable-se');handle.scroll_into_view_if_needed();box=handle.bounding_box();before=height()
    page.mouse.move(box['x']+8,box['y']+8);page.mouse.down();page.mouse.move(box['x']+8,box['y']+104,steps=16);page.mouse.up();page.wait_for_timeout(350)
    assert height()>=before+3,(before,height())
    after=height();page.wait_for_timeout(300);assert height()==after
    return after
  # Select regionally without any location lookup leaving the local API.
  page.locator('#quick-propagation').click();page.wait_for_timeout(200)
  assert page.locator('#prop-muf').inner_text()=='—'
  page.locator('#prop-settings>summary').click()
  for grid,name in [('JO67AJ','Juliusruh'),('DN70','Boulder'),('QF56','Sydney')]:
    page.locator('#prop-grid').fill(grid);page.locator('#prop-station-choice').select_option('auto')
    page.locator('#prop-location-form button').click();page.wait_for_timeout(150)
    assert name in page.locator('#prop-station-info').inner_text()
    assert page.locator('#prop-muf').inner_text()=='18.4'
  page.locator('#prop-station-choice').select_option('JR055');page.locator('#prop-location-form button').click();page.wait_for_timeout(150)
  assert 'Manual' in page.locator('#prop-station-info').inner_text()
  assert 'Juliusruh' in page.locator('#prop-station-info').inner_text()
  page.reload();page.wait_for_timeout(500)
  assert 'Juliusruh' in page.locator('#prop-station-info').inner_text()
  assert page.locator('#prop-station-choice').input_value()=='JR055'
  page.locator('#quick-propagation').click();page.wait_for_timeout(200)
  chosen={}
  for workspace in ['pota','dx']:
    page.locator('#layout-'+workspace).click();page.wait_for_timeout(500)
    hidden_defaults()
    print(workspace,'height',height(),'visible',rows_visible())
    assert band_single_line()
    assert rows_visible()==10,(workspace,rows_visible())
    baseline=height()
    page.locator('#qso-form .qso-extra>summary').click();page.wait_for_timeout(250)
    assert height()==baseline
    assert page.locator('#workspace-qso .workspace-body').evaluate('(e)=>e.scrollHeight<=e.clientHeight+2')
    page.locator('#qso-form .qso-extra>summary').click();page.wait_for_timeout(250)
    assert height()==baseline
    for panel in ['dvk','filters','qrz','propagation']:
      page.locator('#quick-'+panel).click();page.wait_for_timeout(200)
      assert height()==baseline
      if panel=='dvk':
        assert int(page.locator('#workspace-dvk').get_attribute('gs-y'))==int(page.locator('#workspace-radio').get_attribute('gs-y'))+int(page.locator('#workspace-radio').get_attribute('gs-h'))
    assert page.locator('#workspace-qrz').get_attribute('gs-w')=='3'
    assert page.locator('#workspace-propagation').get_attribute('gs-w')=='3'
    assert page.locator('#workspace-dvk .workspace-body').evaluate('(e)=>e.scrollHeight<=e.clientHeight+2')
    page.locator('#quick-propagation').click();page.wait_for_timeout(200)
    assert page.locator('#workspace-qrz').get_attribute('gs-w')=='6'
    assert height()==baseline
    for panel in ['qrz','filters','dvk']:
      page.locator('#quick-'+panel).click();page.wait_for_timeout(150)
      assert height()==baseline
    page.locator('#layout-menu>summary').click();page.locator('#layout-edit').check();page.locator('#layout-menu>summary').click()
    chosen[workspace]=extend_spots()
    assert rows_visible()>10
  page.reload();page.wait_for_timeout(600)
  hidden_defaults();assert height()==chosen['dx']
  state=page.evaluate("JSON.parse(localStorage.getItem('spotter-workspaces-v7'))")
  assert state['version']==7
  for workspace in ['pota','dx']:
    page.locator('#layout-'+workspace).click();page.wait_for_timeout(250)
    assert height()==chosen[workspace]
  # One-time migration applies the requested defaults even to a prior open layout.
  older=json.loads(json.dumps(state));older['version']=6
  for layout in older['layouts'].values():
    for entry in layout['panels']:
      if entry['id'] in ['dvk','filters','qrz','propagation']:entry['hidden']=False
      if entry['id']=='spots':entry['h']=40;entry['preferredH']=40;entry.pop('defaultRows',None)
  page.evaluate("data=>{localStorage.setItem('spotter-workspaces-v6',JSON.stringify(data));localStorage.removeItem('spotter-workspaces-v7')}",older)
  page.reload();page.wait_for_timeout(700)
  hidden_defaults();assert rows_visible()==10
  # Defaults do not override a user's new visibility choices on each reload.
  page.locator('#quick-propagation').click();page.wait_for_timeout(200)
  page.reload();page.wait_for_timeout(600)
  assert page.locator('#workspace-propagation .propagation-bands').is_visible()
  page.set_viewport_size({'width':420,'height':850});page.wait_for_timeout(300)
  assert page.evaluate('document.body.scrollWidth<=innerWidth+1')
  assert band_single_line()
  assert page.locator('.compact-header-art').is_visible()
  assert page.locator('#quit').is_visible()
  page.locator('#quick-dvk').click();page.wait_for_timeout(250)
  assert page.locator('#workspace-dvk .workspace-body').evaluate('(e)=>e.scrollHeight<=e.clientHeight+2')
  page.set_viewport_size({'width':1600,'height':1050});page.wait_for_timeout(300)
  # Actual drag: a card must stay above Spots instead of being forced back below it.
  page.locator('#layout-dx').click();page.wait_for_timeout(250)
  page.set_viewport_size({'width':1600,'height':2100});page.wait_for_timeout(250)
  page.locator('#layout-menu>summary').click();page.locator('#layout-edit').check();page.locator('#layout-menu>summary').click()
  handle=page.locator('#workspace-map .panel-drag');handle.scroll_into_view_if_needed();source=handle.bounding_box();target=page.locator('#workspace-spots .panel-header').bounding_box()
  page.mouse.move(source['x']+12,source['y']+12);page.mouse.down();page.mouse.move(target['x']+100,target['y']+12,steps=40);page.mouse.up();page.wait_for_timeout(700)
  map_y=int(page.locator('#workspace-map').get_attribute('gs-y'));spots_y=int(page.locator('#workspace-spots').get_attribute('gs-y'))
  assert map_y<spots_y,(map_y,spots_y)
  page.reload();page.wait_for_timeout(600)
  assert int(page.locator('#workspace-map').get_attribute('gs-y'))<int(page.locator('#workspace-spots').get_attribute('gs-y'))
  # Optional cards detach from automatic pairing after a user move.
  page.locator('#layout-menu>summary').click();page.locator('#layout-edit').check();page.locator('#layout-menu>summary').click()
  if page.locator('#quick-qrz').get_attribute('aria-expanded')!='true':page.locator('#quick-qrz').click()
  if page.locator('#quick-propagation').get_attribute('aria-expanded')!='true':page.locator('#quick-propagation').click()
  page.wait_for_timeout(300)
  def drag_above(source_id,target_id):
    handle=page.locator('#workspace-'+source_id+' .panel-drag');handle.scroll_into_view_if_needed();source=handle.bounding_box();target=page.locator('#workspace-'+target_id+' .panel-header').bounding_box()
    page.mouse.move(source['x']+12,source['y']+12);page.mouse.down();page.mouse.move(target['x']+100,target['y']+12,steps=45);page.mouse.up();page.wait_for_timeout(650)
  drag_above('propagation','radio')
  assert int(page.locator('#workspace-propagation').get_attribute('gs-y'))<int(page.locator('#workspace-radio').get_attribute('gs-y'))
  drag_above('qrz','map')
  assert int(page.locator('#workspace-qrz').get_attribute('gs-x'))<6
  positions={id:page.locator('#workspace-'+id).evaluate('(e)=>({x:e.gridstackNode.x,y:e.gridstackNode.y,w:e.gridstackNode.w})') for id in ['qrz','propagation']}
  page.reload();page.wait_for_timeout(700)
  for id,expected in positions.items():
    assert page.locator('#workspace-'+id).evaluate('(e)=>({x:e.gridstackNode.x,y:e.gridstackNode.y,w:e.gridstackNode.w})')==expected
  assert page.locator('h1').inner_text()=='SM6YEC RadioDesk'
  assert page.locator('#quit').inner_text()=='Quit SM6YEC RadioDesk'
  assert page.title()=='SM6YEC RadioDesk | SM6YEC ON AIR'
  assert page.locator('footer').inner_text().endswith('v2.1 · build 81')
  # A standalone workspace keeps its own arrangement and logging visibility.
  normal={id:page.locator('#workspace-'+id).evaluate('(e)=>({x:e.gridstackNode.x,y:e.gridstackNode.y,w:e.gridstackNode.w,h:e.gridstackNode.h})') for id in ['spots','map']}
  before=len(posts)
  page.locator('#layout-station-toggle').click();page.wait_for_timeout(400)
  assert page.locator('#layout-station-toggle').inner_text()=='Station controls: Off'
  for id in ['radio','dvk','filters','qso']:assert page.locator('#workspace-hidden>#workspace-'+id).count()==1
  assert int(page.locator('#workspace-map').get_attribute('gs-h'))>=30
  page.evaluate("connectedHost='simulated-radio';radioSlices=[{id:0,letter:'A',owner:'sim',mhz:'14.250',mode:'USB'}]")
  page.locator('#rows .frequency').first.click();page.wait_for_timeout(1800)
  assert 'Tune your radio manually' in page.locator('#selection-status').inner_text()
  assert len(posts)==before
  page.evaluate("connectedHost='';radioSlices=[]")
  page.locator('#layout-menu>summary').click();page.locator('#layout-logging').check();page.locator('#layout-menu>summary').click();page.wait_for_timeout(250)
  assert page.locator('#workspace-qso').is_visible()
  for id in ['radio','dvk','filters']:assert page.locator('#workspace-hidden>#workspace-'+id).count()==1
  page.locator('#layout-pota').click();page.wait_for_timeout(250)
  assert page.locator('#workspace-hidden>#workspace-qso').count()==1
  page.locator('#layout-dx').click();page.wait_for_timeout(250)
  assert page.locator('#workspace-qso').is_visible()
  page.reload();page.wait_for_timeout(500)
  assert page.locator('#layout-station-toggle').inner_text()=='Station controls: Off'
  assert page.locator('#workspace-qso').is_visible()
  page.locator('#layout-station-toggle').click();page.wait_for_timeout(400)
  for id,expected in normal.items():
    assert page.locator('#workspace-'+id).evaluate('(e)=>({x:e.gridstackNode.x,y:e.gridstackNode.y,w:e.gridstackNode.w,h:e.gridstackNode.h})')==expected
  # Repair the previous release's saved DVK-above-radio arrangement on load.
  page.evaluate("""()=>{const s=JSON.parse(localStorage.getItem('spotter-workspaces-v7'));s.active='dx';s.stationControls=true;const p=s.layouts.dx.panels;Object.assign(p.find(x=>x.id==='dvk'),{x:6,y:0,w:6,h:5,hidden:false,freePosition:false});Object.assign(p.find(x=>x.id==='radio'),{x:6,y:5,w:6,h:15,hidden:false});localStorage.setItem('spotter-workspaces-v7',JSON.stringify(s));}""")
  page.reload();page.wait_for_timeout(600)
  assert int(page.locator('#workspace-dvk').get_attribute('gs-y'))==int(page.locator('#workspace-radio').get_attribute('gs-y'))+int(page.locator('#workspace-radio').get_attribute('gs-h'))
  # Phone is a family filter; specific modes stay visible in the rows.
  page.locator('#dx-mode-picker>summary').click()
  page.locator('#dx-mode-choices').get_by_label('Phone',exact=True).check();page.wait_for_timeout(350)
  assert 'modes=PHONE' in spot_queries[-1],spot_queries[-1]
  assert page.locator('#dx-mode-value').inner_text()=='Phone'
  listed=set(page.locator('#rows td.mode').all_text_contents())
  assert listed=={'SSB','USB','LSB','AM','FM','PHONE'},listed
  page.locator('#dx-mode-picker>summary').click()
  page.locator('#dx-band-picker>summary').click()
  page.locator('#dx-band-choices').get_by_label('20 m',exact=True).check();page.wait_for_timeout(300)
  assert 'bands=20+m' in spot_queries[-1] and 'modes=PHONE' in spot_queries[-1],spot_queries[-1]
  assert set(page.locator('#rows td.spot-band').all_text_contents())=={'20 m'}
  page.locator('#dx-band-picker>summary').click()
  page.locator('#reset').click();page.wait_for_timeout(300)
  assert 'modes=' not in spot_queries[-1] and 'bands=' not in spot_queries[-1]
  assert all(path=='/api/qrz'  for path in posts),posts
  assert not errors,errors
  print('PASS: four optional panels off by default; exactly ten fully visible spots in both modes; stable spot height across QSO folding and all panel toggles; manual extension/reload; beta23 migration; new choices retained; complementary station/HF widths; DVK no scrolling; responsive; no radio/log writes.')
  if os.environ.get('SPOTTER_TEST_SCREENSHOTS'):
    page.screenshot(path='/tmp/radiodesk21-preview.png',full_page=True)
  print('PASS: unified header with original slogan, logo, antenna and Quit; compact control spacing; unbroken band cells including 80/160 m at desktop and mobile widths.')
  print('PASS: locator Auto selects Europe/USA/Australia, manual override survives reload; actual card drag above Spots is retained after automatic sizing and reload.')
  print('PASS: HF conditions remains above radio and Selected station remains in left column after actual mouse moves and reload; RadioDesk 2.1 naming.')
  print('PASS: DVK below FlexRadio; standalone on/off layout and separate logging; Activations/DX memories; no tune/log POST in standalone; original layout restored; new tagline/version.')
  print('PASS: Phone family includes SSB/USB/LSB/AM/FM/PHONE; actual mode preserved; mode/band query sent upstream; clearing filters restores all modes.')
  browser.close()
finally:server.shutdown();server.server_close();thread.join(1)
