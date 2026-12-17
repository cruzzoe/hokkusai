# Hokusai weather dashboard

A Pillow renderer for the supplied landscape template at `static/template.png`. The original 1620 × 971 file is left untouched; a working copy is resampled to exactly 800 × 480 before the transparent weather layer is composited. The layout in `config.yaml` is fitted to this template and can be adjusted there.

## Setup and use

Install Python 3.9+ and the rendering dependencies with `python3 -m pip install -r requirements.txt` from the project root. Install timezone data, Noto Serif CJK JP Bold and Noto Serif Bold. On Debian/Raspberry Pi OS, the font packages are generally `fonts-noto-cjk` and `fonts-noto-core`. Set font paths in `config.yaml` if necessary. Paths in the configuration are relative to the configuration file; command-line sample paths are relative to the working directory.

```sh
python3 weather_dashboard/dashboard.py
python3 weather_dashboard/dashboard.py --sample weather_dashboard/sample.json --date 2026-12-15T07:00:00+09:00
```

The output defaults to `weather_dashboard/dashboard.png`. Both it and the successful forecast cache are written using a temporary file in the destination directory followed by an atomic rename. Run periodically (for example from cron or systemd) to refresh. `--sample` never changes the live cache. `--date` is intended for offline previews.

## Data and interpretation

Sunrise and sunset come from the [Open-Meteo daily forecast](https://open-meteo.com/en/docs) for central Setagaya in Asia/Tokyo; missing or outdated times are shown as dashes. Forecasts use [JMA Tokyo forecast JSON](https://www.jma.go.jp/bosai/forecast/data/forecast/130000.json): Tokyo regional area 130010 and Tokyo station 44132. This is the forecast for the Tokyo region and a Tokyo reference station, not a Setagaya-specific measurement. Current temperature comes from JMA AMeDAS station 44132, provided the observation is valid and less than two hours old at retrieval. The large icon and description use the JMA Tokyo regional forecast for today, and are labeled as forecasts: they do not represent a current-condition observation. The temperature is a JMA AMeDAS observation. If the forecast condition code is unavailable, no icon is displayed. For six-hour probabilities, the largest available period is displayed; it is not the probability of rain over the entire day. JMA's weekly daily probability is used when short-range values are unavailable. Values omitted by JMA are shown as dashes. No warning is inferred from a weather code. The footer records successful forecast retrieval time, including on cache fallback, rather than render time. The cached forecast can become stale during prolonged outages.

The bundled JMA weather-code descriptions are based on the [JMA forecast code table](https://github.com/shiromatz/Japan-Meteorological-Agency-Weather-Forecast/blob/main/weatherCodes.json). Mixed-condition icons show the types of weather forecast, while the Japanese description preserves the changes or intervals in the forecast. English descriptions are abbreviated. Unknown codes have no icon and show a dash. The sun, cloud and rain icons are transparent derivatives of the supplied artwork in `static/`; `prepare_icons.py` recreates them. Other artwork is stored in `icons/`; `make_icons.py` recreates the fog icon. The sample JSON uses date-indexed daily data and a retrieval timestamp and is deliberately fixed for repeatable previews.

The background follows today's forecast: sunny and sun-and-cloud forecasts use the Red Fuji template, while other or unknown conditions use the default template. Adjust `condition_backgrounds` in `config.yaml` to change the mapping.

After today's sunset, the main forecast icon shows one of eight approximate lunar phases for the Tokyo calendar date, calculated offline with Astral. This represents lunar phase, not whether the Moon is above the horizon or visible through clouds. The forecast description and four daily forecast icons still show the weather forecast. If today's sunset is unavailable, the main forecast icon remains unchanged; if the phase calculation or artwork is unavailable, the generic moon icon is used.

Forecast dates that are Japanese public holidays carry a vermilion 休日 seal. Holiday dates are fetched from [Japanese Holidays JSON](https://marubox.jp/holidays/) at startup when no recent cache exists, then refreshed after seven days. The next year is fetched when the forecast crosses New Year. If refresh fails, the last cached list remains in use; sample mode only uses holiday dates supplied in the sample file.

## Show on the Inky display

Copy the project (including `static/` and `weather_dashboard/`) to the Raspberry Pi attached to the display. Install the Python dependencies in the Pi's Pimoroni environment with `~/.virtualenvs/pimoroni/bin/python -m pip install -r requirements-pi.txt` from the project root, and install the Japanese and English fonts listed above. Pimoroni's installer also configures the hardware dependencies. Enable I2C and SPI as described in [Pimoroni's guide](https://learn.pimoroni.com/article/getting-started-with-inky-impression).

On the Pi, run:

```sh
./weather_dashboard/run.sh
```

The shell script first runs `dashboard.py`, which saves `dashboard.png`, and only after it succeeds runs `display.py` to load that PNG and refresh the detected Inky display. It chooses `~/.virtualenvs/pimoroni/bin/python` when available, or `python3` otherwise. Set `WEATHER_PYTHON` to select a different interpreter and `WEATHER_CONFIG` for a different config file. Arguments such as `--sample sample.json --date 2026-12-15T07:00:00+09:00` are passed to the renderer. You can also run `python3 weather_dashboard/display.py` to show the existing output without fetching weather again. Stop any slideshow that also controls the screen before running the dashboard, otherwise it may overwrite the image or interfere with a refresh.

## Reliability and tests

Today’s last available JMA forecast high and low are retained in the cache for the same Tokyo calendar day, then discarded when the date changes. A successful later forecast replaces retained values. The update label includes the retrieval date and time, and turns vermilion with a stale label after the configured `stale_after_hours` (default 3).

Temporary network failures are retried twice, with 2- and 4-second delays, before cached data is used. Each request has a 20-second timeout. The Pi runs at boot and at :50 hourly with a lock to prevent concurrent display refreshes. The Pi logrotate configuration in `logrotate.conf` keeps four weekly compressed logs; adjust its paths for other installations.

Run the focused tests with `python3 -m unittest discover -s weather_dashboard/tests -v`.

`weather_data.py` handles fetching and interpreting weather data; `dashboard.py` handles caching, layout and image generation, while `display.py` sends the result to the hardware. Missing icons, unavailable backgrounds or fonts, and text that cannot fit or must shrink below 12 pixels are logged for diagnosis.
