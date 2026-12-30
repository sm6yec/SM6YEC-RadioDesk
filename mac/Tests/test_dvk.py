import socket
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).parent.parent/'SM6YEC RadioDesk 2.1.app/Contents/Resources'))
from spotter import FlexConnection, AppError

class Radio:
    def __init__(self):
        self.client, self.peer = socket.socketpair()
        self.sent=[]
        self.error=None
        self.frequencies={0:"14.039550"}
        self.tune_error=None
        self.width_error=None
        self.modes={0:"CW"}
        self.mode_error=None
        self.mode_echo=True
        self.mode_reassign=False
        self.width_echo=True
        self.edges=(-900,900)
        self.echo_tune=True
        self.reassign_tuned_owner=False
        self.emit_playback=False
        self.stop_emits_idle=True
        self.current_status="idle"
        self.echo_filter_updates=True
        self.filters={key:'0' for key in ('nb','nr','anf','apf','wnb','audio_mute','nrf','nrl','nrs','rnn','anfl','anft')}
        self.aliases={'lms_nr':'nrl','speex_nr':'nrs','rnnoise':'rnn','lms_anf':'anfl'}
        self.peer.settimeout(.1)
        self.stop=False
        self.lock=threading.Lock()
        self.thread=threading.Thread(target=self.run,daemon=True)
        self.thread.start()
        with patch('socket.create_connection',return_value=self.client):
            self.connection=FlexConnection('test',4992)
    def send(self,text):
        with self.lock: self.peer.sendall((text+'\n').encode())
    def run(self):
        buf=b''
        while not self.stop:
            try: chunk=self.peer.recv(4096)
            except socket.timeout: continue
            except OSError: return
            if not chunk:return
            buf+=chunk
            while b'\n' in buf:
                raw,buf=buf.split(b'\n',1)
                seq,cmd=raw.decode()[1:].split('|',1)
                self.sent.append(cmd)
                if cmd=='sub dvk all':
                    self.send(f'S1|dvk status={self.current_status} enabled=1')
                    self.send('S1|dvk added id=1 name="Mattias\' CQ" duration=4210')
                    self.send('S1|dvk added id=2 name="Empty" duration=0')
                    self.send('S1|dvk added id=3 name="CQ DX" duration=1230')
                    self.send('S1|dvk added id=6 name="Six" duration=1000')
                    self.send('S1|dvk added id=7 name="Seven" duration=1000')
                    self.send('S1|dvk added id=12 name="Twelve" duration=1000')
                if cmd=='sub slice all':
                    self.send(f'S1|slice 0 RF_frequency={self.frequencies[0]} mode={self.modes[0]} in_use=1 index_letter=A client_handle=0x123 filter_lo={self.edges[0]} filter_hi={self.edges[1]} '+
                              ' '.join(f'{key}={value}' for key,value in self.filters.items()))
                if cmd.startswith('dvk playback_start') and self.emit_playback:
                    self.current_status='playback'
                    self.send(f'S1|dvk status=playback id={cmd.split("id=")[1]} enabled=1')
                if cmd=='dvk playback_stop':
                    self.current_status='idle'
                    if self.stop_emits_idle:self.send('S1|dvk status=idle enabled=1')
                if cmd.startswith('slice set '):
                    fields=cmd.split(' ',3)[3]
                    key,value=fields.split('=',1)
                    if key=='mode':
                        if not self.mode_error:
                            index=int(cmd.split()[2]);self.modes[index]=value
                            if self.mode_echo:self.send(f'S1|slice {index} '+fields+(' client_handle=other' if self.mode_reassign else ''))
                    else:
                        self.filters[self.aliases.get(key,key)]=value
                        if self.echo_filter_updates:self.send('S1|slice 0 '+fields)
                if cmd.startswith('slice tune ') and not self.tune_error:
                    parts=cmd.split();index=int(parts[2]);self.frequencies[index]=parts[3]
                    if self.echo_tune:
                        extra=' client_handle=other' if self.reassign_tuned_owner else ''
                        self.send(f'S1|slice {index} RF_frequency={parts[3]}'+extra)
                if cmd.startswith('filt ') and not self.width_error:
                    _,index,lo,hi=cmd.split();self.edges=(int(lo),int(hi))
                    if self.width_echo:self.send(f'S1|slice {index} filter_lo={lo} filter_hi={hi}')
                response='0' if cmd=='slice list' else ''
                code=self.error if cmd.startswith('dvk playback_start') and self.error else '0'
                if cmd.startswith('slice tune ') and self.tune_error:code=self.tune_error
                if cmd.startswith('filt ') and self.width_error:code=self.width_error
                if cmd.startswith('slice set ') and ' mode=' in cmd and self.mode_error:code=self.mode_error
                self.send(f'R{seq}|{code}|{response}')
    def close(self):
        self.stop=True
        self.connection.close()
        self.peer.close()
        self.thread.join(1)
    def wait_status(self,status):
        deadline=time.monotonic()+1
        with self.connection.condition:
            while self.connection.dvk_state.get('status')!=status:
                remaining=deadline-time.monotonic()
                if remaining<=0:raise AssertionError('Status did not arrive')
                self.connection.condition.wait(remaining)

class DvkTests(unittest.TestCase):
    def setUp(self):self.r=Radio();self.c=self.r.connection
    def tearDown(self):self.r.close()
    def test_subscription_and_quoted_names(self):
        for _ in range(5):result=self.c.dvk('status')
        self.assertEqual(self.r.sent.count('sub dvk all'),1)
        self.assertEqual(result['slots'][1]['name'],"Mattias' CQ")
    def test_delayed_status_blocks_double_start(self):
        self.assertEqual(self.c.dvk('play',1)['state']['status'],'starting')
        with self.assertRaises(AppError):self.c.dvk('play',3)
        self.r.send('S1|dvk status=idle enabled=1')
        self.assertEqual(self.c.dvk('status')['state']['status'],'starting')
        self.r.send('S1|dvk status=playback id=1 enabled=1');self.r.wait_status('playback')
        with self.assertRaises(AppError):self.c.dvk('play',3)
        self.r.send('S1|dvk status=idle enabled=1');self.r.wait_status('idle')
        self.assertEqual(self.c.dvk('status')['state']['status'],'idle')
        self.assertEqual(sum(x.startswith('dvk playback_start') for x in self.r.sent),1)
    def test_stop_while_waiting_for_start(self):
        self.c.dvk('play',1)
        self.assertEqual(self.c.dvk('stop')['state']['status'],'idle')
        self.assertIn('dvk playback_stop',self.r.sent)
    def test_stop_refreshes_snapshot_without_idle_event(self):
        self.c.dvk('play',1)
        self.r.stop_emits_idle=False
        self.assertEqual(self.c.dvk('stop')['state']['status'],'idle')
        self.assertEqual(self.c.dvk('play',6)['state']['status'],'starting')

    def test_stop_is_sent_before_snapshot_subscription(self):
        self.c.dvk('stop')
        self.assertEqual(self.r.sent,['dvk playback_stop','sub dvk all'])
    def test_empty_invalid_busy_disabled_never_transmit(self):
        self.c.dvk('status')
        for slot in (2,0,13,True,'1'):
            with self.assertRaises(AppError):self.c.dvk('play',slot)
        for state in ('recording','preview','playback'):
            self.r.send(f'S1|dvk status={state} enabled=1');self.r.wait_status(state)
            with self.assertRaises(AppError):self.c.dvk('play',1)
        self.r.send('S1|dvk status=idle enabled=0');self.r.wait_status('idle')
        with self.assertRaises(AppError):self.c.dvk('play',1)
        self.assertFalse(any(x.startswith('dvk playback_start') for x in self.r.sent))
    def test_slice_reading_and_unsolicited_updates(self):
        self.assertEqual(self.c.slices()[0]['mhz'],'14.039550')
        self.c.dvk('status')
        self.r.send('S1|dvk status=playback id=3 enabled=1');self.r.wait_status('playback')
        self.assertEqual(self.c.dvk('status')['state']['status'],'playback')
        self.assertEqual(self.c.slices()[0]['letter'],'A')
    def test_license_error_does_not_repeat_start(self):
        self.r.error='50004001'
        with self.assertRaises(AppError):self.c.dvk('play',1)
        with self.assertRaises(AppError):self.c.dvk('status')
        self.assertEqual(sum(x.startswith('dvk playback_start') for x in self.r.sent),1)
    def test_deleted_slot_and_snapshot_are_independent(self):
        result=self.c.dvk('status');result['slots'][1]['duration']='0'
        self.assertEqual(self.c.dvk('status')['slots'][1]['duration'],'4210')
        self.c._accept_line('S1|dvk deleted id=1')
        with self.assertRaises(AppError):self.c.dvk('play',1)
    def test_playback_event_before_ack_and_completion(self):
        self.r.emit_playback=True
        self.assertEqual(self.c.dvk('play',1)['state']['status'],'playback')
        self.r.send('S1|dvk status=idle enabled=1');self.r.wait_status('idle')
        self.assertEqual(self.c.dvk('play',3)['state']['status'],'playback')
    def test_short_playback_without_playback_event_recovers_from_snapshot(self):
        self.c.dvk('play',1)
        self.c.dvk_pending_since -= 2
        self.assertEqual(self.c.dvk('status')['state']['status'],'idle')

    def test_dsp_controls_use_selected_slice_and_confirmed_state(self):
        target=self.c.slices()[0]
        self.assertFalse(self.c.dsp(target)['controls']['nb'])
        self.assertTrue(self.c.dsp(target,'toggle','nb')['controls']['nb'])
        self.assertFalse(self.c.dsp(target,'toggle','nb')['controls']['nb'])
        self.assertTrue(self.c.dsp(target,'toggle','apf')['controls']['apf'])
        self.assertTrue(self.c.dsp(target,'toggle','wnb')['controls']['wnb'])
        self.assertEqual(self.r.sent.count('slice set 0 nb=1'),1)

    def test_dsp_rejects_changed_slice_mode_and_command_injection(self):
        target=self.c.slices()[0]
        for changed in ({**target,'owner':'other'},{**target,'id':True}):
            with self.assertRaises(AppError):self.c.dsp(changed,'toggle','nb')
        for key in ('nr=1 tx=1','tx','anf'):
            with self.assertRaises(AppError):self.c.dsp(target,'toggle',key)
        self.assertFalse(any(x.startswith('slice set') for x in self.r.sent))
        self.c._accept_line('S1|slice 0 mode=FM')
        with self.assertRaises(AppError):self.c.dsp(target,'toggle','nr')

    def test_dsp_status_does_not_send_commands(self):
        target=self.c.slices()[0]; count=len(self.r.sent)
        for _ in range(5):self.c.dsp(target)
        self.assertEqual(len(self.r.sent),count)

    def test_all_nine_filters_on_and_off_with_radio_status_names(self):
        target=self.c.slices()[0]
        self.c._accept_line('S1|slice 0 mode=USB')
        mapping={'nb':'nb','nr':'nr','anf':'anf','nrf':'nrf','nrl':'lms_nr',
                 'nrs':'speex_nr','rnn':'rnnoise','anfl':'lms_anf','anft':'anft'}
        for control,command in mapping.items():
            self.assertTrue(self.c.dsp(target,'set',control,True)['controls'][control])
            self.assertFalse(self.c.dsp(target,'set',control,False)['controls'][control])
            self.assertIn(f'slice set 0 {command}=1',self.r.sent)
            self.assertIn(f'slice set 0 {command}=0',self.r.sent)
        for key in ('nrl','nrs','rnn','anfl'):
            self.c._accept_line(f'S1|slice 0 {key}=1')
            self.assertTrue(self.c.dsp(target)['controls'][key])
            self.assertFalse(self.c.dsp(target,'set',key,False)['controls'][key])

    def test_active_filter_can_always_be_switched_off_after_mode_change(self):
        target=self.c.slices()[0]
        self.c._accept_line('S1|slice 0 mode=CW anf=1 anfl=1 anft=1 rnn=1')
        for key in ('anf','anfl','anft','rnn'):
            self.assertFalse(self.c.dsp(target,'set',key,False)['controls'][key])
            with self.assertRaises(AppError):self.c.dsp(target,'set',key,True)
        self.c._accept_line('S1|slice 0 mode=FM nr=1 nb=1')
        self.assertFalse(self.c.dsp(target,'set','nr',False)['controls']['nr'])
        self.assertFalse(self.c.dsp(target,'set','nb',False)['controls']['nb'])

    def test_explicit_off_is_idempotent_and_validated(self):
        target=self.c.slices()[0]
        for _ in range(2):self.assertFalse(self.c.dsp(target,'set','nb',False)['controls']['nb'])
        self.assertEqual(self.r.sent.count('slice set 0 nb=0'),2)
        for enabled in (None,1,'false'):
            with self.assertRaises(AppError):self.c.dsp(target,'set','nb',enabled)

    def test_missing_change_event_reads_snapshot_then_allows_off(self):
        target=self.c.slices()[0]
        self.r.echo_filter_updates=False
        for key in ('nb','nr','nrf','nrl','nrs'):
            self.assertTrue(self.c.dsp(target,'set',key,True)['controls'][key])
            self.assertFalse(self.c.dsp(target,'set',key,False)['controls'][key])
            self.assertEqual(self.r.filters[key],'0')
        self.assertEqual(self.r.sent.count('sub slice all'),11)

    def test_http_route_false_is_not_lost_with_silent_filter_changes(self):
        import json
        from urllib.request import Request,urlopen
        from spotter import SpotterServer
        target=self.c.slices()[0]
        self.r.echo_filter_updates=False
        server=SpotterServer(0,4992)
        server.radio=self.c;server.radio_host='192.168.1.43'
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            for enabled in (True,False,True,False):
                payload={'host':'192.168.1.43','slice':target,'action':'set','control':'nb','enabled':enabled}
                request=Request(server.origin+'/api/dsp',data=json.dumps(payload).encode(),headers={
                    'Content-Type':'application/json','X-Spotter-Token':server.token,'Origin':server.origin})
                with urlopen(request) as response:result=json.load(response)
                self.assertIs(result['controls']['nb'],enabled)
            self.assertEqual([cmd for cmd in self.r.sent if cmd.startswith('slice set')],
                             ['slice set 0 nb=1','slice set 0 nb=0','slice set 0 nb=1','slice set 0 nb=0'])
        finally:
            server.shutdown();server.server_close();thread.join(1)

    def test_dvk_memories_seven_through_twelve_use_native_ids(self):
        self.r.emit_playback=True
        for slot in (7,12):
            self.assertEqual(self.c.dvk('play',slot)['state']['id'],str(slot))
            self.assertIn(f'dvk playback_start id={slot}',self.r.sent)
            self.assertEqual(self.c.dvk('stop')['state']['status'],'idle')
        with self.assertRaises(AppError):self.c.dvk('play',11)
        with self.assertRaises(AppError):self.c.dvk('play',13)

    def test_disconnect_fails_without_retry(self):
        self.c.dvk('status');self.r.peer.shutdown(socket.SHUT_RDWR)
        with self.c.condition:
            self.c.condition.wait_for(lambda:self.c.failure is not None,timeout=1)
        with self.assertRaises(ConnectionError):self.c.dvk('play',1)
        self.assertFalse(any(x.startswith('dvk playback_start') for x in self.r.sent))

if __name__=='__main__': unittest.main(verbosity=2)
