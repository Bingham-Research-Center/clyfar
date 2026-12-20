import datetime
import os
import multiprocessing as mp
import tempfile
import logging
from pathlib import Path

import numpy as np
import pandas as pd
from cartopy import crs as ccrs
import xarray as xr
from herbie import Herbie
import fasteners

from nwp.datafile import DataFile
from nwp.fetch import fetch_field
from utils.download_utils import retry_download_backoff

logger = logging.getLogger(__name__)

# GRIB2 files always start with these 4 bytes
_GRIB_MAGIC = b'GRIB'
# Minimum valid GRIB file size (bytes) - subset files are typically 100KB+
_MIN_GRIB_SIZE = 1000


def remove_grib_after_read(requested):
    """A research run can retain downloaded subsets in its own Herbie cache."""
    return requested and os.getenv("CLYFAR_KEEP_GRIB") != "1"


def _default_herbie_cache_dir() -> Path:
    configured = os.environ.get("CLYFAR_HERBIE_CACHE")
    if configured:
        return Path(configured).expanduser()

    user = os.environ.get("USER")
    if user:
        scratch_user = Path("/scratch/general/vast") / user
        if scratch_user.exists():
            return scratch_user / "clyfar" / "herbie_cache"

    return Path(tempfile.gettempdir()) / "clyfar_herbie"


def _ensure_herbie_cache_dir(cache_dir: Path) -> Path:
    cache_dir = cache_dir.expanduser()
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir
    except OSError:
        fallback = Path(tempfile.gettempdir()) / "clyfar_herbie"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback

# At the top of the file, enforce spawn context
if mp.get_start_method() != 'spawn':
    try:
        mp.set_start_method('spawn', force=True)
    except RuntimeError:
        print("Warning: Could not set spawn context. Already initialized.")

class GEFSData(DataFile):
    _LATLON_CACHE = {}
    LOCK_DIR = os.getenv("CLYFAR_TMPDIR") or tempfile.gettempdir()
    _HERBIE_CACHE_DIR = _ensure_herbie_cache_dir(_default_herbie_cache_dir())
    _PRESSURE_VAR_NAME = "prmsl"
    _PRESSURE_STANDARD_NAME = "air_pressure_at_mean_sea_level"
    _PRESSURE_QUERY = ":PRMSL:"

    def __init__(self, clear_cache=False):
        """Download, process GEFS data.
        """
        super().__init__()
        self.clear_cache = clear_cache

    @classmethod
    def generate_timeseries(cls, fxx, inittime, gefs_regex, ds_key, lat, lon,
                            product,member="c00", remove_grib=True):
        """Need more info on variable names etc

        product here is "0.25 deg" etc
        """
        timeseries = []
        validtimes = []
        for f in fxx:
            validtime = inittime + datetime.timedelta(hours=int(f))
            H = cls.setup_herbie(inittime, fxx=int(f), product=product, model="gefs",
                                 member=member)
            ds = cls.get_CONUS(gefs_regex, H, remove_grib=remove_grib)
            # TODO: move the cropping method to a more general script (e.g., geog_funcs)
            ds_crop = cls.crop_to_UB(ds)
            val = cls.get_closest_point(ds_crop, ds_key, lat, lon)
            validtimes.append(validtime)
            timeseries.append(val.values)
        ts_df = pd.DataFrame({ds_key:timeseries},index=validtimes)
        return ts_df

    @staticmethod
    def setup_herbie(inittime, fxx=0, product="nat", model="gefs",member='c00'):
        H = Herbie(
            inittime,
            model=model,
            product=product,
            fxx=fxx,
            member=member,
            save_dir=str(GEFSData._HERBIE_CACHE_DIR),
        )
        return H

    @staticmethod
    def _validate_cached_grib(grib_path, min_size_bytes=_MIN_GRIB_SIZE) -> bool:
        """
        Check if a cached GRIB file appears valid.

        Returns True if:
          - File doesn't exist (Herbie will download fresh)
          - File exists and passes all validation checks

        Returns False if:
          - File exists but is too small (truncated download)
          - File exists but doesn't have GRIB magic number (corrupted)

        Args:
            grib_path: Path to the GRIB file (string or Path)
            min_size_bytes: Minimum acceptable file size

        Returns:
            bool: True if file is valid or missing, False if corrupted
        """
        if grib_path is None:
            return True  # No path = nothing to validate

        if isinstance(grib_path, str):
            grib_path = Path(grib_path)

        if not grib_path.exists():
            return True  # No cache = Herbie will download fresh

        try:
            stat = grib_path.stat()

            # Check 1: Minimum file size (truncated files are tiny)
            if stat.st_size < min_size_bytes:
                logger.warning(
                    f"GRIB cache invalid: {grib_path.name} too small "
                    f"({stat.st_size} < {min_size_bytes} bytes)"
                )
                return False

            # Check 2: GRIB magic number (first 4 bytes)
            with open(grib_path, 'rb') as f:
                magic = f.read(4)
                if magic != _GRIB_MAGIC:
                    logger.warning(
                        f"GRIB cache invalid: {grib_path.name} has bad magic "
                        f"(got {magic!r}, expected {_GRIB_MAGIC!r})"
                    )
                    return False

            return True

        except OSError as e:
            logger.warning(f"GRIB cache validation failed for {grib_path}: {e}")
            return False  # Can't read = treat as invalid

    @classmethod
    @retry_download_backoff(retries=3, backoff_in_seconds=1)
    def safe_get_CONUS(cls, qstr, herbie_inst, remove_grib=True):
        """
        Safely download and process GRIB file using fasteners.
        """
        # Create unique lock file path based on the GEFS data request
        os.makedirs(cls.LOCK_DIR, exist_ok=True)
        lock_path = os.path.join(
            cls.LOCK_DIR,
            f"herbie_{herbie_inst.date:%Y%m%d_%H}_{herbie_inst.fxx:03d}_{herbie_inst.member}.lock"
        )

        lock = fasteners.InterProcessLock(lock_path)

        with lock:
            if getattr(cls, "clear_cache", False):
                for path in (herbie_inst.idx, herbie_inst.grib):
                    if isinstance(path, str) and path and path.startswith("/"):
                        try:
                            os.remove(path)
                        except FileNotFoundError:
                            pass

            # Validate cached GRIB file before attempting to use it
            # This catches corrupted files from previous killed jobs
            grib_path = getattr(herbie_inst, 'grib', None)
            if grib_path and not cls._validate_cached_grib(grib_path):
                logger.info(f"Removing invalid cached GRIB: {grib_path}")
                for path in (herbie_inst.idx, herbie_inst.grib):
                    if isinstance(path, str) and path and os.path.exists(path):
                        try:
                            os.remove(path)
                            logger.debug(f"Deleted: {path}")
                        except FileNotFoundError:
                            pass

            attempts = 2
            last_exc = None
            for attempt in range(attempts):
                try:
                    # Trust Herbie's defaults - no custom backend_kwargs needed
                    ds = herbie_inst.xarray(qstr, remove_grib=remove_grib_after_read(remove_grib))
                    break
                except Exception as exc:
                    last_exc = exc
                    if attempt < attempts - 1:
                        for path in (herbie_inst.idx, herbie_inst.grib):
                            if isinstance(path, str) and path and os.path.exists(path):
                                try:
                                    os.remove(path)
                                except FileNotFoundError:
                                    pass
                        continue
                    logger.warning(
                        "Herbie download failed for %s f%03d (%s); returning NaNs",
                        herbie_inst.date,
                        herbie_inst.fxx,
                        exc,
                    )
                    try:
                        grib_path = getattr(herbie_inst, "grib", None)
                        idx_path = getattr(herbie_inst, "idx", None)
                        meta_msg = (
                            f"[Herbie debug] var={qstr} model={herbie_inst.model} "
                            f"product={herbie_inst.product} member={herbie_inst.member} "
                            f"fxx={herbie_inst.fxx} grib={grib_path} idx={idx_path}"
                        )
                        print(meta_msg)
                    except Exception:
                        pass
                    import xarray as xr
                    import numpy as np
                    lat = lon = None
                    grid = getattr(herbie_inst, "grid", None)
                    if grid is not None:
                        lat = grid.lat
                        lon = grid.lon
                    if lat is None or lon is None:
                        product = getattr(herbie_inst, "product", "")
                        if product.endswith(".25") or ".25" in product:
                            res_key = "0p25"
                        elif product.endswith(".5") or ".5" in product:
                            res_key = "0p5"
                        else:
                            res_key = "0p25"
                        lat, lon = cls._load_latlon_arrays(res_key)
                    if lat is None or lon is None:
                        raise RuntimeError("No latitude/longitude grid available for fallback download") from exc
                    data_var = (qstr.strip(':') or 'var').lower()
                    data = np.full((1, lat.shape[0], lon.shape[0]), np.nan)
                    valid_time = getattr(herbie_inst, "valid_date", None)
                    if valid_time is None:
                        valid_time = getattr(herbie_inst, "date", None)
                    ds = xr.Dataset(
                        data_vars={data_var: (('time', 'latitude', 'longitude'), data)},
                        coords={
                            'time': ('time', [valid_time] if valid_time is not None else [0]),
                            'latitude': ('latitude', lat),
                            'longitude': ('longitude', lon),
                        },
                    )
            ds = cls._parse_cf(ds)

        # if os.path.exists(lock_path):
        #     os.remove(lock_path)

        return ds

    @staticmethod
    def get_CONUS(qstr, herbie_inst, remove_grib=True):
        """
        Maintain backward compatibility but use safe version
        """
        return GEFSData.safe_get_CONUS(qstr, herbie_inst, remove_grib)

    @staticmethod
    def _parse_cf(dataset):
        """
        Parse CF metadata when MetPy is available; otherwise return dataset unchanged.
        """
        try:
            import metpy  # noqa: F401  # registers the xarray accessor
        except ImportError:
            return dataset
        try:
            return dataset.metpy.parse_cf()
        except AttributeError:
            return dataset

    @classmethod
    def fetch_pressure(
        cls,
        inittime,
        fxx,
        product="atmos.25",
        member="c00",
        remove_grib=True,
    ):
        """
        Download PRMSL for the requested GEFS forecast with explicit filter keys.
        """
        def read():
            herbie_inst = cls.setup_herbie(
                inittime, fxx=int(fxx), product=product, model="gefs", member=member,
            )
            ds = cls._fetch_pressure_dataset(herbie_inst, remove_grib=remove_grib)
            return cls.crop_to_UB(ds)

        return fetch_field(read, member=member, fxx=fxx, product=product, query=cls._PRESSURE_QUERY)

    @classmethod
    def _fetch_pressure_dataset(cls, herbie_inst, remove_grib=True):
        """
        Minimal PRMSL fetch using direct Herbie call.

        Herbie 2025.11.x handles cfgrib configuration internally.
        Over-specifying filter_by_keys causes failures - trust Herbie's defaults.
        """
        logger = logging.getLogger(__name__)
        logger.debug(
            "Fetching PRMSL (init=%s fxx=%03d member=%s product=%s)",
            herbie_inst.date,
            herbie_inst.fxx,
            herbie_inst.member,
            herbie_inst.product,
        )
        # Direct call - this is what works per handoff testing
        ds = herbie_inst.xarray(cls._PRESSURE_QUERY, remove_grib=remove_grib_after_read(remove_grib))

        # Debug: log dataset structure for troubleshooting
        logger.debug(
            "PRMSL dataset: vars=%s, time.shape=%s, time.ndim=%s",
            list(ds.data_vars),
            ds.time.shape if hasattr(ds, 'time') else 'N/A',
            ds.time.values.ndim if hasattr(ds, 'time') else 'N/A',
        )

        # Normalize variable name if needed
        if cls._PRESSURE_VAR_NAME not in ds.data_vars and ds.data_vars:
            first_var = list(ds.data_vars)[0]
            ds = ds.rename({first_var: cls._PRESSURE_VAR_NAME})

        ds = cls._parse_cf(ds)
        return ds

    @staticmethod
    def _purge_cached_files(herbie_inst):
        for attr in ("idx", "grib"):
            path = getattr(herbie_inst, attr, None)
            if isinstance(path, (str, os.PathLike)) and os.path.exists(path):
                try:
                    os.remove(path)
                except FileNotFoundError:
                    continue

    @staticmethod
    def get_closest_point(ds, vrbl, lat, lon):
        point_val = ds[vrbl].sel(latitude=lat, longitude=lon, method="nearest")
        return point_val

    @staticmethod
    def crop_to_UB(ds, ):
        sw_corner = (39.4, -110.9)
        ne_corner = (41.1, -108.5)
        if "latitude" not in ds or "longitude" not in ds:
            raise KeyError("Dataset missing latitude/longitude for cropping")

        lons = ds.longitude
        if float(lons.max()) > 180.0:
            shifted = (((lons + 180.0) % 360.0) - 180.0)
            ds = ds.assign_coords(longitude=shifted)
            ds = ds.sortby('longitude')

        # Note the reversed latitude order!
        ds_sub = ds.sel(latitude=slice(ne_corner[0], sw_corner[0]),
                        longitude=slice(sw_corner[1], ne_corner[1]))
        return ds_sub

    @classmethod
    def get_cropped_data(cls,inittime,fxx,q_str,product="nat", remove_grib=True,
                         member="c00"):
        """JRL: I'm not sure if this is needed. Speeds up cropped data generation?

        Args:
            inittime (datetime.datetime)
        """
        H = cls.setup_herbie(inittime, fxx=int(fxx), product=product, member=member)
        ds = cls.get_CONUS(q_str, H, remove_grib=remove_grib)
        ds_crop = cls.crop_to_UB(ds)
        return ds_crop

    @classmethod
    def _load_latlon_arrays(cls, res_key: str):
        cache = cls._LATLON_CACHE.setdefault(res_key, {})
        lat1d = cache.get('lat')
        lon1d = cache.get('lon')
        if lat1d is None or lon1d is None:
            suffix = "0p25" if res_key == "0p25" else "0p5"
            base_dir = os.path.join("data", "geog")
            lat_file = os.path.join(base_dir, f"gefs{suffix}_latitudes.parquet")
            lon_file = os.path.join(base_dir, f"gefs{suffix}_longitudes.parquet")
            try:
                lat_grid = pd.read_parquet(lat_file).values
                lon_grid = pd.read_parquet(lon_file).values
                lat1d = lat_grid[:, 0]
                lon1d = lon_grid[0, :]
            except FileNotFoundError:
                lat1d = lon1d = None
            cache['lat'] = lat1d
            cache['lon'] = lon1d
        return cache.get('lat'), cache.get('lon')

    @classmethod
    def get_profile_df(cls,ds_T,ds_Z,lat,lon,max_height=10E3):
        # Label altitudes
        # can get profile of other things than temp...

        # Pressure levels not identical for T and Z
        T_P = ds_T.isobaricInhPa.values
        Z_P = ds_Z.isobaricInhPa.values

        T_prof = cls.get_closest_point(ds_T, "t", lat, lon).values - 273.15  # Celsius
        df_T = pd.DataFrame({"temp":T_prof}, index=T_P)

        Z_prof = cls.get_closest_point(ds_Z, "gh", lat, lon).values # m
        df_Z = pd.DataFrame({"height":Z_prof}, index=Z_P)

        # Need to merge and have NaNs where missing
        df = pd.merge(df_T,df_Z,left_index=True, right_index=True, how="outer")

        # Now we find where Z_prof < max_height (m)
        return df[df["height"] < max_height]
