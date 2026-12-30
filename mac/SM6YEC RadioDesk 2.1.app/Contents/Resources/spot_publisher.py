"""Paced, asynchronous FlexRadio spot reconciliation, shared by Mac and Windows.

Only this worker owns the spot TCP session. It never acquires the radio-control
lock. Failed/ambiguous adds reserve capacity until their acknowledged index is
recovered or their finite radio lifetime has elapsed. No global clear is used.
"""
import logging
import re
import secrets
import threading
import time
from spot_selection import SPOT_AGES, DEFAULT_AGE, select_spots

LIFETIME = 600
BATCH = 10
INTERVAL = 5.0
PACE = 0.1
LEASE = 30.0
LOG = logging.getLogger(__name__)


def spot_key(fields):
    try:
        return fields['callsign'].upper(), round(float(fields['rx_freq'])*1000000)
    except (KeyError, ValueError, OverflowError, TypeError):
        return None


class SpotPublisher:
    def __init__(self, connect, feed, command, rejected, *, interval=INTERVAL, pace=PACE):
        self.connect, self.feed, self.command, self.rejected = connect, feed, command, rejected
        self.interval, self.pace = interval, pace
        self.source = 'RadioDesk-' + secrets.token_hex(8)
        self.condition = threading.Condition()
        self.revision = 0
        self.target = None
        self.filters = {}
        self.lifetimes = {}
        self.lease = 0
        self.radio = None
        self.host = None
        self.owned = {}  # key -> acknowledged index, fingerprint, last renewal
        self.uncertain_until = 0
        self.error = ''
        self.desired_count = 0
        self.count = 0
        self.pending = False
        self.stopping = False
        self.shutdown_deadline = float('inf')
        self.thread = threading.Thread(target=self._run, name='RadioDesk-spots', daemon=True)
        self.thread.start()

    def configure(self, host, payload):
        enabled = payload.get('enabled', True)
        max_age = payload.get('maxAge', DEFAULT_AGE)
        if type(enabled) is not bool or type(max_age) is not int or max_age not in SPOT_AGES:
            raise ValueError('Invalid spot settings.')
        filters = {k: payload.get(k) for k in ('program', 'band', 'bands', 'continent', 'mode', 'modes', 'search')}
        filters['maxAge'] = max_age
        for key in ('bands', 'modes'):
            if filters[key] is None: filters[key] = []
        # Requests and worker share only a small in-memory snapshot, never I/O.
        with self.condition:
            target = host if enabled else None
            if (target, filters) != (self.target, self.filters):
                self.revision += 1
                self.target, self.filters = target, filters
                self.pending = True
            self.lease = time.monotonic() + LEASE
            self.condition.notify_all()
            return self._status()

    def disable(self):
        with self.condition:
            self.target = None
            self.revision += 1
            self.pending = True
            self.condition.notify_all()

    def _status(self):
        return {'count': self.count, 'desired': self.desired_count,
                'maxAge': self.filters.get('maxAge', DEFAULT_AGE),
                'pending': self.pending, 'error': self.error,
                'enabled': self.target is not None, 'revision': self.revision}

    def snapshot(self):
        with self.condition:
            return self._status()

    def close(self, timeout=4):
        # Best effort active removal on app quit, with a bounded shutdown. The
        # worker continues cleanup if the socket is slow; finite lifetime is the
        # fallback after process exit or a lost network connection.
        with self.condition:
            self.shutdown_deadline = time.monotonic() + timeout
            self.stopping = True
            self.target = None
            self.revision += 1
            self.condition.notify_all()
        self.thread.join(timeout)

    def _current(self, revision):
        with self.condition:
            return self.revision == revision

    def _open(self):
        if self.radio and (self.radio.closed or self.radio.failure):
            self.radio.close()
            self.radio = None
        if self.radio is None:
            self.radio = self.connect(self.host)
            self.radio.command('sub spot all')
            # Status replay precedes the command response on current firmware;
            # a quiet window also accommodates status streamed just after it.
            self.radio.wait_spot_snapshot()

    def _inventory(self):
        return self.radio.spot_snapshot()

    @staticmethod
    def lifetime_for(count):
        cycles = (count+BATCH-1)//BATCH
        return max(LIFETIME, int(cycles*(INTERVAL+BATCH*PACE)*3+60))

    def _wire(self, command, lifetime):
        return (command.replace('timestamp=0 ', 'timestamp=%d ' % int(time.time()))
                .replace('source=RadioDesk', 'source='+self.source)
                .replace('lifetime_seconds=%d ' % LIFETIME, 'lifetime_seconds=%d ' % lifetime))

    def _remove(self, index):
        # Recheck source immediately before *every* destructive command. If
        # another client replaced a spot, relinquish it without touching it.
        fields = self.radio.spot_at(index)
        if fields is None or fields.get('source') != self.source:
            return
        try:
            self.radio.command('spot remove %d' % index)
        except self.rejected as error:
            if not re.search(r'code 500000bc\b', str(error), re.I):
                raise

    def _step(self):
        with self.condition:
            if self.target and time.monotonic() > self.lease:
                self.target = None
                self.revision += 1
            revision, target, filters = self.revision, self.target, dict(self.filters)
        now = time.monotonic()
        # Finish cleaning the previous radio before sending anything to a new
        # radio. This happens only on the spot thread, not the control thread.
        switching = self.host is not None and self.host != target
        if self.host is None:
            self.host = target
        if self.host is None:
            self.count = self.desired_count = 0
            self.pending = False
            return
        desired = {}
        feed_error = ''
        if not switching and target:
            try:
                for spot in select_spots(self.feed(filters), filters["maxAge"], now=time.time()):
                    # Reject stale individual reports even if a feed refresh
                    # itself is recent. Missing timestamps are not publishable.
                    if filters.get('search') and str(filters['search']).upper() not in spot['call'].upper():
                        continue
                    stamp = spot.get('time')
                    if not isinstance(stamp, (int, float)) or not time.time()-filters['maxAge'] <= stamp <= time.time()+300:
                        continue
                    wire = self.command(spot, 0)
                    if wire:
                        key = spot['call'].upper(), spot['hz']
                        desired.setdefault(key, wire)
            except Exception as error:
                # Never retain an old filtered list when the feed is stale.
                feed_error = str(error)
        if not self._current(revision):
            return
        self.desired_count = len(desired)
        self._open()
        inventory = self._inventory()
        foreign_keys = {spot_key(f) for f in inventory.values() if f.get('source') != self.source}
        desired = {key: wire for key, wire in desired.items() if key not in foreign_keys}
        self.desired_count = len(desired)
        # A fixed 600-second lifetime cannot sustain a large list at the safe
        # FILMFIX6 send rate. Reserve three complete sweeps plus a minute, so
        # renewal does not crowd out initial delivery. Live stale removal still
        # runs each cycle; only the crash/offline expiry fallback grows.
        lifetime = self.lifetime_for(len(desired))
        # Recover orphaned acknowledged/status-only adds by session source.
        # In particular this recovers an add whose reply was lost.
        ours = {i: f for i, f in inventory.items() if f.get('source') == self.source}
        tracked = {record[0] for record in self.owned.values()}
        orphaned = [i for i in ours if i not in tracked]
        budget = BATCH
        for index in orphaned:
            if not self._current(revision) or budget == 0:
                return
            self._remove(index)
            budget -= 1
            if self.pace: time.sleep(self.pace)
        # On an ambiguous add we cannot prove that replay contains everything.
        # Reserve one slot and pause all new adds for its maximum lifetime.
        uncertain = now < self.uncertain_until
        if not uncertain:
            self.uncertain_until = 0
        for key, record in list(self.owned.items()):
            index, fingerprint, sent_at = record
            fields = self.radio.spot_at(index)
            if fields is None or 'source' not in fields:
                # A missing/delayed status is NOT evidence that an acknowledged
                # add disappeared. Never free its capacity and flood duplicates.
                if self.radio.spot_removed(index) or now-sent_at >= self.lifetimes.get(index, LIFETIME)+5:
                    self.lifetimes.pop(index, None)
                    del self.owned[key]
                continue
            if fields.get('source') != self.source:
                self.lifetimes.pop(index, None)
                del self.owned[key]
                continue
            if key not in desired:
                if budget == 0 or not self._current(revision):
                    break
                self._remove(index)
                self.lifetimes.pop(index, None)
                del self.owned[key]
                budget -= 1
                if self.pace: time.sleep(self.pace)
        # All obsolete markers are removed before new ones are added.
        stale = any(key not in desired for key in self.owned) or bool(orphaned)
        if not stale and not uncertain:
            # Oldest acknowledged markers get renewal priority over new adds.
            ordered = sorted(desired, key=lambda key: (key not in self.owned, self.owned.get(key, (0, 0, float('inf')))[2]))
            for key in ordered:
                wire = desired[key]
                if budget == 0 or not self._current(revision):
                    break
                if self.radio.spot_conflict(key, self.source):
                    continue  # never overwrite a spot owned by another program
                record = self.owned.get(key)
                if record:
                    index, fingerprint, sent_at = record
                    if fingerprint == wire and now-sent_at < self.lifetimes.get(index, LIFETIME)*0.9:
                        continue
                    if (self.radio.spot_at(index) or {}).get('source') != self.source:
                        continue
                    # Indexed update, not another add. Only changes or the
                    # near-expiry lifetime renewal generate this command.
                    update = wire.replace('spot add ', 'spot set %d ' % index, 1)
                    self.radio.command(self._wire(update, lifetime))
                    self.lifetimes[index] = lifetime
                    self.owned[key] = (index, wire, time.monotonic())
                else:
                    self.uncertain_until = time.monotonic()+lifetime+5
                    try:
                        reply = self.radio.command(self._wire(wire, lifetime)).strip()
                    except self.rejected:
                        self.uncertain_until = 0  # explicit rejection cannot create a spot
                        raise
                    if not reply.isdecimal():
                        raise ValueError('Unconfirmed radio spot index; additions paused for safety.')
                    index = int(reply)
                    # Add ACKs are not ownership proof if a competing client
                    # changed the same index in the meantime.
                    self.owned[key] = (index, wire, time.monotonic())
                    self.lifetimes[index] = lifetime
                    self.uncertain_until = 0
                budget -= 1
                if self.pace: time.sleep(self.pace)
        self.count = len(self.owned)
        self.pending = stale or uncertain or len(self.owned) < len(desired) or any(
            record[1] != desired.get(key) or now-record[2] >= self.lifetimes.get(record[0], LIFETIME)*0.9
            for key, record in self.owned.items())
        self.error = feed_error or ('Unconfirmed spot add; waiting for its safe expiry.' if uncertain else '')
        if switching and not self.owned and not orphaned and not uncertain:
            self.radio.close()
            self.radio, self.host = None, None
            self.count = 0
            self.pending = target is not None

    def _run(self):
        next_run = 0
        while True:
            with self.condition:
                if self.stopping and time.monotonic() >= self.shutdown_deadline:
                    if self.radio: self.radio.close()
                    return
                delay = next_run-time.monotonic()
                if delay > 0:
                    self.condition.wait(min(delay, max(0, self.shutdown_deadline-time.monotonic())))
                    continue
            try:
                self._step()
            except Exception as error:
                self.error = str(error)
                self.pending = True
                LOG.warning('Spot sync on %s: %s', self.host, error)
                if self.radio:
                    self.radio.close()
                    self.radio = None
            with self.condition:
                if self.stopping and self.host is None:
                    return
            next_run = time.monotonic()+self.interval
