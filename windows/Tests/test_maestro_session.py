import unittest,time,threading,json
from urllib.request import Request,urlopen
from test_dvk import Radio,AppError
from spotter import SpotterServer,APP_BUILD
UUID='72E8C7F3-5766-4ADF-9286-0EBF2F525C77'
class MaestroSession(unittest.TestCase):
 def setUp(self):self.r=Radio();self.c=self.r.connection;self.target=self.c.slices()[0]
 def tearDown(self):self.c.close();self.r.stop=True;self.r.thread.join(1);self.r.peer.close()
 def test_binding_tracks_owner_without_gui_or_ptt(self):
  self.c._accept_line('S0|client 0x00000123 client_id='+UUID+' program=Maestro station=Shack')
  self.c.follow_selected_client(self.target);self.c.follow_selected_client(self.target)
  self.assertEqual(self.r.sent.count('client bind client_id='+UUID.lower()),1)
  self.assertFalse(any(s.startswith(('client gui','xmit','slice set')) for s in self.r.sent))
  self.assertEqual(self.c.diagnostics()['boundClient'],('0x123',UUID.lower()))
 def test_missing_gui_metadata_does_not_block_native_dvk(self):
  self.c.dvk('status')
  self.assertFalse(self.c.follow_selected_client(self.target))
  self.c.dvk('play',1)
  self.assertIn('dvk playback_start id=1',self.r.sent)
  data=self.c.diagnostics()
  self.assertIn('not supplied',data['bindingNotice'])
  self.assertEqual(data['dvkCommands'][-1]['command'],'dvk playback_start id=1')
 def test_disconnect_invalidates_binding(self):
  self.c._accept_line('S0|client 0x123 connected client_id='+UUID)
  self.c.follow_selected_client(self.target);self.c._accept_line('S0|client 0x123 disconnected')
  self.assertIsNone(self.c.bound_client)
 def test_stale_slice_does_not_bind_or_key(self):
  self.c._accept_line('S0|client 0x123 connected client_id='+UUID)
  with self.assertRaises(AppError):self.c.follow_selected_client({**self.target,'owner':'0x456'})
  self.assertFalse(any(s.startswith(('client bind','dvk playback_start')) for s in self.r.sent))
 def test_http_play_follows_selected_maestro_and_diagnostics_does_not_transmit(self):
  self.c._accept_line('S0|client 0x123 connected client_id='+UUID)
  self.c.dvk('status')
  server=SpotterServer(0,4992);server.radio=self.c;server.radio_host='192.168.1.43'
  t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
  def post(path,payload):
   req=Request(server.origin+path,data=json.dumps(payload).encode(),headers={
    'Origin':server.origin,'X-Spotter-Token':server.token,'Content-Type':'application/json'})
   with urlopen(req,timeout=5) as response:return json.load(response)
  try:
   post('/api/dvk',{'host':server.radio_host,'action':'play','id':1,'slice':self.target})
   self.assertLess(self.r.sent.index('client bind client_id='+UUID.lower()),self.r.sent.index('dvk playback_start id=1'))
   before=len(self.r.sent);data=post('/api/diagnostics',{'host':server.radio_host})
   self.assertEqual(data['build'],APP_BUILD);self.assertEqual(before,len(self.r.sent))
   self.assertEqual(data['commands'][-1]['command'],'dvk playback_start id=1')
  finally:
   server.shutdown();server.server_close();t.join(1)
 def test_meter_udp_missing_report_and_recovery(self):
  m=self.c.meters;m.started=True;m.started_at=time.monotonic()-5
  self.assertIn('UDP',m.snapshot(self.target)['error']);m.last_packet=time.monotonic()
  self.assertEqual(m.snapshot(self.target)['error'],'')
if __name__=='__main__':unittest.main()
