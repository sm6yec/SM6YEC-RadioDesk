import socket
import struct
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).parent.parent/'SM6YEC RadioDesk 2.1.app/Contents/Resources'))
from radio_meters import RadioMeters

DEFS=('15.src=TX-#15.num=1#15.nam=FWDPWR#15.unit=dBm#'
      '17.src=TX-#17.num=3#17.nam=SWR#17.unit=SWR#'
      '1.src=COD-#1.num=1#1.nam=MICPEAK#1.unit=dBFS#'
      '5.src=TX-#5.num=8#5.nam=COMPPEAK#5.unit=dB#')
def packet(values, timestamps=False, trailer=False):
    payload=b''.join(struct.pack('>Hh',index,raw) for index,raw in values)
    flags=0x38000000
    stamp=b''
    if timestamps:flags|=(1<<22)|(1<<20);stamp=b'\0'*12
    end=b''
    if trailer:flags|=1<<26;end=b'\0'*4
    size=16+len(stamp)+len(payload)+len(end)
    return struct.pack('>IIII',flags|size//4,0x700,0x001C2D,0x8002)+stamp+payload+end

def radio():
    obj=Mock()
    obj.condition=threading.Condition();obj.states={0:{'tx':'1','in_use':'1'}}
    obj.closed=False;obj.failure=None
    obj.socket.getsockname.return_value=('127.0.0.1',49999)
    obj.socket.getpeername.return_value=('127.0.0.1',4992)
    return obj

class MeterTests(unittest.TestCase):
    def setUp(self):
        self.radio=radio();self.m=RadioMeters(self.radio);self.m.started=True
        self.m.accept_definitions(DEFS);self.m.accept_interlock('state=TRANSMITTING')
    def tearDown(self):self.m.close()
    def test_scaled_samples_power_level_compression_swr(self):
        self.m.accept_packet(packet([(15,50*128),(1,-15*128),(5,8*128),(17,192)]))
        result=self.m.snapshot()
        self.assertTrue(result['transmitting'])
        for key,expected in [('power',100),('level',-15),('compression',8),('swr',1.5)]:
            self.assertEqual(result['meters'][key]['value'],expected)
        self.assertEqual(result['meters']['level']['unit'],'dBFS')
    def test_level_prefers_active_radio_tx_audio_over_hardware_mic(self):
        self.m.accept_definitions('25.src=TX-#25.num=8#25.nam=SC_MIC#25.unit=dBFS#')
        self.m.accept_packet(packet([(25,-10*128),(1,-40*128)]))
        result=self.m.snapshot()['meters']['level']
        self.assertEqual(result['source'],'SC_MIC')
        self.assertEqual(result['value'],-10)

    def test_timestamp_and_trailer_packet_layout(self):
        self.m.accept_packet(packet([(15,40*128)],True,True))
        self.assertEqual(self.m.snapshot()['meters']['power']['value'],10)
    def test_wrong_class_oui_truncation_and_unknown_id_are_ignored(self):
        p=packet([(15,50*128)])
        wrong_class=p[:12]+struct.pack('>I',0x8003)+p[16:]
        wrong_oui=p[:8]+struct.pack('>I',0x123456)+p[12:]
        for data in (b'',p[:-1],wrong_class,wrong_oui,p[:4]+p[8:]):self.m.accept_packet(data)
        self.m.accept_packet(packet([(999,100)]))
        self.assertFalse(self.m.samples)
    def test_rx_and_tx_switch_do_not_keep_old_samples(self):
        self.m.accept_packet(packet([(15,50*128)]))
        self.m.accept_interlock('state=READY')
        self.assertIsNone(self.m.snapshot()['meters']['power']['value'])
        self.m.accept_packet(packet([(15,50*128)]))
        self.assertIsNone(self.m.snapshot()['meters']['power']['value'])
        self.m.accept_interlock('state=TRANSMITTING')
        self.assertIsNone(self.m.snapshot()['meters']['power']['value'])
    def test_old_samples_expire(self):
        self.m.accept_packet(packet([(15,50*128)]))
        raw,when=self.m.samples[15];self.m.samples[15]=(raw,when-2)
        self.assertIsNone(self.m.snapshot()['meters']['power']['value'])
    def test_multi_slice_meter_resolution_and_ambiguity(self):
        self.m.accept_definitions('40.src=SLC#40.num=0#40.nam=LEVEL#40.unit=dBm#41.src=TX-#41.num=8#41.nam=COMPPEAK#41.unit=dB#50.src=SLC#50.num=1#50.nam=LEVEL#50.unit=dBm#51.src=TX-#51.num=9#51.nam=COMPPEAK#51.unit=dB#')
        self.m.accept_packet(packet([(41,2*128),(51,9*128)]))
        self.assertEqual(self.m.snapshot()['meters']['compression']['value'],2)
        self.radio.states={1:{'tx':'1','in_use':'1'}}
        self.assertEqual(self.m.snapshot()['meters']['compression']['value'],9)
        self.radio.states={2:{'tx':'1','in_use':'1'}}
        self.assertIsNone(self.m.snapshot()['meters']['compression']['value'])
    def test_removed_or_reused_meter_discards_samples(self):
        self.m.accept_packet(packet([(15,50*128)]))
        self.m.accept_definitions('15 removed')
        self.assertNotIn(15,self.m.samples)
        self.m.accept_definitions('15.src=TX-#15.nam=FWDPWR#15.unit=Watts')
        self.m.accept_packet(packet([(15,87)]))
        self.assertEqual(self.m.snapshot()['meters']['power']['value'],87)
        self.m.accept_definitions('15.nam=PATEMP')
        self.assertNotIn(15,self.m.samples)
    def test_start_uses_existing_tcp_client_once_and_udp_delivers(self):
        self.m.close();self.m=RadioMeters(self.radio)
        def command(text):
            if text=='sub radio all':self.m.accept_interlock('state=TRANSMITTING')
            return DEFS if text=='meter list' else ''
        self.radio.command.side_effect=command
        self.m.snapshot();self.m.snapshot()
        commands=[call.args[0] for call in self.radio.command.call_args_list]
        self.assertEqual(len(commands),4)
        self.assertTrue(commands[0].startswith('client udpport '))
        self.assertEqual(commands[1:],['meter list','sub meter all','sub radio all'])
        sender=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        try:
            sender.sendto(packet([(15,50*128)]),self.m.udp.getsockname())
            deadline=time.monotonic()+1
            while time.monotonic()<deadline:
                if self.m.snapshot()['meters']['power']['value']==100:break
                time.sleep(.01)
            self.assertEqual(self.m.snapshot()['meters']['power']['value'],100)
        finally:sender.close()
        self.m.close();self.assertFalse(self.m.thread.is_alive())
    def test_production_http_route_returns_meter_snapshot(self):
        import json
        from urllib.request import Request,urlopen
        from spotter import SpotterServer
        self.radio.meters=self.m
        self.m.accept_packet(packet([(15,50*128),(17,192)]))
        server=SpotterServer(0,4992)
        server.radio=self.radio;server.radio_host='192.168.1.43'
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            request=Request(server.origin+'/api/meters',data=json.dumps({'host':'192.168.1.43'}).encode(),headers={
                'Content-Type':'application/json','X-Spotter-Token':server.token,'Origin':server.origin})
            with urlopen(request) as response:result=json.load(response)
            self.assertEqual(result['meters']['power']['value'],100)
            self.assertEqual(result['meters']['swr']['value'],1.5)
            self.radio.command.assert_not_called()
        finally:
            server.shutdown();server.server_close();thread.join(1)

    def test_receiver_level_uses_rx_selection_independently_of_tx(self):
        self.radio.states={0:{'tx':'1','in_use':'1','client_handle':'x','index_letter':'A'},
                           1:{'tx':'0','in_use':'1','client_handle':'y','index_letter':'B'}}
        self.m.accept_definitions('80.src=SLC#80.num=0#80.nam=LEVEL#80.unit=dBm#81.src=SLC#81.num=1#81.nam=LEVEL#81.unit=dBm')
        self.m.accept_interlock('state=READY')
        self.m.accept_packet(packet([(80,-73*128),(81,-101*128),(15,50*128)]))
        result=self.m.snapshot({'id':1,'owner':'y','letter':'B'})
        self.assertEqual(result['rxSlice'],1)
        self.assertEqual(result['txSlice'],0)
        self.assertEqual(result['meters']['signal']['value'],-101)
        self.assertIsNone(result['meters']['power']['value'])

    def test_receiver_slice_identity_change_cannot_show_another_slice(self):
        self.radio.states={0:{'tx':'1','in_use':'1','client_handle':'new','index_letter':'A'}}
        self.m.accept_definitions('80.src=SLC#80.num=0#80.nam=LEVEL#80.unit=dBm')
        self.m.accept_packet(packet([(80,-73*128)]))
        result=self.m.snapshot({'id':0,'owner':'old','letter':'A'})
        self.assertIsNone(result['meters']['signal']['value'])

    def test_receiver_meter_requires_correct_unit_and_fresh_sample(self):
        self.m.accept_definitions('80.src=SLC#80.num=0#80.nam=LEVEL#80.unit=dBFS')
        self.m.accept_packet(packet([(80,-73*128)]))
        self.assertIsNone(self.m.snapshot()['meters']['signal']['value'])
        self.m.accept_definitions('80.unit=dBm')
        self.m.accept_interlock('state=READY')
        self.m.accept_packet(packet([(80,-73*128)]))
        self.assertEqual(self.m.snapshot()['meters']['signal']['value'],-73)
        self.m.samples[80]=(-73*128,time.monotonic()-2)
        self.assertIsNone(self.m.snapshot()['meters']['signal']['value'])

    def test_connection_loss_never_returns_stale_tx(self):
        self.radio.failure=ConnectionError('closed')
        with self.assertRaises(ConnectionError):self.m.snapshot()

if __name__=='__main__':unittest.main(verbosity=2)
