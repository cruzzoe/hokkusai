# Hokusai weather dashboard

Render a bilingual Tokyo forecast as an 800 × 480 PNG. Only the display step needs Raspberry Pi hardware. Run commands from the repository root unless indicated otherwise.

## Offline preview

Use Python 3.9+ with timezone data and Japanese and English fonts. On Raspberry Pi OS, install `fonts-noto-cjk`, `fonts-noto-core` and `tzdata`. Check the font candidates in [config.yaml](config.yaml) if rendering fails.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python weather_dashboard/dashboard.py --sample weather_dashboard/sample.json --date 2026-12-15T07:00:00+09:00
python -m pytest weather_dashboard/tests -v
```

Open `weather_dashboard/dashboard.png`. The sample fixes retrieval at 07:00 JST. Change the preview time to 10:00 to see the three-hour stale threshold or 17:00 to see the moon after sunset. Keep the same date.

**Sample runs overwrite the configured PNG** and leave both live caches untouched. Using `run.sh` also updates the physical screen. For a separate preview, copy the YAML alongside the original, change `output` to `sample-preview.png` and pass `--config weather_dashboard/preview.yaml` to the renderer. Configuration paths resolve relative to the YAML file. Sample paths resolve from the working directory.

## Live rendering

Run `python weather_dashboard/dashboard.py` to fetch live data and save the PNG locally. Omit `--date` for normal operation. It overrides the render clock and by itself still allows live requests and cache writes. Times without an offset are interpreted in Tokyo time.

## Code layout

Keep the Python modules together when copying the dashboard to the Pi.
The command-line entry point remains `dashboard.py`.

| Module | Responsibility |
| --- | --- |
| `dashboard.py` | Choose live, cached or sample data and coordinate rendering |
| `dashboard_config.py` | Load YAML and resolve paths for the renderer and display |
| `forecast_cache.py` | Read and validate cached forecasts and write files atomically |
| `freshness.py` | Calculate the forecast age and status for logging and the footer |
| `weather_data.py` | Fetch and interpret JMA data and calculate solar times |
| `renderer.py` | Compose backgrounds, weather icons, forecast columns and footer |
| `typography.py` | Select fonts, fit text and align labels |
| `moon_phase.py`, `holidays.py` | Calculate lunar artwork and retrieve holiday dates |
| `display.py` | Validate the PNG and refresh the Inky display |

## Data and interpretation

| Display | Source and interpretation |
| --- | --- |
| Forecast | [JMA Tokyo JSON](https://www.jma.go.jp/bosai/forecast/data/forecast/130000.json), regional area 130010 and reference station 44132. The main weather icon and description describe today’s forecast. |
| Current temperature | JMA AMeDAS station 44132 in Tokyo. The renderer hides observations aged two hours or more and future timestamps. |
| Daily high and low | Each of the five days uses the highest and lowest of 24 hourly Setagaya model temperatures (00:00 through 23:00 JST), including past hours today. These are model estimates. Incomplete days fall back to JMA values, with inverted pairs shown as dashes. |
| Rain | Largest available six-hour probability, falling back to JMA’s weekly daily probability. |
| Sunrise and sunset | Astral calculates both locally for central Setagaya (35.6466° N, 139.6532° E) using the Tokyo render date, even on forecast cache fallback. Sample previews use the times in the sample file. |

The bundled JMA weather-code descriptions are based on the [JMA forecast code table](https://github.com/shiromatz/Japan-Meteorological-Agency-Weather-Forecast/blob/main/weatherCodes.json). Mixed-condition icons show the types of weather forecast, while the Japanese description preserves the changes or intervals in the forecast. English descriptions are abbreviated. Unknown codes have no icon and show a dash. Use the bundled [icons](icons/) for weather and moon artwork. The renderer composites the layout defined in `config.yaml` over a resized copy of the background.

Today's JMA description selects the Wave when it includes rain (雨), including mixed forecasts. Sunny days use Red Fuji. Cloudy and partly cloudy days use Pine Fuji, which also covers snow, fog and missing forecasts. The moon replaces only the icon after sunset. The `background_layouts` section in `config.yaml` adjusts the forecast and footer positions for the artwork actually loaded.

After today's sunset, the main forecast icon shows one of eight approximate lunar phases for the Tokyo calendar date, calculated offline with Astral. This represents lunar phase, not whether the Moon is above the horizon or visible through clouds. The forecast description and four daily forecast icons still show the weather forecast. If today's sunset is unavailable, the main forecast icon remains unchanged; if the phase calculation or artwork is unavailable, the generic moon icon is used.

Forecast dates that are Japanese public holidays carry a vermilion 休日 seal. Holiday dates are fetched from [Japanese Holidays JSON](https://marubox.jp/holidays/) at startup when no recent cache exists, then refreshed after seven days. The next year is fetched when the forecast crosses New Year. If refresh fails, the last cached list remains in use; sample mode only uses holiday dates supplied in the sample file.

## Show on the Inky display

Copy the project (including `static/` and `weather_dashboard/`) to the Raspberry Pi attached to the display. Install the Python dependencies in the Pi's Pimoroni environment with `~/.virtualenvs/pimoroni/bin/python -m pip install -r requirements-pi.txt` from the project root, and install the Japanese and English fonts listed above. Pimoroni's installer also configures the hardware dependencies. Enable I2C and SPI as described in [Pimoroni's guide](https://learn.pimoroni.com/article/getting-started-with-inky-impression).

On the Pi, run:

```sh
./weather_dashboard/run.sh
```

The shell script first runs `dashboard.py`, which saves `dashboard.png`, and only after it succeeds runs `display.py` to load that PNG and refresh the detected Inky display. It chooses `~/.virtualenvs/pimoroni/bin/python` when available, or `python3` otherwise. Set `WEATHER_PYTHON` to select a different interpreter and `WEATHER_CONFIG` for a different config file. Arguments such as `--sample weather_dashboard/sample.json --date 2026-12-15T07:00:00+09:00` are passed to the renderer. You can also run `python3 weather_dashboard/display.py` to show the existing output without fetching weather again. Stop any slideshow that also controls the screen before running the dashboard, otherwise it may overwrite the image or interfere with a refresh.

See the [deployment guide](../README.md#deploy-the-dashboard) for tested updates. Keep the cron lock path in sync with the installer.

## Schedule refreshes

Check `crontab -l` first to avoid duplicate jobs. The following example assumes the checkout is at `~/hokkusai-weather` and uses Linux `flock` to skip overlapping runs. The wrapper itself has no lock or scheduler.

```cron
@reboot flock -n /tmp/hokkusai-weather.lock "$HOME/hokkusai-weather/weather_dashboard/run.sh" >> "$HOME/hokkusai-weather/weather_dashboard/cron.log" 2>&1
50 * * * * flock -n /tmp/hokkusai-weather.lock "$HOME/hokkusai-weather/weather_dashboard/run.sh" >> "$HOME/hokkusai-weather/weather_dashboard/cron.log" 2>&1
```

Adjust the absolute path and account in [logrotate.conf](logrotate.conf) before installing it under `/etc/logrotate.d/`. It keeps four weekly compressed rotations.

## Diagnose STALE

The footer shows the forecast’s retrieval time in JST. With the default settings, a forecast retrieved at 07:00 is marked stale starting at 10:00. A future timestamp also triggers the warning. A missing or invalid timestamp produces `STALE —`. The screen keeps its last image between refreshes.

On the display Pi, inspect the existing evidence before triggering another run. Adjust the checkout path to match the scheduled command.

```sh
cd ~/hokkusai-weather/weather_dashboard
date
timedatectl status
crontab -l
tail -n 120 cron.log
python3 -c 'import json; d=json.load(open("weather-cache.json")); print(d.get("retrieved_at"), d.get("observation_at"))'
grep -nE 'now = datetime.now|image = render' dashboard.py
```

- **Old timestamp** — Look for `JMA refresh failed`. A fetch, validation or cache write failure can cause reuse of the previous forecast. Without a usable cache the renderer exits and the wrapper skips the display step. Weather requests use a 20-second timeout and retry transient failures, HTTP 429 and server errors after 2 and 4 seconds.
- **Recent or future timestamp** — Check clock synchronization and the deployed code. Commit `8ef8302` added a fresh clock reading immediately before rendering when no date override is supplied. Earlier versions could compare a new retrieval against the earlier job start time and mark fresh data stale. Check for a scheduled `--date` override too.
- **Missing temperature, solar times or holidays** — These have separate failure warnings. They can be missing even when the forecast is fresh.
- **Screen differs from the PNG** — Look for `Displaying` and `Display refresh complete.` Check for a competing slideshow, a skipped job or a display error. The display script requires an 800 × 480 PNG and a matching detected display.

The forecast cache and PNG are each replaced atomically. A newer cache alone cannot confirm that the display refreshed. Check rotated logs if the relevant run has already rolled out of `cron.log`.

## Reading rainfall intensity

The percentage still comes from JMA's regional forecast. For forecasts that mention rain, the strokes under the cloud show the highest predicted hourly rain amount near Setagaya. Three short strokes mean light (under 2.5 mm), six mean moderate (2.5 to under 10 mm), and ten mean heavy (10 mm or more). These are display categories. The daily peak can hide shorter bursts.

The [Open-Meteo JMA endpoint](https://open-meteo.com/en/docs/jma-api) supplies the hourly amounts. Today's peak includes the current hour and excludes completed hours. Future days use the full Tokyo calendar day. The midnight reading belongs to the previous hour. Longer-range hourly estimates can be interpolated. The moon still replaces today's weather icon after sunset.

The optional request has a six-second socket timeout. On failure the renderer uses a shared hourly rain and temperature cache less than six hours old and recalculates the remaining peak. Zero or unavailable local rainfall leaves the original JMA icon intact. Remove `rain_cache` from the configuration to disable both hourly features. Offline samples can supply a `rain_peaks` mapping from ISO dates to peak millimetres per hour.

The English forecast line uses the same peak bands for rain, sun with rain and cloud with rain. JMA thunder, mixed snow and explicit heavy rain descriptions take priority. Japanese wording remains unchanged.
