# Local GIF Maker

A Windows desktop app that converts ordered JPEG (`.jpg`, `.jpeg`), BMP, and PNG images into a looping GIF or a silent H.264 MP4. Images stay on your machine, and exports work offline after setup.

## Set up and launch

Install Python 3.14 for Windows with Tcl/Tk enabled (the default in the standard Windows installer). From PowerShell in this folder:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

After setup, double-click [Launch GIF Maker.cmd](./Launch%20GIF%20Maker.cmd) in File Explorer, or run `.\.venv\Scripts\python.exe app.py` from PowerShell.

The app uses [Pillow](https://github.com/python-pillow/Pillow) for images and GIFs and the FFmpeg binary provided by [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) for MP4. No separate FFmpeg install is needed on supported Windows architectures.

## Make an animation

1. Select **Add images**. Each batch is added in filename order. Use **Move up** and **Move down** to change playback order.
2. Select **GIF** or **MP4**. Set **Speed** in images per second or enter the **Total duration** in seconds. Each image gets an equal share of the duration, subject to GIF's 0.01-second timing increments.
3. Optionally enter **Max size** in MB (1 MB = 1,000,000 bytes). Select **Export** and choose a destination.

The first image sets the canvas aspect ratio. Other images are fitted without cropping and padded with black as needed. PNG transparency is composited onto black in the preview and both export formats. The canvas starts at up to 1920 pixels on its longest side. To meet a cap, the app tries lower quality and smaller dimensions without dropping images or shortening the animation. If no attempt fits, it reports the smallest attempt and leaves any existing destination file intact.

GIF supports up to 50 images per second and 655.35 seconds total (to keep identical images that merge within GIF's delay limit). MP4 supports up to 60 images per second and 1 hour total.

## Run the tests

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```
