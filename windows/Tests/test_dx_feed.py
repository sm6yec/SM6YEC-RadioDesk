import io,json,time,threading,unittest
from urllib.parse import parse_qs,urlsplit
from urllib.request import urlopen
from urllib.error import HTTPError
from unittest.mock import patch
from test_dvk import FlexConnection
from spotter import DXSpotFeed,SpotFeed,SpotterServer,phone_match,parse_dx,AppError

def row(mode='SSB',ident='1',**extra):
    return dict(id=ident,dx_call='DL1ABC',freq=14220000,time=time.time(),mode=mode,dx_continent='EU',activities=[],**extra)

class DXFeedTests(unittest.TestCase):
    def setup_source(self,rows=None):
        self.calls=[]
        def source(request,timeout=8):
            q=parse_qs(urlsplit(request.full_url).query);self.calls.append(q)
            if rows is not None:data=rows(q)
            elif q.get('mode_type')==['PHONE']:data=[row(mode,str(i)) for i,mode in enumerate(['SSB','USB','LSB','AM','FM','PHONE'])]
            elif q.get('mode_type')==['CW']:data=[row('CW','cw'+str(i)) for i in range(500)]
            else:data=[row('FT8','digital',mode_type='DATA')]
            return io.BytesIO(json.dumps(data).encode())
        return patch('spotter.urlopen',side_effect=source)
    def test_all_families_have_independent_limits_and_no_phone_starvation(self):
        feed=DXSpotFeed()
        with self.setup_source():data=feed.snapshot(refresh=True)
        self.assertEqual(len(data['spots']),507)
        self.assertEqual(sum(phone_match(s,{'PHONE'}) for s in data['spots']),6)
        self.assertEqual({q['mode_type'][0] for q in self.calls},{'CW','PHONE','DATA'})
        self.assertTrue(all(q['max_age']==['3600'] and q['limit']==['500'] for q in self.calls))
    def test_phone_band_continent_are_upstream_filters_and_cache_does_not_refetch(self):
        feed=DXSpotFeed()
        with self.setup_source():
            result=feed.snapshot(refresh=True,filters={'modes':['PHONE'],'bands':['20 m'],'continent':'Europe'})
            feed.snapshot(refresh=True,filters={'modes':['SSB'],'bands':['20 m'],'continent':'Europe'})
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.calls[0]['mode_type'],['PHONE']);self.assertEqual(self.calls[0]['band'],['20m']);self.assertEqual(self.calls[0]['dx_continent'],['EU'])
        self.assertEqual(len(result['spots']),6)
        self.assertEqual({s['mode'] for s in result['spots']},{'SSB','USB','LSB','AM','FM','PHONE'})
    def test_digital_specific_query_and_duplicate_merge(self):
        feed=DXSpotFeed()
        with self.setup_source(lambda q:[row('FT4','same',mode_type='DATA')]):
            result=feed.snapshot(refresh=True,filters={'modes':['FT4']})
            self.assertEqual(self.calls[0]['mode'],['FT4'])
            result=feed.snapshot(refresh=True,filters={'modes':['FT4','DATA']})
        self.assertEqual(len(result['spots']),1)
    def test_context_caches_are_isolated_and_previous_visible_spot_is_findable(self):
        feed=DXSpotFeed()
        with self.setup_source():
            phone=feed.snapshot(refresh=True,filters={'modes':['PHONE']})
            cw=feed.snapshot(refresh=True,filters={'modes':['CW']})
            again=feed.snapshot(refresh=True,filters={'modes':['PHONE']})
        self.assertEqual(len(self.calls),2);self.assertEqual(len(cw['spots']),500);self.assertEqual(len(again['spots']),6)
        self.assertIsNotNone(feed.find_spot(phone['spots'][0]['id']))
    def test_failure_of_one_family_does_not_hide_other_modes(self):
        def source(q):
            if q.get('mode_type')==['CW']:raise OSError('offline')
            return [row('SSB','phone')] if q.get('mode_type')==['PHONE'] else []
        with self.setup_source(source):result=DXSpotFeed().snapshot(refresh=True)
        self.assertEqual(len(result['spots']),1);self.assertIn('Spothole Cw',result['error'])
    def test_unknown_continent_is_a_local_filter_not_an_invalid_remote_code(self):
        feed=DXSpotFeed()
        with self.setup_source(lambda q:[{**row(),'dx_continent':None}]):result=feed.snapshot(refresh=True,filters={'modes':['PHONE'],'continent':'Unknown'})
        self.assertNotIn('dx_continent',self.calls[0]);self.assertEqual(len(result['spots']),1)
    def test_invalid_filters_rejected_without_network(self):
        for filters in ({'modes':['BOGUS']},{'bands':['bad']},{'continent':'bad'},{'modes':55}):
            with self.assertRaises(AppError):DXSpotFeed().snapshot(filters=filters)
    def test_phone_covers_unknown_phone_type_and_preserves_specific_modes(self):
        spots=parse_dx([row(mode,str(i),mode_type='PHONE') for i,mode in enumerate(['SSB','USB','LSB','AM','FM','PHONE','DV'])])
        self.assertTrue(all(phone_match(s,{'PHONE'}) for s in spots));self.assertFalse(phone_match(parse_dx([row('CW')])[0],{'PHONE'}))
    def test_panadapter_uses_phone_family_not_exact_ssb_match(self):
        feed=SpotFeed()
        with self.setup_source():feed.snapshot(dx=True,filters={'modes':['PHONE']})
        self.assertEqual(len(feed.panadapter_spots({'program':'DX','modes':['PHONE']})),1) # latest per call/frequency
    def test_local_api_forwards_filters_and_rejects_invalid_values(self):
        server=SpotterServer(0,4992);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            with self.setup_source():
                with urlopen(server.origin+'/api/spots?program=DX&modes=PHONE&bands=20%20m&continent=Europe') as response:result=json.load(response)
                self.assertEqual(len(result['spots']),6);self.assertEqual(self.calls[0]['mode_type'],['PHONE'])
                with self.assertRaises(HTTPError) as error:urlopen(server.origin+'/api/spots?program=DX&modes=INVALID')
                self.assertEqual(error.exception.code,400)
        finally:server.shutdown();server.server_close();thread.join(1)

if __name__=='__main__':unittest.main()
