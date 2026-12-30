import sys
import threading
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from test_dvk import Radio,AppError
from spotter import RADIO_BAND_DEFAULTS,band_for
from decimal import Decimal

class BandTests(unittest.TestCase):
    def setUp(self):self.r=Radio();self.c=self.r.connection;self.target=self.c.slices()[0]
    def tearDown(self):self.r.close()
    def test_changes_chosen_slice_and_restores_last_frequency(self):
        self.assertEqual(self.c.change_band(self.target,'40 m')['slice']['mhz'],'7.100000')
        self.c._accept_line('S1|slice 0 RF_frequency=7.055000')
        self.assertEqual(self.c.change_band(self.target,'20 m')['slice']['mhz'],'14.039550')
        self.assertEqual(self.c.change_band(self.target,'40 m')['slice']['mhz'],'7.055000')
        self.assertEqual(self.c.describe(0)['mode'],'CW')
        self.assertEqual([x for x in self.r.sent if x.startswith('slice tune')],
                         ['slice tune 0 7.100000 autopan=1','slice tune 0 14.039550 autopan=1','slice tune 0 7.055000 autopan=1'])
    def test_second_slice_does_not_tune_or_recreate_first(self):
        self.c._accept_line('S1|slice 1 RF_frequency=7.030000 mode=USB in_use=1 client_handle=0x456 index_letter=B')
        target=self.c.describe(1);before=self.c.describe(0)
        result=self.c.change_band(target,'15 m')
        self.assertEqual(result['slice']['id'],1)
        self.assertEqual(result['slice']['mhz'],'21.200000')
        self.assertEqual(self.c.describe(0),before)
        self.assertFalse(any(x.startswith(('slice create','slice remove','display pan')) for x in self.r.sent))
    def test_same_band_does_not_reset_frequency(self):
        count=len(self.r.sent)
        result=self.c.change_band(self.target,'20 m')
        self.assertFalse(result['changed'])
        self.assertEqual(result['slice']['mhz'],'14.039550')
        self.assertEqual(len(self.r.sent),count)
    def test_invalid_selection_locked_and_unsupported_inputs_do_not_tune(self):
        for band in ('2 m','40 m\ntransmit',None,[],True):
            with self.assertRaises(AppError):self.c.change_band(self.target,band)
        for target in (None,{**self.target,'owner':'other'},{**self.target,'id':True}):
            with self.assertRaises(AppError):self.c.change_band(target,'40 m')
        self.c._accept_line('S1|slice 0 lock=1')
        with self.assertRaises(AppError):self.c.change_band(self.target,'40 m')
        self.assertFalse(any(x.startswith('slice tune') for x in self.r.sent))
    def test_transmitting_tx_slice_cannot_change_band(self):
        self.c._accept_line('S1|slice 0 tx=1')
        self.c.meters.accept_interlock('state=TRANSMITTING')
        with self.assertRaises(AppError):self.c.change_band(self.target,'40 m')
        self.assertFalse(any(x.startswith('slice tune') for x in self.r.sent))
    def test_ack_without_update_gets_authoritative_snapshot(self):
        self.r.echo_tune=False
        self.assertEqual(self.c.change_band(self.target,'40 m')['slice']['mhz'],'7.100000')
        self.assertEqual(self.r.sent.count('sub slice all'),2)
    def test_radio_error_does_not_retry_or_report_success(self):
        self.r.tune_error='5000001D'
        with self.assertRaises(AppError):self.c.change_band(self.target,'40 m')
        self.assertEqual(sum(x.startswith('slice tune') for x in self.r.sent),1)
        self.assertEqual(self.c.describe(0)['mhz'],'14.039550')
    def test_slice_reassignment_during_reply_is_not_success(self):
        self.r.reassign_tuned_owner=True
        with self.assertRaises(AppError):self.c.change_band(self.target,'40 m')
    def test_every_button_has_a_valid_first_use_frequency(self):
        self.assertEqual(len(RADIO_BAND_DEFAULTS),11)
        for name,freq in RADIO_BAND_DEFAULTS.items():
            self.assertEqual(band_for(int(Decimal(freq)*1000000)),name)
    def test_actual_http_band_endpoint(self):
        import json
        from urllib.request import Request,urlopen
        from spotter import SpotterServer
        server=SpotterServer(0,4992);server.radio=self.c;server.radio_host='192.168.1.43'
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            request=Request(server.origin+'/api/band',data=json.dumps({'host':'192.168.1.43','slice':self.target,'band':'6 m'}).encode(),headers={'Content-Type':'application/json','X-Spotter-Token':server.token,'Origin':server.origin})
            with urlopen(request) as response:result=json.load(response)
            self.assertEqual(result['band'],'6 m')
            self.assertEqual(result['slice']['mhz'],'50.150000')
        finally:server.shutdown();server.server_close();thread.join(1)

if __name__=='__main__':unittest.main(verbosity=2)
