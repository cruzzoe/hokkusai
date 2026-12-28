# Hokkusai

This project has two ways to use a Pimoroni Inky display. Run only one at a time because both write to the same screen.

- **[Tokyo weather dashboard](weather_dashboard/README.md)** renders an 800 × 480 bilingual forecast with Hokusai backgrounds. Start with the offline preview, then follow the Pi setup and scheduling instructions. For an unexpected footer, see [Diagnose STALE](weather_dashboard/README.md#diagnose-stale).
- **Artwork slideshow** cycles through local images in filename order, padding each to the detected display resolution with white borders. It waits 30 seconds between images.

## Run the tests

From the repository root, use a development environment with the [dashboard fonts](weather_dashboard/README.md#offline-preview) installed.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Pass `weather_dashboard/tests`, `watchdog` or `deployment` to pytest to run one suite. Hardware and network calls are mocked. The scheduler test skips when the Linux `flock` command is unavailable. The Pi runtime does not require pytest.

## Deploy the dashboard

Use Python 3.9+ and Git locally. The Pi needs Python 3.12+ for safe tar extraction and the [Pimoroni environment](weather_dashboard/README.md#show-on-the-inky-display) at `~/.virtualenvs/pimoroni`. Both upload scripts require a verified SSH host key. Set `HOKKUSAI_HOST` or pass a destination to override `cruz@einky.local`.

From the repository root, run the check first. For this installation the verified SSH key was originally saved under 192.168.50.89. The alias below only selects that key. SSH connects to einky.local.

```sh
python3 deploy.py --host-key-alias 192.168.50.89
python3 deploy.py --host-key-alias 192.168.50.89 --apply
```

If using an SSH alias with its own verified key, use `python3 deploy.py my-pi` and `python3 deploy.py my-pi --apply`. The script packages committed dashboard files from HEAD. It stops for pending changes to those inputs. Both modes render a temporary sample on the Pi and verify the 800 × 480 PNG. The evening sample intentionally shows STALE. Neither mode drives the display.

Apply uses the existing cron lock at `/tmp/hokkusai-weather.lock`, skips unchanged files and records the revision in `~/hokkusai-weather/weather_dashboard/REVISION`. The next scheduled refresh picks up the update. Existing config, caches, logs and output stay in place. Manage Pi config changes separately. No packages, cron jobs or watchdog settings are changed.

Replaced files are saved under `~/.hokkusai-backups/release-*` with a list of new files. A caught installation error restores changed files. Power loss can interrupt this process. Keep the printed backup path for manual recovery and periodically review backup disk usage. Run installer tests with `python3 -m pytest deployment`.

## Run the slideshow

Follow the [Pi setup](weather_dashboard/README.md#show-on-the-inky-display) for hardware and Python dependencies. Pause scheduled dashboard jobs before starting the slideshow. From the repository root on the Pi, run the following after placing images directly in `~/hokkusai/` (JPEG, PNG, BMP or WebP).

```sh
mkdir -p ~/hokkusai
~/.virtualenvs/pimoroni/bin/python slideshow.py
```

The optional [systemd unit](hokkusai-slideshow.service) expects user `cruz` and the script at `/home/cruz/hokkusai/slideshow.py`. Adjust the account and paths before installing it. Keep the dashboard checkout separate from the slideshow image directory so template PNGs stay out of the rotation.

## Artwork

`download_hokusai.py` downloads originals from Wikimedia Commons. The separate `upload_hokusai.sh` script uses ImageMagick 7 (`magick`) to fit `gpt_images/*.png` onto 800 × 480 white canvases and upload JPEGs to the remote slideshow directory. It leaves other remote images in place. Pass an SSH alias as the first argument or set `HOKKUSAI_HOST`. The default is `cruz@einky.local`. Dashboard deployment requires the project files and artwork described in the dashboard guide.

See the [Wi-Fi watchdog guide](watchdog/README.md) for optional connectivity monitoring and recovery on the display Pi.
