import json,threading,time,unittest
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
from test_dvk import FlexConnection
from propagation import PropagationFeed, parse_solar, parse_muf, iso, number, parse_stations, checked_station

class PropagationTests(unittest.TestCase):
    def solar_xml(self):
        stamp=datetime.now(timezone.utc).strftime('%d %b %Y %H%M GMT')
        return f'''<solar><solardata><updated>{stamp}</updated><solarflux>91</solarflux><aindex>4</aindex><kindex>3</kindex><calculatedconditions><band name="80m-40m" time="day">Poor</band><band name="80m-40m" time="night">Fair</band><band name="30m-20m" time="day">Good</band><band name="30m-20m" time="night">Good</band></calculatedconditions></solardata></solar>'''.encode()
    def muf_json(self,**fields):
        return json.dumps([{'station':{'code':'OTHER'},'mufd':99}, {'station':{'code':'JR055'},'time':iso(datetime.now(timezone.utc)),'cs':80,'mufd':18.4,**fields}]).encode()
    def feed(self):
        feed=PropagationFeed();feed.attempts={k:time.monotonic() for k in ('solar','muf')}
        feed.data={'solar':parse_solar(self.solar_xml()),'muf':parse_muf(self.muf_json())}
        return feed
    def test_solar_indices_and_forecast_normalized(self):
        data=parse_solar(self.solar_xml());self.assertEqual((data['sfi'],data['a'],data['k']),(91,4,3));self.assertEqual(len(data['bands']),4)
        self.assertEqual(data['bands'][0],{'band':'80–40m','day':'Poor','night':'Fair'})
        self.assertEqual(data['bands'][3]['day'],None)
    def test_numeric_and_labels_reject_unknown_values(self):
        self.assertIsNone(number('nan',0,100));self.assertIsNone(number('inf',0,100));self.assertIsNone(number(True,0,100));self.assertIsNone(number(-1,0,100))
        data=parse_solar(self.solar_xml().replace(b'>Poor<',b'>Injected<').replace(b'<kindex>3',b'<kindex>99'))
        self.assertIsNone(data['k']);self.assertIsNone(data['bands'][0]['day'])
    def test_muf_selected_by_station_code_not_position(self):
        data=parse_muf(self.muf_json());self.assertEqual(data['value'],18.4);self.assertEqual(data['code'],'JR055')
        with self.assertRaises(ValueError):parse_muf(b'[]')
    def test_current_data_visible(self):
        data=self.feed().snapshot();self.assertTrue(data['solar']['available']);self.assertEqual(data['muf']['value'],18.4)
    def test_old_future_and_undated_data_cleared(self):
        for stamp in (iso(datetime.now(timezone.utc)-timedelta(days=1)),iso(datetime.now(timezone.utc)+timedelta(hours=1)),None):
            feed=self.feed()
            for record in feed.data.values():record['updated']=stamp
            result=feed.snapshot();self.assertFalse(result['solar']['available']);self.assertIsNone(result['solar']['sfi']);self.assertIsNone(result['solar']['bands'][0]['day']);self.assertIsNone(result['muf']['value'])
    def test_low_confidence_or_missing_muf_cleared(self):
        for fields in ({'cs':40},{'cs':None},{'mufd':None},{'mufd':0}):
            feed=self.feed();feed.data['muf']=parse_muf(self.muf_json(**fields));self.assertIsNone(feed.snapshot()['muf']['value'])
    def test_nonblocking_deduplicated_cache(self):
        gate=threading.Event();calls=[]
        feed=PropagationFeed()
        def block(source):
            calls.append(source);gate.wait(1)
        with patch.object(feed,'_fetch',side_effect=block):
            start=time.monotonic()
            for _ in range(10):self.assertTrue(feed.snapshot()['loading'])
            self.assertLess(time.monotonic()-start,.3)
            gate.set()
        deadline=time.monotonic()+1
        while len(calls)<2 and time.monotonic()<deadline:time.sleep(.01)
        self.assertCountEqual(calls,['solar','muf']);feed.close()
    def test_sources_fail_independently(self):
        feed=self.feed()
        with patch('propagation.urlopen',side_effect=OSError('offline')):feed._fetch('muf')
        result=feed.snapshot();self.assertTrue(result['solar']['available']);self.assertFalse(result['muf']['available']);self.assertEqual(result['muf']['reason'],'Source unavailable')
    def test_global_catalogue_normalizes_coordinates_and_deduplicates(self):
        records=[{'station':{'code':'BC840','name':'Boulder','latitude':'40','longitude':'255'},'time':iso(datetime.now(timezone.utc)),'mufd':21,'cs':90},
                 {'station':{'code':'BC840','name':'Old','latitude':40,'longitude':255},'time':'2000-01-01T00:00:00Z','mufd':4,'cs':90},
                 {'station':{'code':'AU001','name':'Sydney','latitude':-34,'longitude':151},'time':iso(datetime.now(timezone.utc)),'mufd':18,'cs':90}]
        data=parse_stations(json.dumps(records));self.assertEqual(len(data),2)
        self.assertEqual(data[0]['longitude'],-105);self.assertEqual(data[0]['station'],'Boulder')
        self.assertTrue(checked_station(data[0],datetime.now(timezone.utc))['available'])
        feed=self.feed();feed.stations=data;self.assertEqual(len(feed.snapshot()['stations']),2)
    def test_global_fetch_works_without_juliusruh(self):
        import io
        feed=self.feed()
        records=[{'station':{'code':'AU001','name':'Sydney','latitude':-34,'longitude':151},'time':iso(datetime.now(timezone.utc)),'mufd':18,'cs':90}]
        with patch('propagation.urlopen',return_value=io.BytesIO(json.dumps(records).encode())):feed._fetch('muf')
        result=feed.snapshot();self.assertEqual(result['stations'][0]['station'],'Sydney');self.assertTrue(result['stations'][0]['available'])
    def test_http_endpoint_without_radio(self):
        from spotter import SpotterServer
        from urllib.request import urlopen
        server=SpotterServer(0,4992);server.propagation=self.feed()
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            with urlopen(server.origin+'/api/propagation') as response:result=json.load(response)
            self.assertEqual(result['solar']['sfi'],91);self.assertIsNone(server.radio)
        finally:server.shutdown();server.server_close();thread.join(1)

if __name__=='__main__':unittest.main()
