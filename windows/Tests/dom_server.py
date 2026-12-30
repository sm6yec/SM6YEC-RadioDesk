import sys,threading,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_spot_publisher import Radio,spots,SpotPublisher,FlexConnection,AppError,panadapter_command,SpotterServer
from spotter import BANDS, Handler
r=Radio();s=SpotterServer(0,r.server_address[1]);s.spot_publisher.close(.1)
data=spots(120)
for i,x in enumerate(data):x.update(id='DX:'+str(i),band='20 m',continent='Europe',latitude=55+i*.01,longitude=12,park='',freshUntil=time.time()+3600)
for x in data[-40:]:x['time']-=1200
a=[dict(x,program='POTA',id='POTA:'+str(i),call='N'+str(i)+'AA',reference='US-1234') for i,x in enumerate(data)]
data.append(dict(data[0],id='DX:new0',time=int(time.time())+1,hz=14090000))
a.append(dict(a[0],id='POTA:new0',time=int(time.time())+1,hz=14090000))
class Feed:
 def panadapter_spots(self,f):return list(data if f.get('program')=='DX' else a)
 def snapshot(self,dx=False,filters=None):return dict(spots=data if dx else a,updated=int(time.time()),error=None,bands=[b[0] for b in BANDS],bandRanges=BANDS,retryIn=60,received=120)
s.feed=Feed();s.spot_publisher=SpotPublisher(lambda host:FlexConnection('127.0.0.1',r.server_address[1]),s.feed.panadapter_spots,panadapter_command,AppError,interval=.1,pace=0)
print(s.origin,flush=True)
class TestHandler(Handler):
 def do_GET(self):
  if self.path=='/api/test-radio-state':
   self.send_json({'count':len(r.spots),'publisher':s.spot_publisher.snapshot()})
  else:super().do_GET()
s.RequestHandlerClass=TestHandler
s.serve_forever()
