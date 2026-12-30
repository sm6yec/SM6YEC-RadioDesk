"""Large-list scheduler tests with real production pacing on a virtual clock.

This tests reconciliation/expiry logic, not the physical radio's throughput.
"""
from collections import Counter
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch
BASE=Path(__file__).resolve().parent.parent
RES=BASE/'Resources'
if not RES.exists():RES=BASE/'SM6YEC RadioDesk 2.1.app/Contents/Resources'
sys.path.insert(0,str(RES))
import spot_publisher
from spot_publisher import SpotPublisher, spot_key
from spotter import panadapter_command, AppError, FlexConnection

class Clock:
 def __init__(self):self.now=0
 def monotonic(self):return self.now
 def time(self):return 1800000000+self.now
 def sleep(self,delay):self.now+=delay

class Radio:
 def __init__(self,clock):
  self.clock=clock;self.fields={};self.expiry={};self.keys={};self.removed=set()
  self.next=1;self.closed=False;self.failure=None;self.commands=Counter();self.expired=0;self.full_snapshots=0
 def close(self):self.closed=True
 def wait_spot_snapshot(self):pass
 def spot_snapshot(self):
  self.full_snapshots+=1
  for i,t in list(self.expiry.items()):
   if t<=self.clock.now:self._delete(i);self.expired+=1
  return {i:dict(f) for i,f in self.fields.items()}
 def spot_at(self,i):return dict(self.fields[i]) if i in self.fields else None
 def spot_conflict(self,key,source):return key in self.keys and self.fields[self.keys[key]]['source']!=source
 def spot_removed(self,i):return i in self.removed
 def _delete(self,i):
  if i in self.fields:
   self.keys.pop(spot_key(self.fields.pop(i)),None);self.expiry.pop(i,None);self.removed.add(i)
 def command(self,text):
  if text=='sub spot all':return ''
  _,action,*parts=text.split();self.commands[action]+=1
  if action=='remove':self._delete(int(parts[0]));return ''
  if action=='set':i=int(parts.pop(0))
  else:i=self.next;self.next+=1
  fields=dict(p.split('=',1) for p in parts)
  self.fields.setdefault(i,{}).update(fields);self.keys[spot_key(self.fields[i])]=i
  self.expiry[i]=self.clock.now+int(fields['lifetime_seconds'])
  return str(i) if action=='add' else ''

class ManualPublisher(SpotPublisher):
 def _run(self):pass  # Deterministic caller advances the normal scheduler.

class ScaleTests(unittest.TestCase):
 def test_2500_spots_survive_long_run_and_cleanup_without_total_limit(self):
  clock=Clock();radio=Radio(clock)
  radio.fields[0]={'callsign':'W1OTHER','rx_freq':'14.9','source':'Logger'};radio.keys[('W1OTHER',14900000)]=0
  original=dict(radio.fields[0])
  data=[dict(call='K%dAA'%i,hz=14000000+i*10,program='DX',reference='',mode='CW') for i in range(2500)]
  def feed(filters):return [dict(x,time=clock.time()) for x in data]*2
  cycles=0
  with patch.object(spot_publisher,'time',clock):
   pub=ManualPublisher(lambda host:radio,feed,panadapter_command,AppError,pace=0)
   def step():
    nonlocal cycles
    pub.configure('radio',{'enabled':True,'program':'DX'})
    before=sum(radio.commands.values());pub._step()
    self.assertLessEqual(sum(radio.commands.values())-before,10)
    cycles+=1;clock.now+=6  # Same minimum five-second cycle plus pacing as production.
   try:
    for _ in range(250):step()
    self.assertEqual(len(pub.owned),2500);self.assertEqual(radio.commands['add'],2500)
    self.assertEqual(len(radio.fields),2501)
    for _ in range(750):step()  # 100 virtual minutes, including several lifetime renewals.
    self.assertEqual(len(pub.owned),2500);self.assertEqual(radio.commands['add'],2500)
    self.assertGreater(radio.commands['set'],0);self.assertEqual(radio.expired,0)
    self.assertEqual(radio.fields[0],original)
    self.assertLessEqual(radio.full_snapshots,cycles+1)  # No full copy per marker/command.
    del data[200:]
    for _ in range(230):step()
    self.assertEqual(len(pub.owned),200);self.assertEqual(radio.commands['remove'],2300)
    self.assertEqual(radio.fields[0],original)
    pub.disable()
    for _ in range(21):pub._step();clock.now+=6
    self.assertEqual(radio.fields,{0:original});self.assertFalse(pub.owned)
    print('2500-marker scale run: 100 virtual minutes, no duplicate adds or natural expiries, indexed renewal, paced shrink/disable, foreign marker intact.')
   finally:pub.close(.1)
 def test_status_index_updates_and_bounded_tombstones(self):
  from test_dvk import Radio as ExistingRadio
  r=ExistingRadio();c=r.connection
  try:
   c._accept_line('S1|spot 7 callsign=K1ABC rx_freq=14.2 source=Logger')
   self.assertTrue(c.spot_conflict(('K1ABC',14200000),'RadioDesk'))
   c._accept_line('S1|spot 7 rx_freq=14.3')
   self.assertFalse(c.spot_conflict(('K1ABC',14200000),'RadioDesk'))
   self.assertTrue(c.spot_conflict(('K1ABC',14300000),'RadioDesk'))
   c._accept_line('S1|spot 7 removed')
   self.assertIsNone(c.spot_at(7));self.assertFalse(c.spot_conflict(('K1ABC',14300000),'RadioDesk'))
   for i in range(5000):c._accept_line('S1|spot %d removed'%i)
   self.assertLessEqual(len(c.removed_spots),4096)
  finally:
   c.close();r.stop=True;r.thread.join(1);r.peer.close()

if __name__=='__main__':unittest.main()
