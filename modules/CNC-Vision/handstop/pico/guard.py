"""Watchdog rules. Plain Python so the same file is tested on a PC and runs on the Pico."""
STOPPED, ARMING, RUN = 0, 1, 2


class Guard:
    BEAT_US = 35000        # no heartbeat edge for this long: stop
    PROVE_US = 500000      # healthy signals needed before the relay closes
    GIVE_UP_US = 6000000
    DEBOUNCE_US = 50000

    def __init__(self, diff=lambda a, b: a-b):
        self.diff = diff
        self.state, self.t0, self.good, self.last_beat, self.level = STOPPED, 0, None, None, 0
        self.up_since, self.ready, self.why = None, False, 'power on'

    def stop(self, why):
        self.state, self.why, self.ready, self.up_since = STOPPED, why, False, None

    def step(self, t, permit, beat, button):
        """Returns (relay, ask_to_run). button is 1 while pressed."""
        d = self.diff
        if beat != self.level:
            self.level, self.last_beat = beat, t
        alive = self.last_beat is not None and d(t, self.last_beat) <= self.BEAT_US
        if self.state == RUN:
            if not permit:
                self.stop('camera stop')
            elif not alive:
                self.stop('heartbeat lost')
        elif self.state == ARMING:
            if permit and alive:
                if self.good is None:
                    self.good = t
                elif d(t, self.good) >= self.PROVE_US:
                    self.state = RUN
            else:
                if self.good is not None:
                    self.stop('signal lost while arming')
                elif d(t, self.t0) > self.GIVE_UP_US:
                    self.stop('no answer from the camera')
        else:
            # The button must be seen released first, so a jammed or taped button cannot arm.
            if button:
                if self.ready:
                    self.ready = False
                    if permit:
                        self.why = 'permit wire stuck on'
                    else:
                        self.state, self.t0, self.good = ARMING, t, None
                self.up_since = None
            elif self.up_since is None:
                self.up_since = t
            elif d(t, self.up_since) > self.DEBOUNCE_US:
                self.ready = True
        return self.state == RUN, self.state != STOPPED
