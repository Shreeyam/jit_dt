# jit_dt

A Python package for sampling satellite imagery (GOES, Meteosat, Himawari) at specific lat/long coordinates or along orbit tracks.

## Installation

```bash
pip install .
```

For GRIB file support (Meteosat), you may need `pygrib`:
```bash
pip install .[grib]
```
*Note: `pygrib` can be tricky to install on non-Linux systems.*

## Configuration

To access Meteosat data, you need to set the following environment variables with your EUMETSAT API credentials:

```bash
export EUMETSAT_KEY="your_key"
export EUMETSAT_SECRET="your_secret"
```

### Data Directory

By default, `jit_dt` stores downloaded data in your user data directory (e.g., `~/.local/share/jit_dt` on Linux, `~/Library/Application Support/jit_dt` on macOS).

You can override this location by setting the `JIT_DT_DATA_DIR` environment variable:

```bash
export JIT_DT_DATA_DIR="/path/to/your/data"
```

## Usage

### Sampling Specific Points

```python
from jit_dt import imagery
import datetime

time = datetime.datetime(2023, 10, 1, 12, 0, 0)
points = [(0, 0), (40, -75)] # (Lat, Lon)
results = imagery.sample_lat_longs(points, time)
```

### Sampling Along an Orbit

```python
from jit_dt import imagery, orbits, constants
import datetime
import numpy as np

# Define orbit
a = constants.Constants.R_E + 400
i = np.deg2rad(51.6)
orbit = orbits.circular_orbit(a, i, 0, 0, datetime.datetime.now())

# Sample
df = imagery.sample_orbit_track(orbit, datetime.datetime.now(), datetime.timedelta(minutes=90))
```

## Examples

Check the `examples/` directory for Jupyter notebooks demonstrating usage.
