# Hokkusai

This project has two ways to use a Pimoroni Inky display. Run only one at a time because both write to the same screen.

- **[Tokyo weather dashboard](weather_dashboard/README.md)** renders an 800 × 480 bilingual forecast with Hokusai backgrounds. Start with the offline preview, then follow the Pi setup and scheduling instructions. For an unexpected footer, see [Diagnose STALE](weather_dashboard/README.md#diagnose-stale).
- **Artwork slideshow** cycles through local images in filename order, padding each to the detected display resolution with white borders. It waits 30 seconds between images.

## Run the slideshow

Follow the [Pi setup](weather_dashboard/README.md#show-on-the-inky-display) for hardware and Python dependencies. Pause scheduled dashboard jobs before starting the slideshow. From the repository root on the Pi, run the following after placing images directly in `~/hokkusai/` (JPEG, PNG, BMP or WebP).

```sh
mkdir -p ~/hokkusai
~/.virtualenvs/pimoroni/bin/python slideshow.py
```

The optional [systemd unit](hokkusai-slideshow.service) expects user `cruz` and the script at `/home/cruz/hokkusai/slideshow.py`. Adjust the account and paths before installing it. Keep the dashboard checkout separate from the slideshow image directory so template PNGs stay out of the rotation.

## Artwork

`download_hokusai.py` downloads originals from Wikimedia Commons. The separate `upload_hokusai.sh` script copies existing `resized_600x400/*.jpg` files to the remote slideshow directory. Check its hard-coded SSH destination before use. Dashboard deployment requires the project files and artwork described in the dashboard guide.
