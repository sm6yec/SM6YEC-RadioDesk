import threading, unittest
from test_dvk import Radio, AppError

class ModeTests(unittest.TestCase):
    def setUp(self):self.r=Radio();self.c=self.r.connection;self.c.slices();self.target=self.c.describe(0)
    def tearDown(self):self.r.close()
    def test_seven_modes_and_native_command(self):
        for mode in ('LSB','USB','AM','CW','DIGL','DIGU','FM'):
            self.assertEqual(self.c.change_mode(self.target,mode)['slice']['mode'],mode)
            self.assertEqual(self.r.sent[-1],f'slice set 0 mode={mode}')
    def test_noop_and_invalid_requests(self):
        count=len(self.r.sent)
        self.assertFalse(self.c.change_mode(self.target,'CW')['changed'])
        for mode in (None,[],True,'RTTY','USB\nslice remove 0'):
            with self.assertRaises(AppError):self.c.change_mode(self.target,mode)
        for target in (None,{**self.target,'id':True},{**self.target,'owner':'other'}):
            with self.assertRaises(AppError):self.c.change_mode(target,'USB')
        self.assertEqual(len(self.r.sent),count)
    def test_selected_slice_only(self):
        self.c._accept_line('S1|slice 1 in_use=1 mode=CW client_handle=second index_letter=B RF_frequency=7.1')
        self.c.change_mode(self.c.describe(1),'LSB')
        self.assertEqual(self.r.sent[-1],'slice set 1 mode=LSB')
        self.assertEqual(self.c.describe(0)['mode'],'CW')
    def test_tx_guard(self):
        self.c._accept_line('S1|slice 0 tx=1');self.c.meters.accept_interlock('state=TRANSMITTING')
        with self.assertRaises(AppError):self.c.change_mode(self.target,'USB')
        self.c._accept_line('S1|slice 0 tx=0')
        self.assertEqual(self.c.change_mode(self.target,'USB')['slice']['mode'],'USB')
    def test_radio_rejection(self):
        self.r.mode_error='5000001D'
        with self.assertRaises(AppError):self.c.change_mode(self.target,'AM')
        self.assertEqual(self.c.describe(0)['mode'],'CW')
    def test_snapshot_fallback(self):
        self.r.mode_echo=False
        self.assertEqual(self.c.change_mode(self.target,'USB')['slice']['mode'],'USB')
        self.assertEqual(self.r.sent.count('sub slice all'),2)
    def test_reassigned_slice_does_not_report_success(self):
        self.r.mode_reassign=True
        with self.assertRaises(AppError):self.c.change_mode(self.target,'USB')
    def test_http_mode_endpoint(self):
        import json
        from urllib.request import Request,urlopen
        from spotter import SpotterServer
        server=SpotterServer(0,4992);server.radio=self.c;server.radio_host='192.168.1.43'
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            request=Request(server.origin+'/api/mode',data=json.dumps({'host':'192.168.1.43','slice':self.target,'mode':'USB'}).encode(),headers={'Content-Type':'application/json','X-Spotter-Token':server.token,'Origin':server.origin})
            with urlopen(request) as response:result=json.load(response)
            self.assertEqual(result['slice']['mode'],'USB')
        finally:server.shutdown();server.server_close();thread.join(1)

if __name__=='__main__':unittest.main()
