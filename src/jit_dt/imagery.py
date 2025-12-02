# imagery.py
from collections import namedtuple
import numpy as np
import matplotlib as pyplot
import requests
import datetime
import os
import zipfile
import xml.etree.ElementTree as ET
from requests.auth import HTTPBasicAuth
import xarray as xr
# Linux only....
try:
    import pygrib
except ImportError:
    pass
import re
import pyproj
from pathlib import Path
import pandas as pd
import platformdirs

from . import orbits

dateformat = "%Y-%m-%d_%H%M%S"

# Determine data directory
if "JIT_DT_DATA_DIR" in os.environ:
    data_dir = Path(os.environ["JIT_DT_DATA_DIR"])
else:
    data_dir = Path(platformdirs.user_data_dir("jit_dt"))

# Ensure directories exist
(data_dir / "products").mkdir(parents=True, exist_ok=True)
(data_dir / "derived").mkdir(parents=True, exist_ok=True)
(data_dir / "tmp").mkdir(parents=True, exist_ok=True)

image_sources = {
    "goes_west": {
        "url": "https://noaa-goes18.s3.amazonaws.com/",
        "description": "GOES West (18)",
        "product": "ABI-L2-ACMF",
        "lon": -137.2,
    },
    "goes_east": {
        "url": "https://noaa-goes16.s3.amazonaws.com/",
        "description": "GOES East (16)",
        "product": "ABI-L2-ACMF",
        "lon": -75.2,
    },
    "meteosat_zds": {
        "url": "https://api.eumetsat.int/data/download/1.0.0",
        "description": "Meteosat Zero Degree Service (ZDS)",
        "product": "EO:EUM:DAT:MSG:CLM",
        "lon": 0,
    },
    "meteosat_iodc": {
        "url": "https://api.eumetsat.int/data/download/1.0.0",
        "description": "Meteosat Indian Ocean Data Coverage (IODC)",
        "product": "EO:EUM:DAT:MSG:CLM-IODC",
        "lon": 45.5,
    },
    "himawari": {
        "url": "https://noaa-himawari9.s3.amazonaws.com/",
        "description": "Himawari 9",
        "product": "AHI-L2-FLDK-Clouds",
        "lon": 140.7,
    },
}

def download_goes_image(time: datetime, url, product, savefile, causal=True):
    if(time.minute == 0):
        time = time - datetime.timedelta(hours=1)

    year = time.year
    hour = time.hour
    minute = time.minute


    # Calculate day of year
    day_of_year = time.timetuple().tm_yday

    response = requests.get(f"{url}/?prefix={product}/{year}/{day_of_year:03d}/{hour:02d}/", verify=False)
    response.raise_for_status()

    # Parse xml tree
    root = ET.fromstring(response.text)

    # Find the match
    namespace = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
    filenames = [content.find("s3:Key", namespace).text for content in root.findall("s3:Contents", namespace)] 
    # filename = [x for x in filenames if re.search(f"{minute:02d}[0-9]{{3}}\.nc", x)][0]
    filename = filenames[minute//10 if minute > 0 else -1]

    # Download the file
    response = requests.get(f"{url}/{filename}", verify=False)
    response.raise_for_status()  

    # Save the file
    with open(os.path.join(data_dir, f"products/{savefile}.nc"), "wb") as f:
        f.write(response.content)

def download_goes_east_image(time: datetime):
    download_goes_image(time, image_sources["goes_east"]["url"], image_sources["goes_east"]["product"], f"goes_east_{time.strftime(dateformat)}")

def download_goes_west_image(time: datetime):
    download_goes_image(time, image_sources["goes_west"]["url"], image_sources["goes_west"]["product"], f"goes_west_{time.strftime(dateformat)}")

def download_meteosat_zds_image(time: datetime):
    token = get_auth_token_meteosat()
    download_meteosat_image(time=time, url=image_sources["meteosat_zds"]["url"], auth_token=token)

def download_meteosat_iodc_image(time: datetime):
    token = get_auth_token_meteosat()
    download_meteosat_image(time=time, url=image_sources["meteosat_iodc"]["url"], product="iodc", auth_token=token)

def download_himawari_image(time: datetime, url=image_sources["himawari"]["url"], product=image_sources["himawari"]["product"], savefile=None):
    year = time.year
    month = time.month
    day = time.day
    hour = time.hour
    minute = time.minute

    if(savefile is None):
        savefile = f"himawari_{time.strftime(dateformat)}"

    response = requests.get(f"{url}/?prefix={product}/{year}/{month:02d}/{day:02d}/{hour:02d}{minute:02d}", verify=False)
    response.raise_for_status()    

    # Parse xml tree
    root = ET.fromstring(response.text)

    namespace = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
    filenames = [content.find("s3:Key", namespace).text for content in root.findall("s3:Contents", namespace)] 

    filename = [x for x in filenames if "AHI-CMSK" in x][0]

    # Download the file
    response = requests.get(f"{url}/{filename}", verify=False)
    response.raise_for_status()

    # Save the file
    with open(os.path.join(data_dir, f"products/{savefile}.nc"), "wb") as f:
        f.write(response.content)

MeteosatAuthToken = namedtuple("MeteosatAuthToken", ["token", "expires"])

def get_auth_token_meteosat():
    # Get the auth token for the meteosat endpoint
    url = "https://api.eumetsat.int/token"
    
    key = os.getenv("EUMETSAT_KEY")
    secret = os.getenv("EUMETSAT_SECRET")

    if not key or not secret:
        print("Warning: EUMETSAT_KEY or EUMETSAT_SECRET not set. Meteosat downloads will fail.")
        return None

    data = {
        "grant_type": "client_credentials"
    }

    # Make the request
    response = requests.post(url, data=data, auth=HTTPBasicAuth(key, secret), verify=False)

    if(response.status_code == 200):
        json_response =  response.json()
        token = json_response["access_token"]
        expires = datetime.datetime.now() + datetime.timedelta(seconds=json_response["expires_in"])
        return MeteosatAuthToken(token, expires)
    else:
        raise Exception("Failed to get auth token for meteosat")
    
def revoke_auth_token_meteosat(auth_token: MeteosatAuthToken):
    url = "https://api.eumetsat.int/revoke"
    data = {
        "token": auth_token.token
    }

    response = requests.post(url, data=data, verify=False)

    if(response.status_code == 200):
        return True
    else:
        return False
    

def list_meteosat_images(auth_token: MeteosatAuthToken):
    # List the available images from the meteosat endpoint
    # url = 
    pass

def download_meteosat_image(url, auth_token: MeteosatAuthToken, time, product="zds", tmp_folder=os.path.join(data_dir, "tmp"), products_folder=os.path.join(data_dir, "products"), causal=True):
    collection = "EO:EUM:DAT:MSG:CLM"

    if(product=="iodc"):
        collection += "-IODC"

    # Replace with web-safe product name
    collection = collection.replace(":", "%3A")
    year = time.year
    month = time.month
    day = time.day
    hour = time.hour
    minute = time.minute

    # round minute to nearest 15
    time = get_closest_time_slot(time, 15, causal)
    year = time.year
    month = time.month
    day = time.day
    hour = time.hour
    minute = time.minute

    url = image_sources["meteosat_zds"]["url"]

    url += f"/collections/{collection}/dates/{year}/{month:02d}/{day:02d}/times/{hour:02d}/{minute:02d}?access_token={auth_token.token}"
    response = requests.get(url, headers={"Authorization": f"Bearer {auth_token.token}"}, verify=False)
    if(response.status_code != 200):
        raise Exception(f"Failed to download image: {response.status_code}, {response.text}")

    product_filename = os.path.join(tmp_folder, f"meteosat_{product}_{time.strftime(dateformat)}.zip")

    with open(product_filename, "wb") as f:
        f.write(response.content)

    # Unzip and save to data folder...
    with zipfile.ZipFile(product_filename, "r") as z:
        z.extractall(tmp_folder)

    # Now save the product .grb to the data folder...
    file_start = f"MSG{2 if product=='iodc' else 3}-SEVI-MSGCLMK-0100-0100-{year}{month:02d}{day:02d}{hour:02d}{minute:02d}"
    # Search for the grb file
    for root, dirs, files in os.walk(tmp_folder):
        for file in files:
            if file.startswith(file_start) and file.endswith(".grb"):
                os.rename(os.path.join(root, file), os.path.join(products_folder, f"meteosat_{product}_{time.strftime(dateformat)}.grb"))
                break

image_sources = {
    "goes_west": {
        "url": "https://noaa-goes18.s3.amazonaws.com/",
        "description": "GOES West (18)",
        "product": "ABI-L2-ACMF",
        "lon": -137.2,
        "download": download_goes_west_image,
    },
    "goes_east": {
        "url": "https://noaa-goes16.s3.amazonaws.com/",
        "description": "GOES East (16)",
        "product": "ABI-L2-ACMF",
        "lon": -75.2,
        "download": download_goes_east_image,
    },
    "meteosat_zds": {
        "url": "https://api.eumetsat.int/data/download/1.0.0",
        "description": "Meteosat Zero Degree Service (ZDS)",
        "product": "EO:EUM:DAT:MSG:CLM",
        "lon": 0,
        "download": download_meteosat_zds_image,
    },
    "meteosat_iodc": {
        "url": "https://api.eumetsat.int/data/download/1.0.0",
        "description": "Meteosat Indian Ocean Data Coverage (IODC)",
        "product": "EO:EUM:DAT:MSG:CLM-IODC",
        "lon": 45.5,
        "download": download_meteosat_iodc_image,
    },
    "himawari": {
        "url": "https://noaa-himawari9.s3.amazonaws.com/",
        "description": "Himawari 9",
        "product": "AHI-L2-FLDK-Clouds",
        "lon": 140.7,
        "download": download_himawari_image,
    },
}

def get_closest_latlong_sample(data, lats, longs, point):
    lat, lon = point

    lats_1d = lats[:, lats.shape[0]//2]
    longs_1d = longs[longs.shape[1]//2, :]

    lat_idx = np.nanargmin(np.abs(lats_1d - lat))

    long_idx = np.nanargmin(np.abs(longs[lat_idx, :] - lon))

    # import matplotlib.pyplot as plt
    # plt.plot(np.abs(longs[lat_idx, :] - lon))
    # plt.show()

    return data[lat_idx, long_idx]

def extract_latlong_from_meteosat_grib(filename):
    grbs = pygrib.open(filename)
    cloud_mask = grbs[1].values
    lats = grbs[1].latitudes.reshape((3712, 3712))
    lons = grbs[1].longitudes.reshape((3712, 3712))

# def get_global_cloud_map(time: datetime):
#     # Get the global cloud map from the meteosat endpoint
#     auth_token = get_auth_token_meteosat()
#     download_meteosat_image(image_sources["meteosat_zds"]["url"], auth_token, time)

def load_bcm(filename, lazy_load=False):
    # Load the binary cloud mask file
    # Get pure filename
    pure_filename = os.path.basename(filename)
    full_filename = os.path.join(data_dir, "products", filename)
    if(lazy_load and not os.path.exists(full_filename)):
        # Extract the date from the filename
        date = datetime.datetime.strptime("_".join(pure_filename.split(".")[0].split("_")[-2:]), dateformat)
        image_source = "_".join(pure_filename.split("_")[:-2])
        
        # Download the image
        image_sources[image_source]["download"](date)
        # Fall through to loading step

    if(pure_filename.startswith("goes")):
        with xr.open_dataset(full_filename) as ds:
            data = ds['BCM']

            proj_info = ds['goes_imager_projection'].attrs
            h = proj_info['perspective_point_height']
            lon_origin = proj_info['longitude_of_projection_origin']
            sweep_angle_axis = proj_info['sweep_angle_axis']
            # Define the projection
            proj = pyproj.Proj(proj='geos', h=h, lon_0=lon_origin, sweep=sweep_angle_axis)

            # Get x and y coordinate arrays
            x = ds['x'].values * h  # Scaled by perspective_point_height
            y = ds['y'].values * h

        # Create a meshgrid of x, y
        x_mesh, y_mesh = np.meshgrid(x, y)

        # Compute lat/lon from x/y
        lon, lat = proj(x_mesh, y_mesh, inverse=True)

        return data.to_numpy(), lat, lon
    
    elif(pure_filename.startswith("meteosat")):
        with pygrib.open(full_filename) as grbs:
            data = grbs[1].values
            lat = grbs[1].latitudes.reshape((3712, 3712))
            lon = grbs[1].longitudes.reshape((3712, 3712))

        lat[data == 3] = np.nan
        lon[data == 3] = np.nan

        lon[lon > 180] -= 360

        data[data == 3] = np.nan
        data[~np.isnan(data)] = (data[~np.isnan(data)] == 2)

        return data[::-1, ::-1], lat, lon
    
    elif(pure_filename.startswith("himawari")):
        with xr.open_dataset(full_filename) as ds:
            # Load the data
            data = ds['CloudMaskBinary'].values
            lat = ds["Latitude"].values
            lon = ds["Longitude"].values

        return data, lat, lon
    else:
        raise Exception("Unknown file type")
    
def sample_global_bcm(all_data, points):
    center_lons = [x["lon"] for x in image_sources.values()]
    center_lon_sorted = np.sort(center_lons)
    center_lon_cutoffs = (center_lon_sorted + np.roll(center_lon_sorted, 1)) / 2
    center_lon_cutoffs[0] -= 180

    # Create the points
    mask = np.zeros(len(points))
    for i, p in enumerate(points):
        lat, lon = p

        sat_idx = np.searchsorted(center_lon_cutoffs, lon)

        if sat_idx == 0:
            sat_idx = 5

        data, lats, lons = all_data[sat_idx - 1]

        mask[i] = get_closest_latlong_sample(data, lats, lons, p)
    
    return mask

def derive_global_bcm(time, all_data=None, N_lat=1000, N_lon=3000, max_lat=60):
    lat_grid = np.linspace(-max_lat, max_lat, N_lat)
    lon_grid = np.linspace(-180, 180, N_lon)

    lons, lats = np.meshgrid(lon_grid, lat_grid)

    points = np.stack([lats.flatten(), lons.flatten()], axis=1)

    if(all_data is None):
        all_data = [load_bcm(os.path.join(data_dir, f"products/{x}_{time.strftime(dateformat)}.{'grb' if x.startswith('meteosat') else 'nc'}"), lazy_load=True) for x in image_sources.keys()]

    # Sample all points...
    mask = sample_global_bcm(all_data, points).reshape(lats.shape)

    return mask, lats, lons

def load_global_bcm(time, N_lat=1000, N_lon=3000):
    # First check if the derived product exists
    filename = os.path.join(data_dir, f"derived/bcm_{time.strftime(dateformat)}.npz")
    if(os.path.exists(filename)):
        # Load the derived product
        ds = np.load(filename)
        data = ds['BCM']
        lats = ds['Latitude']
        lons = ds['Longitude']

        return data, lats, lons
    else:
        # Load the original products
        data, lats, lons = derive_global_bcm(time, None, N_lat, N_lon)
        # Save the derived product
        np.savez(filename, BCM=data, Latitude=lats, Longitude=lons)
        return data, lats, lons

def get_closest_time_slot(time: datetime.datetime, cadence_minutes: int, causal: bool = True) -> datetime.datetime:
    minute = time.minute
    if causal:
        minute = (minute // cadence_minutes) * cadence_minutes
    else:
        minute = int(round(minute / cadence_minutes)) * cadence_minutes
        
    # Handle overflow if rounding up goes to 60
    if minute == 60:
        minute = 0
        time += datetime.timedelta(hours=1)
        
    return time.replace(minute=minute, second=0, microsecond=0)

def get_data(sat_name, time, causal=True):
    source = image_sources[sat_name]
    
    if "meteosat" in sat_name:
        step = 15
    else:
        step = 10
        
    time = get_closest_time_slot(time, step, causal)
    
    prefix = sat_name
    ext = "nc"
    if "meteosat" in sat_name:
        ext = "grb"
        product = "iodc" if "iodc" in sat_name else "zds"
        filename = f"meteosat_{product}_{time.strftime(dateformat)}.{ext}"
    else:
        filename = f"{sat_name}_{time.strftime(dateformat)}.{ext}"
        
    full_path = os.path.join(data_dir, "products", filename)
    
    # Check if exists
    if not os.path.exists(full_path):
        # Download
        print(f"Downloading {sat_name} for {time}...")
        source["download"](time)
        
    # Load
    return load_bcm(filename)

def get_satellite_name(lon):
    # Replicating logic from sample_global_bcm to find the correct satellite
    center_lons = [x["lon"] for x in image_sources.values()]
    keys = list(image_sources.keys())
    
    # Sort by longitude
    sorted_pairs = sorted(zip(center_lons, keys))
    center_lon_sorted = np.array([x[0] for x in sorted_pairs])
    keys_sorted = [x[1] for x in sorted_pairs]
    
    center_lon_cutoffs = (center_lon_sorted + np.roll(center_lon_sorted, 1)) / 2
    center_lon_cutoffs[0] -= 180

    sat_idx = np.searchsorted(center_lon_cutoffs, lon)
    if sat_idx == 0:
        sat_idx = len(keys)
        
    return keys_sorted[sat_idx - 1]

def sample_lat_longs(points, time, causal=True):
    """
    Sample imagery at specific lat/longs for a given time.
    points: list of (lat, lon) tuples or Nx2 array.
    time: datetime object.
    """
    points = np.array(points)
    results = np.zeros(len(points), dtype=bool)
    
    # Group points by satellite to minimize loading
    points_by_sat = {}
    for i, (lat, lon) in enumerate(points):
        sat_name = get_satellite_name(lon)
        if sat_name not in points_by_sat:
            points_by_sat[sat_name] = []
        points_by_sat[sat_name].append((i, lat, lon))
        
    for sat_name, pts in points_by_sat.items():
        # Load data
        try:
            data, lats, lons = get_data(sat_name, time, causal)
            
            for i, lat, lon in pts:
                val = get_closest_latlong_sample(data, lats, lons, (lat, lon))
                results[i] = val
        except Exception as e:
            print(f"Error sampling {sat_name} at {time}: {e}")
            # Leave as False or handle error?
            
    return results

def sample_orbit_track(orbit, start_time, duration, time_step_seconds=60, causal=True, swath_width=0, cross_track_resolution=1):
    """
    Sample imagery along an orbit track.
    orbit: Keplerian elements (namedtuple from orbits.py)
    start_time: datetime
    duration: timedelta
    time_step_seconds: int
    swath_width: float, full swath angle in degrees (default 0 for nadir only)
    cross_track_resolution: int, number of points across the swath (default 1)
    """
    # Generate time points
    steps = int(duration.total_seconds() / time_step_seconds)
    times = [start_time + datetime.timedelta(seconds=i*time_step_seconds) for i in range(steps)]
    
    all_times = []
    all_lats = []
    all_lons = []
    all_values = []
    all_cross_track_indices = []
    
    # Simple cache: (sat_name, rounded_time) -> data
    cache = {}
    
    for t in times:
        # Get swath points
        if swath_width > 0 and cross_track_resolution > 1:
            swath_points = orbits.get_swath_points(orbit, t, swath_width, cross_track_resolution)
        else:
            # Just nadir
            prop_orbit = orbits.propagate_orbit(orbit, t)
            lat, lon = orbits.kepler2latlong(prop_orbit, t)
            swath_points = [(lat, lon)]
            
        for idx, (lat, lon) in enumerate(swath_points):
            if np.isnan(lat):
                all_times.append(t)
                all_lats.append(np.nan)
                all_lons.append(np.nan)
                all_values.append(np.nan)
                all_cross_track_indices.append(idx)
                continue

            all_times.append(t)
            all_lats.append(lat)
            all_lons.append(lon)
            all_cross_track_indices.append(idx)
            
            sat_name = get_satellite_name(lon)
            
            # Determine rounded time for cache key
            if "meteosat" in sat_name:
                step = 15
            else:
                step = 10
                
            rounded_time = get_closest_time_slot(t, step, causal)
            
            cache_key = (sat_name, rounded_time)
            
            if cache_key not in cache:
                try:
                    cache[cache_key] = get_data(sat_name, t, causal)
                except Exception as e:
                    print(f"Failed to load data for {sat_name} at {t}: {e}")
                    cache[cache_key] = None
                    
            data_tuple = cache[cache_key]
            
            if data_tuple:
                data, grid_lats, grid_lons = data_tuple
                val = get_closest_latlong_sample(data, grid_lats, grid_lons, (lat, lon))
                all_values.append(val)
            else:
                all_values.append(np.nan) 
            
    return pd.DataFrame({
        "time": all_times,
        "cross_track_idx": all_cross_track_indices,
        "lat": all_lats,
        "lon": all_lons,
        "cloud_mask": all_values
    })
