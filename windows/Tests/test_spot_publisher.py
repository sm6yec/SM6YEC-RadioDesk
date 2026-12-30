"""Loopback radio integration tests. No physical radio or Internet required."""
import json
from pathlib import Path
import socket
import socketserver
import sys
import threading
import time
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError

BASE = Path(__file__).resolve().parent.parent
RES = BASE/'Resources'
if not RES.exists(): RES = BASE/'SM6YEC RadioDesk 2.1.app/Contents/Resources'
sys.path.insert(0, str(RES))
from spotter import FlexConnection, AppError, panadapter_command, SpotterServer
from spot_publisher import SpotPublisher


def until(test, timeout=5):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if test(): return
        time.sleep(.005)
    raise AssertionError('Condition not reached: '+str(test))


def spots(n, prefix='K', start=0):
    return [dict(call=prefix+str(i)+'AA',hz=14000000+(i+start)*100,
                 program='DX',reference='',mode='CW',time=int(time.time())) for i in range(n)]


class Radio(socketserver.ThreadingTCPServer):
    allow_reuse_address=True
    daemon_threads=True
    def __init__(self):
        super().__init__(('127.0.0.1',0), Peer)
        self.lock=threading.RLock();self.peers=[];self.spots={};self.commands=[];self.next_index=1
        self.silent_status=False;self.drop_add=False;self.bad_index=False;self.reject_add=False;self.slow_add=False
        self.add_entered=threading.Event();self.release_add=threading.Event();self.stopped=False
        self.thread=threading.Thread(target=self.serve_forever,daemon=True);self.thread.start()
    def broadcast(self, msg):
        for p in list(self.peers):
            if p.subscribed:p.send(msg)
    def foreign(self, call='W1FOREIGN', hz=14100000, source='OtherLogger'):
        with self.lock:
            index=self.next_index;self.next_index+=1
            self.spots[index]=dict(callsign=call,rx_freq=str(hz/1e6),source=source)
            self.broadcast(self.status(index));return index
    def status(self,i):return 'S1|spot %d '%i+' '.join(k+'='+v for k,v in self.spots[i].items())
    def stop(self):
        self.release_add.set();self.stopped=True
        for p in list(self.peers):
            try:p.request.shutdown(socket.SHUT_RDWR)
            except OSError:pass
        self.shutdown();self.server_close();self.thread.join(1)


class Peer(socketserver.StreamRequestHandler):
    def setup(self):
        super().setup();self.request.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1);self.write_lock=threading.Lock();self.subscribed=False
        with self.server.lock:self.server.peers.append(self)
    def send(self,s):
        try:
            with self.write_lock:self.wfile.write((s+'\n').encode());self.wfile.flush()
        except (OSError,ValueError):pass
    def handle(self):
        r=self.server
        for line in self.rfile:
            seq,cmd=line.decode().strip()[1:].split('|',1)
            with r.lock:r.commands.append((id(self),cmd,time.monotonic()))
            code='0';reply=''
            if cmd=='sub spot all':
                with r.lock:
                    self.subscribed=True
                    for i in r.spots:self.send(r.status(i))
            elif cmd.startswith('spot add '):
                r.add_entered.set()
                if r.slow_add:r.release_add.wait(4)
                if r.reject_add:
                    self.send('R%s|5000002C|'%seq);continue
                fields=dict(part.split('=',1) for part in cmd.split()[2:])
                with r.lock:
                    # Radio duplicate behaviour is deliberately hostile: an
                    # add for the same key overwrites even a foreign source.
                    index=next((i for i,f in r.spots.items() if f['callsign']==fields['callsign'] and f['rx_freq']==fields['rx_freq']),None)
                    if index is None:index=r.next_index;r.next_index+=1
                    r.spots[index]=fields
                    if not r.silent_status:r.broadcast(r.status(index))
                    reply=str(index)
                if r.drop_add:
                    r.drop_add=False
                    self.request.shutdown(socket.SHUT_RDWR);return
                if r.bad_index:reply='not-an-index'
            elif cmd.startswith('spot remove '):
                index=int(cmd.split()[2])
                with r.lock:
                    if index in r.spots:
                        del r.spots[index];r.broadcast('S1|spot %d removed'%index)
                    else:code='500000BC'
            elif cmd.startswith('spot set '):
                index=int(cmd.split()[2]);fields=dict(part.split('=',1) for part in cmd.split()[3:])
                with r.lock:
                    if index in r.spots:r.spots[index].update(fields);r.broadcast(r.status(index))
                    else:code='500000BC'
            elif cmd=='sub slice all':
                self.send('S1|slice 0 RF_frequency=14.200000 mode=USB in_use=1 index_letter=A client_handle=0x123')
            elif cmd=='slice list':reply='0'
            self.send('R%s|%s|%s'%(seq,code,reply))
    def finish(self):
        with self.server.lock:
            if self in self.server.peers:self.server.peers.remove(self)
        try:super().finish()
        except OSError:pass


class SpotTests(unittest.TestCase):
    def setUp(self):
        self.r=Radio();self.data=spots(4);self.pub=None
    def start(self,**kwargs):
        self.pub=SpotPublisher(lambda host:FlexConnection('127.0.0.1',self.r.server_address[1]),
             lambda filters:list(self.data),panadapter_command,AppError,interval=.025,pace=0,**kwargs)
        return self.pub
    def config(self,**kw):return self.pub.configure('127.0.0.1',dict(enabled=True,program='DX',**kw))
    def own(self):return {i:f for i,f in self.r.spots.copy().items() if f.get('source')==self.pub.source}
    def commands(self,prefix):return [c for _,c,_ in self.r.commands if c.startswith(prefix)]
    def tearDown(self):
        if self.pub:self.pub.close(.5)
        self.r.stop()
    def test_no_total_cap_and_legacy_limit_ignored(self):
        self.data=spots(400)*2;self.start()
        self.pub.configure('127.0.0.1',{'enabled':True,'maxSpots':50})
        until(lambda:len(self.own())==400)
        self.assertEqual(len(self.commands('spot add')),400)
        self.assertNotIn('maxSpots',self.pub.snapshot())
        self.assertEqual(len({(f['callsign'],f['rx_freq']) for f in self.own().values()}),400)
        for bad in (0,1,'yes',None):
            with self.assertRaises(ValueError):self.pub.configure('127.0.0.1',{'enabled':bad})
    def test_unchanged_not_resent_but_changed_metadata_indexed_update(self):
        self.start();self.config();until(lambda:len(self.own())==4)
        n=len(self.commands('spot add'));self.config();time.sleep(.12)
        self.assertEqual(len(self.commands('spot add')),n)
        self.data[0]['mode']='USB'
        until(lambda:len(self.commands('spot set'))==1)
        self.assertEqual(len(self.commands('spot add')),n)
    def test_lifetime_renewal_uses_set_not_add(self):
        self.start();self.config();until(lambda:len(self.pub.owned)==4)
        key=next(iter(self.pub.owned));i,f,t=self.pub.owned[key];self.pub.owned[key]=(i,f,t-550)
        until(lambda:len(self.commands('spot set'))==1)
        self.assertEqual(len(self.commands('spot add')),4)
    def test_disable_and_foreign_collision_preserved(self):
        foreign=self.r.foreign(self.data[0]['call'],self.data[0]['hz'])
        self.start();self.config();until(lambda:len(self.own())==3)
        self.pub.configure('127.0.0.1',{'enabled':False})
        until(lambda:not self.own())
        self.assertEqual(self.r.spots[foreign]['source'],'OtherLogger')
        self.assertFalse(any(c=='spot clear' for _,c,_ in self.r.commands))
    def test_view_switch_removes_old_before_new(self):
        self.data=spots(25);self.start();self.config();until(lambda:len(self.own())==25)
        self.data=spots(25,'N');self.pub.configure('127.0.0.1',{'program':'POTA'})
        until(lambda:len(self.own())==25 and all(f['callsign'].startswith('N') for f in self.own().values()))
        cmds=[c for _,c,_ in self.r.commands]
        last_remove=max(i for i,c in enumerate(cmds) if c.startswith('spot remove'))
        first_new=min(i for i,c in enumerate(cmds) if c.startswith('spot add') and 'callsign=N' in c)
        self.assertLess(last_remove,first_new)
    def test_stale_feed_and_stale_individual_reports_removed(self):
        self.start();self.config();until(lambda:len(self.own())==4)
        for s in self.data:s['time']=time.time()-4000
        until(lambda:not self.own())
    def test_changed_source_is_not_removed(self):
        self.start();self.config();until(lambda:len(self.own())==4)
        i=next(iter(self.own()))
        with self.r.lock:
            self.r.spots[i]['source']='AnotherApp';self.r.broadcast(self.r.status(i))
        until(lambda:self.pub.radio.spot_snapshot()[i]['source']=='AnotherApp')
        self.pub.disable();until(lambda:not self.own())
        self.assertIn(i,self.r.spots)
        self.assertNotIn('spot remove %d'%i,self.commands('spot remove'))
    def test_lost_add_ack_does_not_flood_and_orphan_is_removed(self):
        self.r.drop_add=True;self.start();self.config()
        until(lambda:self.pub.uncertain_until>time.monotonic())
        until(lambda:len(self.commands('spot remove'))>=1)
        time.sleep(.15)
        self.assertEqual(len(self.commands('spot add')),1)
        self.pub.uncertain_until=0
        until(lambda:len(self.own())==4)
    def test_invalid_add_index_pauses_and_cleans_status_owned_spot(self):
        self.r.bad_index=True;self.start();self.config()
        until(lambda:len(self.commands('spot remove'))>=1)
        self.assertEqual(len(self.commands('spot add')),1)
        self.assertTrue(self.pub.snapshot()['pending'])
    def test_expired_index_is_forgotten_and_recreated(self):
        self.start();self.config();until(lambda:len(self.own())==4)
        with self.r.lock:
            index=next(iter(self.own()));del self.r.spots[index];self.r.broadcast('S1|spot %d removed'%index)
        until(lambda:len(self.commands('spot add'))==5)
        self.assertEqual(len(self.own()),4)
    def test_heartbeat_expiry_removes_own_spots(self):
        self.start();self.config();until(lambda:len(self.own())==4)
        self.pub.lease=0
        until(lambda:not self.own())
    def test_callsign_filter(self):
        self.start();self.pub.configure('127.0.0.1',{'search':'K1AA'})
        until(lambda:len(self.own())==1)
        self.assertEqual(next(iter(self.own().values()))['callsign'],'K1AA')
    def test_rapid_revisions_during_slow_add_end_at_latest_intent(self):
        self.r.slow_add=True;self.start();self.config();self.assertTrue(self.r.add_entered.wait(2))
        self.data=spots(3,'N');self.pub.configure('127.0.0.1',{'program':'POTA'})
        self.pub.disable();self.r.release_add.set()
        until(lambda:not self.own() and any(c.startswith('spot remove') for _,c,_ in self.r.commands))
        self.assertEqual(len(self.commands('spot add')),1)
    def test_separate_control_connection_and_nonblocking_http(self):
        server=SpotterServer(0,self.r.server_address[1])
        server.spot_publisher.close(.1)
        server.spot_publisher=self.start()
        server.radio=FlexConnection('127.0.0.1',self.r.server_address[1]);server.radio_host='127.0.0.1'
        t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        def post(path,data):
            req=Request(server.origin+path,data=json.dumps(data).encode(),headers={'Origin':server.origin,
                 'X-Spotter-Token':server.token,'Content-Type':'application/json'})
            with urlopen(req,timeout=2) as reply:return json.load(reply)
        try:
            self.r.slow_add=True
            before=time.monotonic();post('/api/panadapter',{'host':'127.0.0.1','enabled':True})
            self.assertLess(time.monotonic()-before,.5)
            self.assertTrue(self.r.add_entered.wait(2))
            before=time.monotonic();result=post('/api/radio',{'host':'127.0.0.1'})
            self.assertLess(time.monotonic()-before,.5);self.assertEqual(result['slices'][0]['letter'],'A')
            control_ids={i for i,c,_ in self.r.commands if c=='slice list'}
            spot_ids={i for i,c,_ in self.r.commands if c.startswith('spot add')}
            self.assertTrue(control_ids.isdisjoint(spot_ids))
            self.assertFalse(any(c.startswith(('client gui','dvk','xmit')) for _,c,_ in self.r.commands))
            with self.assertRaises(HTTPError) as error:post('/api/panadapter',{'host':'127.0.0.1','enabled':'yes'})
            self.assertEqual(error.exception.code,400)
        finally:
            self.r.release_add.set();server.shutdown();server.server_close();t.join(1)
            self.pub=None

    def test_batch_size_and_interval_are_bounded(self):
        self.data=spots(35)
        self.pub=SpotPublisher(lambda host:FlexConnection('127.0.0.1',self.r.server_address[1]),
             lambda filters:list(self.data),panadapter_command,AppError,interval=.2,pace=0)
        self.config();until(lambda:len(self.own())==35)
        times=[t for _,c,t in self.r.commands if c.startswith('spot add')]
        for i in (10,20,30):self.assertGreaterEqual(times[i]-times[i-1],.18)
    def test_new_radio_target_cleans_previous_session_first(self):
        self.start();self.config();until(lambda:len(self.own())==4)
        self.pub.configure('127.0.0.2',{'enabled':True})
        until(lambda:self.pub.host=='127.0.0.2' and len(self.own())==4)
        commands=[c for _,c,_ in self.r.commands]
        self.assertEqual(len([c for c in commands if c.startswith('spot remove')]),4)
        self.assertEqual(len([c for c in commands if c.startswith('spot add')]),8)
    def test_explicit_rejection_does_not_reserve_unknown_capacity(self):
        self.r.reject_add=True;self.start();self.config()
        until(lambda:len(self.commands('spot add'))>0)
        until(lambda:self.pub.uncertain_until==0)
        self.r.reject_add=False
        until(lambda:len(self.own())==4)

    def test_missing_add_status_does_not_free_acknowledged_capacity(self):
        self.r.silent_status=True;self.start();self.config()
        until(lambda:len(self.pub.owned)==4)
        time.sleep(.15)
        self.assertEqual(len(self.commands('spot add')),4)
        self.pub.disable();time.sleep(.12)
        self.assertEqual(len(self.commands('spot add')),4)
        self.assertEqual(len(self.commands('spot remove')),0)
        self.assertEqual(len(self.pub.owned),4)

    def test_radio_report_age_selection_uses_original_time_and_actively_removes(self):
        now=time.time()
        for spot,age in zip(self.data,(0,360,720,1500)):spot['time']=now-age
        self.start();self.config();until(lambda:len(self.own())==4)
        for age,count in ((900,3),(1800,4),(2700,4),(3600,4)):
            self.pub.configure('127.0.0.1',{'enabled':True,'program':'DX','maxAge':age})
            until(lambda:len(self.own())==count)
        self.assertEqual(len(self.data),4)  # radio selection must never truncate the app feed
        self.assertEqual(len(self.pub.feed({})),4)
        for bad in (True,0,50,900.0,'900',None):
            with self.assertRaises(ValueError):self.pub.configure('127.0.0.1',{'maxAge':bad})

    def test_new_report_replaces_old_radio_marker_same_call_band_mode(self):
        a={**self.data[0],'band':'20 m','time':time.time()-30}
        self.data=[a];self.start();self.config();until(lambda:len(self.own())==1)
        b={**a,'hz':a['hz']+2000,'time':time.time()}
        self.data=[a,b]
        until(lambda:len(self.own())==1 and float(next(iter(self.own().values()))['rx_freq'])==b['hz']/1e6)
        self.assertEqual(len(self.commands('spot add')),2)
        self.assertEqual(len(self.commands('spot remove')),1)

if __name__=='__main__':unittest.main()
