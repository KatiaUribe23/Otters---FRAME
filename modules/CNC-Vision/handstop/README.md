# HandStop: ceiling camera that stops the CNC when a hand comes in

Pi 5 + Camera Module 3, looking straight down. No printed pattern. Chips (rebaba) are ignored.

> **This is an extra layer, not a certified safety device.** One camera and one Pi can miss a hand. Keep the E-stop, guards and lockout. Never reach in because "the camera will catch it". It cannot make a coasting spindle stop faster.

## How it decides

1. You trace an outer line around the machine. The program watches an 80 mm border just inside it.
2. It learns what the bare border looks like, in brightness and colour.
3. Changes that are not solid and finger-wide are dropped. That removes chips, in the air or landed.
4. It stops when something solid comes in **from the outer line** and gets 25 mm deep, or when any large object appears in the border.
5. Settled chips and slow light changes are learned. Anything touching the outer line is never learned.
6. It also stops on a covered lens, light change, frozen or late picture, missing frames, software error, or if the Pi hangs.

A stop is latched. You press a button to arm again, and it refuses if something is in the border.

## Parts to add

- Raspberry Pi Pico (the independent watchdog)
- One relay board: 3.3 V logic, **active HIGH**, contact rated for your controller input
- One normally-open push button, mounted where you can see the whole machine but not reach it
- One steady DC LED light **right beside the lens**, so shadows hide behind the hand
- Camera Module 3 **Wide** for a 120 x 90 cm table under a normal ceiling. At 120 FPS the picture is about 1.65 x the height with the wide lens and 0.87 x with the standard lens (estimate, `snap` shows the truth)

## Wiring

| From | To |
|---|---|
| Pi GPIO17 (pin 11) | Pico GP2, "clear" |
| Pi GPIO27 (pin 13) | Pico GP3, heartbeat |
| Pi GPIO22 (pin 15) | Pico GP4, arm request |
| Pi GND | Pico GND |
| Pico GP15 | relay board IN |
| Pico GP14 | push button, other side to GND |
| Relay COM and NO | in series with the controller's stop input, so an **open** contact means stop |

Power the Pico from its own USB supply. No Pi or Pico pin touches the CNC directly, only the relay contact does.

**Choosing the stop input**
- It must stop the axes *and* the spindle. A plain feed hold often leaves the spindle turning.
- Grbl: use the safety-door input (`ENABLE_SAFETY_DOOR_INPUT_PIN`, off by default in config.h) and invert the pin so that open = stop.
- VFD spindle: also route the stop to a VFD stop/fault input. A braking resistor is usually the largest gain in stopping time.
- Add the contact in series. Never remove or bypass the existing E-stop.
- Closing the relay again must not restart motion by itself. Test this. If it does, use another input.
- Do the wiring with the machine unplugged. If you are unsure about the E-stop circuit, have an electrician or the maker do it.

## Install

```sh
sudo apt install -y g++ make python3-picamera2 python3-numpy python3-pil python3-lgpio
cd handstop && make && make test
```

Copy `pico/guard.py` and `pico/main.py` to the Pico (MicroPython, with Thonny).

## Set up (machine off, border clean)

```sh
python3 handstop.py snap shop1        # then open shop1/mark.html, trace the line, save zone.json into shop1
python3 handstop.py sweep shop1       # jog every axis to full travel with the hose attached
python3 handstop.py check shop1       # look at shop1/coverage.png
python3 handstop.py run shop1         # bench mode, drives nothing. Enter arms
```

- `sweep` finds places where the gantry, cable or hose crosses the border. In the simulation a loose hose caused a false stop every pass. Reroute it or mark that part blind.
- `check` tries fingers and hands in ten colours around your real picture. Red or amber means that colour looks like your table. Fix with a **plain matte strip of blue tape or paint**, then `snap` again.
- A blind part is an open door. Put a fixed guard there.

**With the machine unplugged**, reach in at every side, corner, height and speed, with bare hands, sleeves and any gloves in the shop. 30 tries per side. Any miss means the setup is not finished.

## Measure, then connect

1. Machine disconnected: run `pico/latency_test.py` with `--output pico`. It times light to relay contact.
2. Film the CNC with a phone at 240 FPS: relay opens to axes stopped, and to spindle stopped, at full speed.
3. `python3 handstop.py distance --detect-ms 60 --axis-stop-ms 150 --spindle-stop-ms 4000`
   With those example numbers the line must be about 0.53 m from the cutter for the axes, and over 6 m for the spindle. That is why a slow-stopping spindle needs an enclosure or a brake, whatever the sensor.
4. Only then: `sudo python3 handstop.py run shop1 --output pico`, press the button.

Every stop saves a picture in `shop1/stops/`. Test one stop at the start of each shift.

## Simulated results (final code)

| Test | Result |
|---|---|
| Hand reaches in **while the CNC cuts**, bare table | 80 of 80 stopped, plus 20 of 20 in the full chain |
| Same, plain blue tape | 80 of 80, plus 20 of 20 in the full chain |
| Fingertip crossing to relay open | median 50 ms; worst 158 ms (bare), 117 ms (tape) |
| Fingertip past the line when the relay opened | median 51 / 58 mm; worst 209 mm (bare), 79 mm (tape) |
| Cutting with nobody there, no dust extraction, 150 chips/s | 0 false stops in 4 min bare, 2 in 4 min on tape |
| Pi crash while cutting | relay open in 47 ms |
| Six surfaces, machine still | 223 of 240 stopped; bare skin 134 of 134 |
| `check` on the simulated table | bare: 46 of 73 watched spots miss a hand of at least one test colour in the first 45 mm. Blue tape: none |

- All 17 misses were gloves matching the surface: leather on plywood, black on black rubber, grey on aluminium.
- `check` is stricter than the reach tests, which let the hand go up to 150 mm in. Trust `check`: a bare table can react late to light skin.
- Delays assume 12 ms from picture to Pi and 8 ms for the relay. **Nothing here has run on a real Pi, camera or CNC.** Reproduce with `make sim` and `python3 sim_system.py` (needs python3-opencv, slow on a Pi).

## If it stops too often

Look at the saved picture first. Usual causes: hose or cable in the border, chip piles (add extraction, brush, re-arm), hard shadows (move the light beside the lens), shaking mount. Do not loosen the detection settings to hide a cause.
