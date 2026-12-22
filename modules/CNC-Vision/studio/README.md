# Optional movie sources

These files are independent of camera operation. The supplied Blender scripts construct a 3D home workshop and CNC, then render static camera views in Cycles. The C++ rasterizer draws animated 3D hands, sleeves, stock and approximate shadows. The movie program calls the same detector as the Pi, before cropping the overhead picture and adding labels. It uses simulated 30 FPS time. The spindle stays stationary. The overlay reports the first qualifying tile, even when the target leaves.

To rerender using the included camera backgrounds, use Linux with DejaVu Sans, Pillow, NumPy, FFmpeg and g++ installed. Build the detector in the parent directory first. From this directory run the commands below. Rendered-replay is a new copy of the luma test data.

```sh
g++ -Ofast -march=native -std=c++17 -shared -fPIC motion.cpp -o motion.so
python3 movie.py scan
python3 movie.py
```

For the optional room rebuild, run the following first, in a separate copy of this directory. Blender 4.3.2 was used. Rendering variations are expected. The luma tests in the parent directory always use the archived reference.

```sh
blender -b -t 8 -P refine.py
ffmpeg -i main.png -vf 'nlmeans=s=5:p=5:r=9' -pix_fmt rgb24 -frames:v 1 -y room.png
ffmpeg -i overhead.png -vf 'nlmeans=s=4:p=5:r=9' -pix_fmt rgb24 -frames:v 1 -y table.png
```
