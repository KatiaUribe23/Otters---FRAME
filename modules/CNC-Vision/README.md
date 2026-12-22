# CNC Watch | Pi 5 bench prototype
 
Start with **START-HERE.md** for the current build and live camera checks. The movie section below also covers the earlier eight-case synthetic baseline. The new home workshop sources are in studio/.

**Simulation only. This project cannot stop or enable a CNC.** It detects a visible change across a stationary pattern, then latches a local simulated stop. It cannot identify an arm or prove an area is empty. Do not rely on it for personnel protection, machine permission, automatic restart, or emergency stopping. Never connect Pi pins to the CNC stop circuit. Keep all existing safeguards in place.

The example uses a 120 × 90 cm open table and one Raspberry Pi Camera Module 3 on a Raspberry Pi 5. The second view in the movie is a visual reference. It supplies no detector input.

## Start with the actual safeguarding problem

An open router can trap or crush people and eject material. An arm already near the cutter may be too close for any stop command to help. Have the machine manufacturer and a qualified machine-safety integrator evaluate an impact-resistant enclosure with interlocked access, including guard locking where needed until hazardous motion ceases. If open access is essential, have them assess whether safety-rated presence sensing, additional fixed guards and containment are suitable. A light curtain cannot contain a broken cutter.

The protective system must function independently of the Pi, including during power loss, boot, camera failure or software failure. Have the integrator validate access from every direction, worst-case total response through cessation of spindle and axis hazards, separation, restart prevention and deliberate reset. A feed hold or a display message does not establish standstill. Do not derive a protective distance from the demo, the camera frame period or these benchmark results.

The file `controller-placeholder.json` records missing details for a future engineering review. No code reads it. There are no control outputs, GPIO, network services, feed holds or automatic resets. The supervisor is a test harness on the same Pi. It cannot detect or act on every freeze, shared power failure or operating-system failure.

## Bench setup

Use a separate mock table. If inspecting equipment, follow the site's energy isolation and lockout procedures with qualified personnel. Never reach into running machinery to test this system. Use an inert paddle or dummy target on the mock-up. Gloved hands in the movie are simulated examples of visual contrast, not PPE guidance.

1. Use a rigid, mechanically secured overhead camera mount and a secondary retention tether. Use strain relief and adequate Pi cooling. Do not rely on glue or tape overhead. Center the camera, pointing down with 120 cm across the long image axis.
2. Use the correct Pi 5 camera cable and 64-bit Raspberry Pi OS with current distribution Picamera2 packages. The standard or wide variant can work if coverage and focus are adequate. Check the high-rate camera view itself, including the highest relevant approach plane. The 120 FPS sensor mode can crop significantly. Use the optics calculator in `CNC-Watch-Demo.html` as a rough estimate only.
3. On the mock table, arrange stationary, matte checker strips on each approach clear of the entire gantry travel. Print `checker.svg` at actual size on A4 as a starting target. The 24 mm squares are illustrative. Aim for about 6–10 pixels across each square in the actual captured view. Examine every edge, corner and approach height. A hand can pass over, around or behind an image strip. If geometry leaves a blind approach, record it as a failed configuration. Do not mask away an access route to suppress a nuisance alarm.
4. Use diffuse, steady lighting from more than one direction. Avoid hard shadows, glare, vibration, flickering lamps and sawdust on the pattern. Check the reference for blur and clipping. A saved reference containing an object may silently treat it as background. Clean, reposition and recalibrate only under isolated bench conditions.

## Install and run

From the extracted project directory on the Pi, using the system Python:

```sh
sudo apt update
sudo apt install -y g++ make python3-picamera2 python3-numpy python3-pil rpicam-apps
rpicam-hello --list-cameras
make
make test
make bench
python3 compare.py
```

Capture a clean empty bench. The default exposure is 1500 µs, gain 2 and manual lens position 0.5 diopters. These are starting settings. Use an unused folder for every new reference.

```sh
python3 monitor.py calibrate bench01 --empty-bench-confirmed --fps 120 --focus 0.5 --exposure-us 1500 --gain 2
```

Open `bench01/zones.html` in a browser, including on another computer if the Pi is headless. Draw non-self-intersecting polygons by clicking vertices in order. Finish each strip independently, export, then put the downloaded `zones.json` in `bench01`. Keep the HTML private because it embeds the camera snapshot. It works offline. No frames are saved during monitoring.

```sh
python3 monitor.py check bench01
```

Inspect `bench01/coverage.png`. Only the shaded pixels participate. The reported contrast-partner percentage tells you how much of the selected pattern can use the shadow filter. Unpaired pixels fall back to brightness differences. Improve lighting, checker size, focus or framing when coverage is poor. This number does not measure the completeness of physical protection.

```sh
python3 monitor.py run bench01
```

Wait for the receiving-frames message. Camera startup and roughly one second of settling are unmonitored. The first qualifying change or detected fault ends the simulation and writes `BENCH-LATCH.json`. Ctrl+C ends a timing trial. The file contains the stop reason and timing percentiles for up to the last 36,000 samples. A single-frame test has no rate estimate. The program exits with code 2 on a simulated trip or fault. If there is a fault or a persistent nuisance trip, inspect the cause before any new test.

```sh
cat bench01/BENCH-LATCH.json
python3 monitor.py ack bench01
```

Acknowledgement archives the simulation log and leaves the monitor off. It cannot reset or restart machinery. Use a new run for each trial. If the requested camera rate is unavailable or produces timing faults, use a new calibration at 100, 90 or 60 FPS and recheck the actual crop. Do not suppress the frame faults.

## How the low-latency path works

- The fastest advertised compatible sensor mode feeds 768 × 432 YUV420 with manual exposure and focus. A Picamera2 request callback maps the luma plane. The fast path avoids a full RGB copy, cloud processing, preview, recording and inference queues.
- C++ visits selected 16 × 8 tiles. The AArch64 path uses NEON for the first comparison. The x86 build uses portable C++. The reference is the median of 21 calibration frames and stays fixed.
- An absolute brightness change of at least 28 levels is a candidate. Each pixel can have a nearby checker partner with at least 75 levels of reference contrast. If the expected brightness order remains and contrast is at least 12, the change is discounted. A tile with 12 remaining changed pixels triggers immediately on that frame. There is no multi-frame vote. Narrow fragments across tiles can be missed. Matching texture or a weak change can preserve the pattern and delay or hide a reach.
- An independent receiver process checks local messages. Missing, reversed or repeated sensor times, frame gaps over 1.6 nominal periods, old samples and a 50 ms receiver timeout after startup can produce simulation faults. Initial startup has a separate 20 s timeout. These are diagnostic parameters, not safety deadlines. Frozen pixels with fresh metadata, an obstructed reference, system stalls or supervisor failure can defeat these checks.
- The timing log separates scan time, frame interval, sensor timestamp to software decision, and sensor timestamp to receiver. It excludes pre-frame waiting, some exposure timing, physical output, CNC response and run-down. A 120 FPS target gives an 8.33 ms nominal spacing. It gives no response-time guarantee.

## Evidence and limits

Twenty automated tests passed on Linux x86-64, including mock camera callbacks, sensor timing, padded rows, four approaches, the fixed reference, shadow rejection, startup faults and a latch check. The Pi camera, AArch64 instructions and CNC have not been hardware-tested.

`compare.py` uses fixed-seed rectangular synthetic changes, four directions, an ideal checker and a stationary reference. The results in `synthetic-results.json` are development tests, not independent real-world accuracy measurements. Each row has 200 trials.

| Input | Brightness trips | Pattern trips |
| --- | ---: | ---: |
| Visible crossing | 200 | 200 |
| Moderate shadow | 200 | 0 |
| Deep shadow | 200 | 102 |
| Small debris | 104 | 67 |
| Change only inside the table | 0 | 0 |

The idealized crossings added zero frames at the median and up to one frame. The separate 3D glove tests added up to two frames. The false alarms from deep shadows and debris are real limitations of this design. There is no claim of zero misses. Test more lighting, motion blur, occlusions, clothing, sustained targets, camera shift, flicker, disconnected sensors and different approach heights with inert targets on a mock-up. Record missed crossings and nuisance events per hour separately, with a second independent observation of target entry.

`example-benchmark.json` and `benchmark-concurrent.json` contain two CPU-only runs with 12,000 precomputed frames per case on an Intel Xeon. The four-strip median was about 0.025 ms. During concurrent video rendering the maximum was about 98 ms. CPU scheduling can dominate the tail. Run `make bench` on the Pi and measure live performance separately. No timing here is a validated worst case.

## Reproduce the visual tests

Open `CNC-Watch-Demo.html` directly. Use `make demo` to regenerate the simple interactive traces. The separate two-view movie uses a 3D software rasterizer, 240 simulated input frames per scene at 120 Hz and 60 FPS playback. The synthetic angles are orthographic. The overhead view is cropped for display. The angled camera does not affect the detector. The renderer continues motion to show the full crossing after a latch. It does not model braking. Each scene starts a new test. The blind-spot example intentionally excludes a covered section to illustrate a failed layout.

Optional on a Linux workstation with FFmpeg, Pillow, NumPy, DejaVu Sans and a C++17 compiler:

```sh
make
g++ -O3 -std=c++17 -march=native -fPIC -shared video/scene.cpp -o video/scene.so
python3 video/movie.py scan
python3 video/movie.py
```

The movie is written one directory above the project. `video/traces.json` lists the raw and pattern first hits per scene as zero-based frame and tile x/y, or null for no hit.

## Technical references

- [HSE CNC router and machining centre hazards and guarding](https://www.hse.gov.uk/pubns/wis22.pdf)
- [ISO 13855:2024 on safeguard positioning](https://www.iso.org/standard/80590.html)
- [Raspberry Pi camera software and high frame rates](https://www.raspberrypi.com/documentation/accessories/camera-software.html)
- [Picamera2 manual](https://datasheets.raspberrypi.com/camera/picamera2-manual.pdf)
- [Camera Module 3 lens fields of view](https://www.raspberrypi.com/news/new-autofocus-camera-modules/) and [example high-rate crop](https://forums.raspberrypi.com/viewtopic.php?t=352073)

These are technical references. The machine manufacturer and local qualified professionals must determine the applicable requirements.
