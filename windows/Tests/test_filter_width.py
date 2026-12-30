import unittest
from test_dvk import Radio, AppError

class FilterWidthTests(unittest.TestCase):
    def setUp(self):
        self.r=Radio();self.c=self.r.connection;self.c.slices();self.target=self.c.describe(0)
    def tearDown(self):self.r.close()
    def state(self,mode,lo,hi,index=0):
        with self.c.condition:
            self.c.states[index]={**self.c.states[0], 'mode':mode,'filter_lo':str(lo),'filter_hi':str(hi),'index_letter':'A' if index==0 else 'B'}
        return self.c.describe(index)
    def test_sidebands_preserve_near_edge(self):
        for mode in ('USB','DIGU','LSB','DIGL'):
            with self.subTest(mode=mode):
                target=self.state(mode,100 if mode.endswith('U') or mode=='USB' else -2800,2800 if mode.endswith('U') or mode=='USB' else -100)
                result=self.c.change_filter_width(target,3300)['slice']
                self.assertEqual(int(result['filterHigh'])-int(result['filterLow']),3300)
                self.assertEqual(int(result['filterLow']) if mode in ('USB','DIGU') else int(result['filterHigh']),100 if mode in ('USB','DIGU') else -100)
    def test_cw_preserves_centre_and_am_symmetric(self):
        for mode in ('CW','AM','SAM'):
            target=self.state(mode,-200,400)
            result=self.c.change_filter_width(target,2400)['slice']
            self.assertEqual((int(result['filterLow'])+int(result['filterHigh']))//2,100 if mode=='CW' else 0)
    def test_selected_slice_only(self):
        target=self.state('USB',100,2800,1);before=self.c.describe(0)
        self.c.change_filter_width(target,2900)
        self.assertEqual(self.r.sent[-1],'filt 1 100 3000');self.assertEqual(self.c.describe(0),before)
    def test_invalid_or_unknown_state_has_no_command(self):
        count=len(self.r.sent)
        for width in (None,True,1801,[], '2400'):
            with self.assertRaises(AppError):self.c.change_filter_width(self.target,width)
        with self.assertRaises(AppError):self.c.change_filter_width({**self.target,'owner':'other'},2400)
        for mode in ('FM','NFM','DFM','RTTY'):
            with self.assertRaises(AppError):self.c.change_filter_width(self.state(mode,-1000,1000),2400)
        self.c.states[0].pop('filter_hi')
        with self.assertRaises(AppError):self.c.change_filter_width(self.target,2400)
        self.assertEqual(len(self.r.sent),count)
    def test_same_width_noop_and_each_preset(self):
        self.assertFalse(self.c.change_filter_width(self.target,1800)['changed'])
        for width in (2100,2400,2700,2900,3300,1800):
            result=self.c.change_filter_width(self.target,width)['slice']
            self.assertEqual(int(result['filterHigh'])-int(result['filterLow']),width)
    def test_error_is_not_success(self):
        self.r.width_error='5000001D'
        with self.assertRaises(AppError):self.c.change_filter_width(self.target,2400)
        self.assertEqual(self.c.describe(0)['filterHigh'],'900')
    def test_snapshot_fallback(self):
        self.r.width_echo=False
        self.assertTrue(self.c.change_filter_width(self.target,2400)['changed'])
        self.assertEqual(self.r.sent.count('sub slice all'),2)

    def test_http_filter_endpoint(self):
        import json, threading
        from urllib.request import Request,urlopen
        from spotter import SpotterServer
        server=SpotterServer(0,4992);server.radio=self.c;server.radio_host='192.168.1.43'
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            request=Request(server.origin+'/api/filter-width',data=json.dumps({'host':'192.168.1.43','slice':self.target,'width':2900}).encode(),headers={'Content-Type':'application/json','X-Spotter-Token':server.token,'Origin':server.origin})
            with urlopen(request) as response:result=json.load(response)
            self.assertTrue(result['changed'])
            self.assertEqual(int(result['slice']['filterHigh'])-int(result['slice']['filterLow']),2900)
        finally:server.shutdown();server.server_close();thread.join(1)

if __name__=='__main__':unittest.main()
