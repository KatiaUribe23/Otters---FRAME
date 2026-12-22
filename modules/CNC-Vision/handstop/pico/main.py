# Raspberry Pi Pico, MicroPython. Copy guard.py and main.py to the board.
# The relay is energised only while the camera computer proves it is alive and clear.
import gc
import time
from machine import Pin, WDT
from guard import Guard, STOPPED, ARMING, RUN

relay = Pin(15, Pin.OUT, value=0)                  # 1 = energised = machine may run. Use an active-HIGH relay board.
permit = Pin(2, Pin.IN, Pin.PULL_DOWN)             # Pi GPIO17
beat = Pin(3, Pin.IN, Pin.PULL_DOWN)               # Pi GPIO27
ask = Pin(4, Pin.OUT, value=0)                     # Pi GPIO22
button = Pin(14, Pin.IN, Pin.PULL_UP)              # to GND, outside the danger area
led = Pin(25, Pin.OUT, value=0)                    # Pico without W

g = Guard(time.ticks_diff)
wdt = WDT(timeout=200)                             # a hung Pico resets, which drops the relay
old = -1
while True:
    t = time.ticks_us()
    on, want = g.step(t, permit.value(), beat.value(), 1-button.value())
    relay.value(on)
    ask.value(want)
    led.value(1 if g.state == RUN else (t >> 17) & 1 if g.state == ARMING else 0)
    wdt.feed()
    if g.state != old:
        old = g.state
        if old == STOPPED:                         # housekeeping only while stopped
            print('stopped:', g.why)
            gc.collect()
