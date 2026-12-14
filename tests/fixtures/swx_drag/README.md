# Fixtures for tests/test_swx_drag.py

The sources' own files, read on 11 Dec 2026 (UTC), unchanged.

- `45-day-forecast.txt`: NOAA Space Weather Prediction Center, 45 Day AP and F10.7cm Flux Forecast, issued
  2026 Dec 11 0000 UTC (https://services.swpc.noaa.gov/text/45-day-forecast.txt). US Government work.
- `fluxtable_tail.txt`: the last 12,000 bytes of "10.7 cm solar radio flux, daily flux values", Solar Radio Monitoring
  Program, National Research Council Canada and Natural Resources Canada. A copy of part of the version available at
  https://www.spaceweather.gc.ca/solar_flux_data/daily_flux_values/fluxtable.txt, reproduced for non-commercial use
  under the Government of Canada's terms (https://www.canada.ca/en/transparency/terms.html). It starts mid-line, as a
  byte-range request does.
- `lasp_filtered.csv`: LASP Filtered DRAO F10.7 from 1 Nov 2026 (https://lasp.colorado.edu/lisird/data/lasp_filtered_drao_f107),
  CC BY 4.0. The results rely on data collected by the Solar Radio Monitoring Program
  (https://www.spaceweather.gc.ca/forecast-prevision/solar-solaire/solarflux/sx-en.php) with additional processing
  described in Kuester et al. 2026 (https://doi.org/10.1029/2025EA004854).
