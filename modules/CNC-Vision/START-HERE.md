> **New: `handstop/`** detects a hand without a checkerboard, ignores chips, and can open a stop relay through an independent Pico. Start with [handstop/README.md](handstop/README.md). Everything below is the earlier checker-strip prototype, which has no machine output. Its rule against wiring Pi pins to the CNC still holds: only the relay contact connects.

# CNC Vision • Raspberry Pi 5 + Camera Module 3

**This is a bench prototype. It has no CNC connection. It cannot protect people or verify standstill.** Retain independent, validated guarding. Use a separate inert 120 × 90 cm mock-up, with no energized cutting or motion hardware. Test with a paddle, never an arm. Read README.md before mounting or testing.

The overhead camera is the only input. The room camera is for the movie. All machine details remain placeholders in controller-placeholder.json. The program watches fixed checker strips for lost contrast. It cannot distinguish hands from objects, detect every reach, or see behind the extraction hose. It cannot detect a reach entirely inside the border. The exact same source runs the recorded-frame tests and the live camera scan. The simulated 30 FPS replay does not validate 120 FPS camera operation.

## 1. Build on 64-bit Raspberry Pi OS

Run from the extracted CNC-Vision directory using the system Python. No Python package downloads, GPU, Blender, or cloud services are needed for live monitoring. The optional studio directory can be ignored.

```sh
sudo apt update
sudo apt install -y g++ make python3-picamera2 python3-numpy python3-pil rpicam-apps
rpicam-hello --list-cameras
make verify
make bench
python3 stress.py
```

Check that the camera list shows the IMX708 and a high frame rate sensor mode. The build uses NEON on 64-bit Arm. The included x86 software tests were run with the portable C++ implementation. Running make verify on the Pi compares the native output with all 390 stored results and runs 20 tests. If any differ, stop and diagnose the mismatch.

## 2. Calibrate a separate, empty mock table

Mechanically secure the mount with independent retention. Do not use adhesive alone. Mount the lens directly overhead. Orient 120 cm horizontally and 90 cm vertically. The actual high-speed crop and the highest approach plane must both be checked. Use steady diffuse light and matte checker strips. See README.md for the printable 24 mm pattern. The movie shows a hose blocking part of the rear strip. That is a blind route, not a layout to copy. Reposition obstructing items on the mock-up. If coverage is incomplete, the layout fails.

```sh
python3 monitor.py calibrate bench01 --empty-bench-confirmed --fps 120
```

Open bench01/zones.html and draw the stationary checker strips. Export zones.json into bench01. The editor can be opened offline on another device. Never use the movie polygons as real calibration. Camera motion or focus changes require fresh calibration with a new directory.

```sh
python3 monitor.py check bench01
python3 bench.py bench01 --map-only
```

Inspect coverage.png and strip-map.png in that folder. Confirm every strip number and check for gaps. Verify lighting and focus across each whole strip. A high paired fraction only measures local contrast availability.

## 3. Check the actual camera

```sh
python3 bench.py bench01 --seconds 60
python3 bench.py bench01 --strip 1 --seconds 10
```

The first test looks for unwanted trips on an empty scene. For the second, start empty. Wait for NOW and cross strip 1 with an inert paddle. Repeat with each number in strip-map.png, covering corners, high and low passes, different speeds, dark and light targets, and each lighting condition. Also test with simulated chips, normal shadows and a covered lens. A change in the target strip is only a software response. Use independent observation to check that it coincides with the intended crossing. Treat missed targets, early hits, timing faults or unexplained alarms as failed trials. Never suppress a fault to operate machinery.

Each run saves a timestamped trial JSON with the outcome and, when available, camera metadata, frame intervals, callback timing and effective FPS. The hardware diagnostic checks timing after warm-up and flags a measured average below 95% of the requested FPS. Its receiver timestamp is the end of the local callback measurement. The separate monitor command also measures interprocess delivery. Neither measure is a physical stopping time. A camera library or driver failure may produce only a fault record. Keep the JSON for troubleshooting.

## 4. Observe the latched simulation

```sh
python3 monitor.py run bench01
```

The first detected event, camera fault or operator exit ends the trial. Review bench01/BENCH-LATCH.json. Manually archive that record with `python3 monitor.py ack bench01` only after inspection. This leaves the software stopped. The diagnostic script never acknowledges a latch or controls a machine.

## What has been verified

On x86 Linux the 20 tests passed and all 390 rendered luma frames matched on a clean rebuild. Three reach scenarios tripped. A board passing outside did not. An offcut landing on a strip tripped too. These are modeled cases with a fixed, noise-reduced room render and procedural foreground animation. The stress test produced 30 trips out of 30 with a one-pixel horizontal reference displacement. It adds noise independently to simulated frames. It does not model all camera artifacts. The Pi, physical scene, end-to-end latency and machine remain unverified.
