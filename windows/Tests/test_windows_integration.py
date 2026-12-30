import sys,unittest,socket,threading,tempfile,json,sqlite3
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'Resources'))
from qso_logger import send_qso,log4om_lookup,QsoError
from log_history import read_band_history
from spotter import band_for,BANDS
import launch
class WindowsIntegration(unittest.TestCase):
 def test_adif_delivery_and_lengths(self):
  with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
   s.bind(('127.0.0.1',0));s.settimeout(1)
   send_qso({'CALL':'SM6YEC','MODE':'SSB','POTA_REF':'SE-1000','COMMENT':'Park'},s.getsockname()[1])
   data=s.recv(4096).decode();self.assertIn('<PROGRAMID:15>SM6YECRadioDesk',data);self.assertIn('<POTA_REF:7>SE-1000',data);self.assertIn('<EOR>',data)
 def test_bad_port(self):
  for p in [None,True,0,65536,'2234']:
   with self.assertRaises(QsoError):send_qso({},p)
 def test_lookup_acknowledgement(self):
  with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
   s.bind(('127.0.0.1',0));s.settimeout(2)
   def reply():
    data,peer=s.recvfrom(4096);request=ET.fromstring(data);self.assertEqual(request.findtext('Callsign'),'SM6YEC')
    result=ET.Element('RemoteControlResponse')
    for k,v in [('MessageId',request.findtext('MessageId')),('RemoteControlMessage','SetCallsign'),('Done','true')]:ET.SubElement(result,k).text=v
    s.sendto(ET.tostring(result),peer)
   t=threading.Thread(target=reply);t.start();self.assertIsNone(log4om_lookup('SM6YEC',s.getsockname()[1]));t.join()
 def test_history_readonly(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'log.sqlite';db=sqlite3.connect(path)
   db.execute('CREATE TABLE LOG (Call TEXT, Band TEXT, Mode TEXT, DXCC TEXT, Country TEXT)');db.execute("INSERT INTO LOG VALUES ('SM6YEC','20m','SSB','284','Sweden')");db.commit();db.close()
   before=path.read_bytes();result=read_band_history(path,[{'id':'DX:1','call':'SM6YEC','dxcc':'284'}],[b[0] for b in BANDS],band_for)
   self.assertIn('SM6YEC',result['history']);self.assertEqual(before,path.read_bytes())
 def test_launcher_rejects_old_build(self):
  class Response:
   def __init__(self,data):self.data=data
   def __enter__(self):return self
   def __exit__(self,*args):pass
   def read(self,n):return self.data
  class Opener:
   def open(self,url,timeout):return Response(json.dumps({'app':'SM6YEC POTA Spotter'}).encode() if url.endswith('health') else b'20')
  with patch.object(launch,'build_opener',return_value=Opener()):
   with self.assertRaisesRegex(RuntimeError,'Another'):launch.running()
 def test_launcher_accepts_current_build_over_http(self):
  from spotter import SpotterServer
  server=SpotterServer(0,4992)
  thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
  try:
   with patch.object(launch,'ORIGIN',server.origin):
    self.assertTrue(launch.running())
    with patch.object(launch,'open_browser') as opened:
     launch.launch()
     opened.assert_called_once_with()
  finally:
   server.shutdown();server.server_close();thread.join(2)
 def test_launcher_handles_missing_server(self):
  with patch.object(launch,'build_opener') as opener:
   opener.return_value.open.side_effect=OSError('not listening')
   self.assertFalse(launch.running())
if __name__=='__main__':unittest.main()
