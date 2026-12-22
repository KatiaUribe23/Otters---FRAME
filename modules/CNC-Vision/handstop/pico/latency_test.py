# Measures light -> camera -> Pi -> stop signal -> relay contact, on the bench. DISCONNECT THE MACHINE FIRST.
# Tape a bright white LED strip about 80 x 80 mm under a sheet of white paper, lying across the outer line.
# GP16 drives its transistor. Wire the relay contact between 3V3 and GP17. Run from Thonny while handstop.py runs with --output pico.
import time, random
from machine import Pin
relay, permit, ask = Pin(15, Pin.OUT, value=0), Pin(2, Pin.IN, Pin.PULL_DOWN), Pin(4, Pin.OUT, value=0)
light, contact = Pin(16, Pin.OUT, value=0), Pin(17, Pin.IN, Pin.PULL_DOWN)
rows = []
for n in range(30):
    ask.value(0); light.value(0); time.sleep_ms(700); ask.value(1)
    t = time.ticks_ms()
    while not permit.value():
        if time.ticks_diff(time.ticks_ms(), t) > 6000: raise SystemExit('camera did not arm')
    relay.value(1); time.sleep_ms(600+random.getrandbits(8))
    if not (permit.value() and contact.value()): print('skipped'); relay.value(0); continue
    light.value(1); t = time.ticks_us()
    while permit.value() and time.ticks_diff(time.ticks_us(), t) < 500000: pass
    a = time.ticks_diff(time.ticks_us(), t); relay.value(0)
    while contact.value() and time.ticks_diff(time.ticks_us(), t) < 600000: pass
    b = time.ticks_diff(time.ticks_us(), t); rows.append((b, a)); print(n+1, 'signal %.1f ms' % (a/1000), 'contact open %.1f ms' % (b/1000))
light.value(0); ask.value(0); rows.sort()
if rows: print('contact open: median %.1f ms, worst %.1f ms of %d' % (rows[len(rows)//2][0]/1000, rows[-1][0]/1000, len(rows)))
