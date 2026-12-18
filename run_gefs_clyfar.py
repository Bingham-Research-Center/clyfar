"""
Comprehensive Parallel Processing Implementation for Ensemble Weather Forecasts

This module implements a parallel processing framework for meteorological ensemble forecasts,
incorporating multiple atmospheric variables with specific processing methodologies for each.
The implementation optimizes computational efficiency while maintaining data integrity and
theoretical consistency in the treatment of ensemble members.

Key methodological considerations:
- Systematic parallel processing of ensemble members
- Variable-specific processing protocols
- Synchronized I/O operations
- Memory-efficient data structure management
- Inter-process communication architecture

JRL: Disclosure. This is one script that Claude 3.5 LLM did heavy-lifting for.
TODO - "temp" to become numerous further variables in branch testing v1.1+
"""
import argparse
import multiprocessing as mp
import os
import tempfile
from pathlib import Path

from scipy import ndimage

# mp.set_start_method('spawn', force=True)
print("Current start method:", mp.get_start_method())
from typing import Dict, List, Tuple, Optional
import logging
import datetime
import platform
import shutil
import sys
import time

import numpy as np
import pandas as pd
import requests


def _default_runtime_root(name: str) -> Path:
    user = os.environ.get("USER")
    if user:
        scratch_user = Path("/scratch/general/vast") / user
        if scratch_user.exists():
            return scratch_user / "clyfar" / name
    return Path(tempfile.gettempdir()) / "clyfar" / name


if "MPLCONFIGDIR" not in os.environ:
    default_mplconfig = _default_runtime_root("mplconfig")
    default_mplconfig.mkdir(parents=True, exist_ok=True)
    os.environ["MPLCONFIGDIR"] = str(default_mplconfig)

from matplotlib import pyplot as plt

# Special exit codes for retryable failures
# 75-79 range: submit_clyfar.sh treats these as "retry later"
EXIT_CODE_RETRY_404 = 75      # HTTP 404 - data not yet available (EX_TEMPFAIL)
EXIT_CODE_RETRY_HERBIE = 76   # KeyError from Herbie (incomplete index file)
EXIT_CODE_RETRY_NETWORK = 77  # Network timeout or connection error
EXIT_CODE_RETRY_TIMEOUT = 78  # Pool/processing timeout (may be transient)
# Legacy alias for backwards compatibility
EXIT_CODE_RETRY = EXIT_CODE_RETRY_404

from nwp.download_funcs import check_and_create_latlon_files
from fis.v0p9 import (
    VARIABLE_METADATA, FORECAST_CONFIG,
    GEOGRAPHIC_CONSTANTS,
)
from preprocessing.representative_nwp_values import (
    do_nwpval_wind, create_forecast_dataframe, do_nwpval_solar,
    do_nwpval_snow, do_nwpval_mslp, do_nwpval_temp,
)
from preprocessing.snow_initialization import initialize_snow_members
from utils import utils
from utils.geog_funcs import get_elevations_for_resolutions
from utils.lookups import Lookup
from utils.utils import configurable_timer
from utils.runlog import write_run_summary
from utils.versioning import get_clyfar_version
from viz.plotting import plot_meteogram
from fis.v0p9 import Clyfar
from viz.possibility_funcs import (plot_percentile_meteogram,
                                   plot_possibility_bar_timeseries,
                                   plot_ozone_heatmap, plot_dailymax_heatmap)

######### SETTINGS ##########
# Uintah Basin (Vernal, UT) local timezone
LOCAL_TIMEZONE = "America/Denver"

# At the top of the file, enforce spawn context
if mp.get_start_method() != 'spawn':
    try:
        mp.set_start_method('spawn', force=True)
    except RuntimeError:
        print("Warning: Could not set spawn context. Already initialized.")

L = Lookup()
clyfar = Clyfar()

DEFAULT_GEFS_MEMBER_COUNT = 30
DEFAULT_OZONE_PERSISTENCE_ALPHA = 0.75

# TODO - DYNAMIC PATHS
# clyfar_data_root = './data/clyfar_output'
# utils.try_create(clyfar_data_root)
# clyfar_fig_root = './figures/clyfar_output'
# utils.try_create(clyfar_fig_root)

# Configure logging with precise timestamp and process identification
logging.basicConfig(level=logging.INFO,
                   format='%(asctime)s.%(msecs)03d - %(processName)s - %(message)s',
                   datefmt='%Y-%m-%d %H:%M:%S')

logger = logging.getLogger(__name__)

######### FUNCS ##########
def initialize_geography(latlons, use_raw_elevations=False):
    """Initialize geographic masks and elevation data."""
    elev_df = {}
    masks = {}

    # Split between low & high elevation is "elevation_threshold"
    # Use a 2-D filter to take a weighted average of the neighbouring cells
    for res in ['0p25', '0p5']:
        elev_df[res] = get_elevations_for_resolutions(latlons, res)
        if use_raw_elevations:
            masks[res] = elev_df[res] < GEOGRAPHIC_CONSTANTS['elevation_threshold']
        else:
            mask_temp = elev_df[res] < (
                GEOGRAPHIC_CONSTANTS['elevation_threshold'] + 250
            )
            # For the v0.9.5 freeze, keep the buffered mask without smoothing so
            # behaviour matches the historical runs; we'll revisit post-freeze.
            masks[res] = mask_temp

    return elev_df, masks

def weighted_average(elevation, mask):
    """
    Compute the weighted average of each cell with its neighbors.

    Parameters:
    - elevation: 2D NumPy array of elevation values.
    - mask: 2D NumPy boolean array where True indicates a low terrain cell.

    Returns:
    - 2D NumPy array of weighted averages.
    """
    # Define the convolution kernel for 8-connected neighbors
    kernel = np.array([[1, 1, 1],
                       [1, 0, 1],
                       [1, 1, 1]])

    # Compute the number of valid neighbors for each cell
    neighbor_counts = ndimage.convolve(mask.astype(float), kernel,
                                       mode='constant', cval=0.0)

    # Avoid division by zero; set to 1 where neighbour_counts is 0 to prevent NaNs
    # JRL - is this needed?
    safe_neighbor_counts = np.where(neighbor_counts == 0, 1, neighbor_counts)

    # Compute the sum of neighbor elevation values
    # First, mask the elevation to consider only valid neighbors

    masked_elevation = np.where(mask, elevation, 0)
    sum_neighbors = ndimage.convolve(masked_elevation, kernel, mode='constant', cval=0.0)

    # Compute the average of the surrounding cells
    # with np.errstate(invalid='ignore'):
    avg_neighbors = np.divide(sum_neighbors, safe_neighbor_counts)


    # Compute the final weighted average
    weighted_avg = (2 * elevation + avg_neighbors) / 3

    # Handle cells with no valid neighbors: retain the original elevation
    weighted_avg = np.where(neighbor_counts == 0, elevation, weighted_avg)

    return weighted_avg


def get_optimal_process_count(ncpus=None) -> int:
    """
    Determine optimal process count based on system resources.

    Args:
        ncpus: Number of CPUs to use. If None, use all available CPUs minus 1.

    Returns:
        int: Optimal number of processes
    """
    if ncpus is None:
        ncpus = max(1, mp.cpu_count() - 1)
    else:
        # Ensure we don't exceed available CPUs
        ncpus = min(ncpus, mp.cpu_count())
    return ncpus

def process_member_variable(args):
    member, variable, processor_map = args
    import time
    start = time.time()
    logging.info(f"[WORKER] Starting {variable}/{member}")
    result = processor_map[variable](member)[1]
    elapsed = time.time() - start
    logging.info(f"[WORKER] Completed {variable}/{member} in {elapsed:.1f}s")
    return variable, member, result

def collect_member_tasks(tasks, workers, timeout, *, process=process_member_variable, poll=5):
    """Preserve completed series across one unexpected pool worker exit.

    Pool replaces dead workers but never resolves the outstanding AsyncResult
    for the lost task. Keep the original process handles and a result per
    member/variable. Spawn a fresh pool only for unfinished work.
    """
    start = time.monotonic()
    done = {}
    for attempt in range(2):
        with mp.get_context("spawn").Pool(processes=workers) as pool:
            # multiprocessing.Pool has no public notification for worker loss.
            original = tuple(pool._pool)
            pending = {i: pool.apply_async(process, (task,))
                       for i, task in enumerate(tasks) if i not in done}
            while pending:
                for i in list(pending):
                    if pending[i].ready():
                        done[i] = pending.pop(i).get()
                if not pending:
                    print(f"[MAIN] All {len(tasks)} tasks completed in {time.monotonic() - start:.1f}s")
                    return [done[i] for i in range(len(tasks))]
                failed = [(p.pid, p.exitcode) for p in original if p.exitcode is not None]
                if failed:
                    logger.error("GEFS worker exited %s, retained %d of %d series, unfinished %s",
                                 failed, len(done), len(tasks), [tasks[i][:2] for i in pending])
                    if attempt:
                        raise TimeoutError("GEFS worker exited again during recovery")
                    break
                remaining = timeout - (time.monotonic() - start)
                if remaining <= 0:
                    raise TimeoutError(f"Parallel processing timed out after {timeout}s")
                next(iter(pending.values())).wait(timeout=min(poll, remaining))


class ParallelEnsembleProcessor:
    """
    Manages parallel processing of ensemble forecasts with synchronized I/O operations.
    Implements specific processing methodologies for each meteorological variable.
    """

    def __init__(self, init_dt: datetime.datetime, masks: Dict,
                 process_count: int = None, testing=False):
        """
        Initialize parallel processing environment with specified parameters.

        Args:
        init_dt: Initialization datetime for the forecast
            masks: Geographic masks for data filtering
            process_count: Number of parallel processes (defaults to optimal count)
        """
        self.testing = testing
        self.init_dt = init_dt
        self.masks = masks
        self.process_count = (process_count if process_count is not None
                            else get_optimal_process_count())
        self.logger = logging.getLogger(__name__)
        self.lookup = Lookup()
        self.processor_map = self.get_processor_maps()

    def _process_ensemble_member_wind(self, member: str) -> Tuple[str, pd.DataFrame]:
        """Process wind forecasts with quantile-based methodology."""
        self.logger.info(f"Processing wind forecast for member {member}")

        dh = 6 if self.testing else FORECAST_CONFIG['delta_h']
        wind_ts = do_nwpval_wind(
                    init_dt_naive=self.init_dt,
                    start_h = 0,
                    max_h = FORECAST_CONFIG['max_h']['0p5'],
                    masks = self.masks,
                    delta_h = dh,
                    member = member,
            )
        df = create_forecast_dataframe(
            wind_ts,
            self.lookup.string_dict['wind']["array_name"]
        )
        return member, df

    def _process_ensemble_member_temp(self,
                            member: str) -> Tuple[str, pd.DataFrame]:
        self.logger.info(f"Processing temp forecast for member {member}")

        dh = 6 if self.testing else FORECAST_CONFIG['delta_h']
        temp_ts = do_nwpval_temp(
            init_dt_naive=self.init_dt,
            start_h = 0,
            max_h = FORECAST_CONFIG['max_h']['0p5'],
            masks = self.masks,
            delta_h = dh,
            member = member,
        )
        df = create_forecast_dataframe(
            temp_ts,
            self.lookup.string_dict['temp']["array_name"]
        )
        return member, df

    def _process_ensemble_member_solar(self, member: str) -> Tuple[str, pd.DataFrame]:
        """Process solar radiation with high temporal resolution requirements."""
        self.logger.info(f"Processing solar forecast for member {member}")

        solar_dh = 6 if self.testing else FORECAST_CONFIG['solar_delta_h']
        solar_ts = do_nwpval_solar(
            init_dt_naive=self.init_dt,
            start_h= 0 + solar_dh,
            max_h = FORECAST_CONFIG['max_h']['0p5'],
            masks = self.masks,
            delta_h= solar_dh,
            member = member,
        )
        df = create_forecast_dataframe(
            solar_ts,
            self.lookup.string_dict['solar']["array_name"],
            init_time=self.init_dt
        )
        missing_native = [h for h in df.attrs.get("solar_estimated_hours", []) if h % 6 == 0]
        if missing_native:
            self.logger.warning("Missing native solar member=%s leads=%s", member, missing_native)
        return member, df

    def _process_ensemble_member_snow(self, member: str) -> Tuple[str, pd.DataFrame]:
        """Process snow depth with elevation-based filtering."""
        self.logger.info(f"Processing snow forecast for member {member}")

        dh = 6 if self.testing else FORECAST_CONFIG['delta_h']
        snow_ts = do_nwpval_snow(
                    init_dt_naive=self.init_dt,
                    start_h = 0,
                    max_h = FORECAST_CONFIG['max_h']['0p5'],
                    masks = self.masks,
                    delta_h = dh,
                    member = member,
                    do_early = True,
                    do_late = True,
        )
        df = create_forecast_dataframe(
            snow_ts,
            self.lookup.string_dict['snow']["array_name"],
            init_time=self.init_dt,
        )
        df.attrs.update(snow_ts.attrs)
        return member, df

    def _process_ensemble_member_mslp(self, member: str) -> Tuple[str, pd.DataFrame]:
        """Process mean sea level pressure with geographic point-based methodology."""
        self.logger.info(f"Processing MSLP forecast for member {member}")

        dh = 6 if self.testing else FORECAST_CONFIG['delta_h']
        mslp_ts = do_nwpval_mslp(
            init_dt_naive=self.init_dt,
            lat=GEOGRAPHIC_CONSTANTS['ouray']['lat'],
            lon=GEOGRAPHIC_CONSTANTS['ouray']['lon'],
            member=member,
            delta_h= dh,
        )
        df = create_forecast_dataframe(
            mslp_ts,
            self.lookup.string_dict['mslp']["array_name"]
        )
        return member, df

    def get_processor_maps(self) -> Dict[str, callable]:
        processor_map = {
            'wind': self._process_ensemble_member_wind,
            'solar': self._process_ensemble_member_solar,
            'snow': self._process_ensemble_member_snow,
            'mslp': self._process_ensemble_member_mslp,
            'temp': self._process_ensemble_member_temp,
        }
        return processor_map

    def process_variable_member_parallel(self, member_names: List[str], variables: List[str]) -> Dict[str, Dict[str, pd.DataFrame]]:
        """
        Execute parallel processing for specified meteorological variables and ensemble members.

        Args:
        member_names: List of ensemble member identifiers
        variables: List of target meteorological variables

        Returns:
        Nested dictionary mapping variables and member identifiers to processed DataFrames
        """
        processor_map = self.processor_map
        tasks = [(member, variable, processor_map) for member in member_names for variable in variables]
        total_tasks = len(tasks)
        print(f"[MAIN] Submitting {total_tasks} tasks to {self.process_count} workers...")

        total_timeout = max(300 * total_tasks // self.process_count, 5400)
        results = collect_member_tasks(tasks, self.process_count, total_timeout)

        nested_results = {}
        for variable, member, df in results:
            if variable not in nested_results:
                nested_results[variable] = {}
            nested_results[variable][member] = df

        return nested_results

#### END OF CLASS ####

@configurable_timer(log_file="performance_log.txt")
def parallel_forecast_workflow(init_dt: datetime.datetime, masks: Dict, member_names: List[str], variables: List[str], ncpus: int = None, testing: bool = False, serial: bool = False) -> Dict[str, Dict[str, pd.DataFrame]]:
    """
    Execute comprehensive parallel forecast workflow for all variables and members.

    Args:
    init_dt: Forecast initialization datetime
    masks: Geographic masks for data filtering
    member_names: List of ensemble member identifiers
    variables: List of target meteorological variables

    Returns:
    Nested dictionary of processed forecasts by variable and member
    """
    processor = ParallelEnsembleProcessor(init_dt, masks, process_count=ncpus, testing=testing)
    if serial:
        out: Dict[str, Dict[str, pd.DataFrame]] = {var: {} for var in variables}
        for member in member_names:
            for variable in variables:
                _, df = processor.processor_map[variable](member)
                out[variable][member] = df
        return out
    results = processor.process_variable_member_parallel(member_names, variables)
    return results

class IncompleteForecastError(RuntimeError):
    """A required GEFS field is still missing after bounded reads."""


def check_forecast_inputs(results, init, members, variables, *, testing=False,
                          allow_incomplete=False):
    """Check expected valid times independently of any one member's snow grid."""
    gaps = {}
    cutoff, end = (FORECAST_CONFIG['max_h'][grid] for grid in ("0p25", "0p5"))
    for variable in variables:
        column = L.string_dict[variable]["array_name"]
        step = 6 if testing else FORECAST_CONFIG["solar_delta_h" if variable == "solar" else "delta_h"]
        # No solar at f000. Estimates at non-native lead times and the optional
        # coarse snow overlap are handled by the existing 1.0.8 methods.
        hours = list(range(step if variable == "solar" else 0, cutoff + 1, step))
        hours.extend(range(cutoff + 6, end + 1, 6))
        times = pd.Timestamp(init) + pd.to_timedelta(hours, unit="h")
        for member in members:
            frame = results.get(variable, {}).get(member)
            if frame is None or column not in frame or not frame.index.is_unique:
                raise IncompleteForecastError(f"Invalid GEFS series {variable}/{member}")
            missing = ~np.isfinite(frame[column].reindex(times).to_numpy(dtype=float))
            if missing.all():
                raise IncompleteForecastError(f"No usable GEFS data for {variable}/{member}")
            if missing.any():
                gaps[f"{variable}/{member}"] = [h for h, bad in zip(hours, missing) if bad]
    if gaps:
        logger.warning("Incomplete GEFS inputs (lead hours): %s", gaps)
        if not allow_incomplete:
            raise IncompleteForecastError(f"Missing GEFS fields in {len(gaps)} series")
    return gaps


# Root directory for image output
def make_dated_rootdir(rootdir: str, init_dt_dict: dict):
    # add the timestamp in a YYYYMMDD_HHZ format for the folder
    return os.path.join(
                    rootdir, init_dt_dict['naive'].strftime('%Y%m%d_%HZ'))

def create_forecast_fname(variable: str, member: str,
                            init_dt_dict: datetime.datetime,
                            dataroot: str = "./data") -> str:
    """Create the file path for saving forecast data."""
    utils.try_create(dataroot)
    timestr = init_dt_dict.strftime('%Y%m%d_%H%MZ')
    fpath = os.path.join(dataroot, timestr, f"{timestr}_{variable}_{member}_df.parquet")
    return fpath

def save_forecast_data(
    dfs: Dict[str, pd.DataFrame],
    variable: str,
    init_dt_dict: dict,
    dataroot: str = "./data",
):
    """Save forecast data to disk."""
    lookup = Lookup()
    mslp_col = lookup.string_dict['mslp']["array_name"]
    for member, df in dfs.items():
        fpath = create_forecast_fname(
            variable, member, init_dt_dict['naive'], dataroot=dataroot)
        utils.try_create(os.path.dirname(fpath))
        if variable == "mslp":
            series = df[mslp_col]
            if series.isna().all():
                logger.warning(
                    "MSLP dataframe for %s contains only NaNs; writing anyway. "
                    "Forecast will use fallback MSLP values.", member
                )
            else:
                logger.info(
                    "MSLP stats for %s: min=%.1f hPa median=%.1f hPa p90=%.1f hPa",
                    member,
                    float(series.min()),
                    float(series.median()),
                    float(series.quantile(0.9)),
                )
        df.to_parquet(fpath)
    return


def archive_clyfar_parquets_to_run(
    clyfar_data_root: str,
    init_dt: datetime.datetime,
    clyfar_df_dict: Dict[str, pd.DataFrame],
    dailymax_df_dict: Optional[Dict[str, pd.DataFrame]] = None,
) -> str:
    """Archive Clyfar parquets to the per-init _run directory.

    Copies parquets to {data_root}/{YYYYMMDD_HHMMZ}_run/parquets/
    while keeping the current "latest" copies in the root for operational use.
    Daily-max tables are archived under parquets/dailymax/ when provided.

    Args:
        clyfar_data_root: Root data directory (e.g., ~/basinwx-data/clyfar)
        init_dt: Forecast initialization datetime (naive UTC)
        clyfar_df_dict: Dictionary of Clyfar member DataFrames
        dailymax_df_dict: Optional dictionary of daily-max Clyfar member DataFrames

    Returns:
        Path to the parquets archive directory
    """
    run_label = init_dt.strftime('%Y%m%d_%H%MZ')
    run_dir = os.path.join(clyfar_data_root, f"{run_label}_run")
    parquets_dir = os.path.join(run_dir, "parquets")
    utils.try_create(parquets_dir)

    archived_count = 0
    for clyfar_member in clyfar_df_dict.keys():
        src = os.path.join(clyfar_data_root, f"{clyfar_member}_df.parquet")
        dst = os.path.join(parquets_dir, f"{clyfar_member}_df.parquet")
        if os.path.exists(src):
            shutil.copy2(src, dst)
            archived_count += 1

    logger.info(f"Archived {archived_count} parquets to {parquets_dir}")

    if dailymax_df_dict:
        dailymax_dir = os.path.join(parquets_dir, "dailymax")
        utils.try_create(dailymax_dir)
        dailymax_count = 0
        for clyfar_member in dailymax_df_dict.keys():
            src = os.path.join(
                clyfar_data_root, "dailymax", f"{clyfar_member}_dailymax.parquet")
            dst = os.path.join(dailymax_dir, f"{clyfar_member}_dailymax.parquet")
            if os.path.exists(src):
                shutil.copy2(src, dst)
                dailymax_count += 1
        logger.info(f"Archived {dailymax_count} dailymax parquets to {dailymax_dir}")
    return parquets_dir


def load_forecast_data(
    variable: str,
    init_dt: datetime.datetime,
    member_names: list,
    dataroot: str = "./data",
):
    """Load forecast data from disk."""
    dfs = {}
    for member in member_names:
        fpath = create_forecast_fname(variable, member, init_dt, dataroot=dataroot)
        if not os.path.exists(fpath) and dataroot != "./data":
            legacy_fpath = create_forecast_fname(variable, member, init_dt)
            if os.path.exists(legacy_fpath):
                fpath = legacy_fpath
        dfs[member] = pd.read_parquet(fpath)
    return dfs

def visualize_results(results: Dict[str, Dict[str, pd.DataFrame]],
                      clyfar_fig_root, init_dt_dict: dict):
    """
    Generate visualization suite for processed forecast results.

    TODO: maybe, ultimately move more of this to the plotting modules?

    Args:
        results: Nested dictionary of processed forecasts
    """
    for variable, dfs in results.items():
        title = (f"{VARIABLE_METADATA['labels'][variable]} forecast: "
                f"GEFS members initialised at "
                f"{init_dt_dict['naive'].strftime('%Y-%m-%d %H%M')} UTC ("
                f"using {len(dfs.keys())} members)"
                )
        fig, ax = plot_meteogram(
            dfs,
            Lookup().get_key(variable, "array_name"),
            title=title,
            plot_ensemble_mean=True,
        )

        fig.show()

        # Save the figure
        # Create a filename suitable for variable, GEFS at init time.
        fname = utils.create_meteogram_fname(init_dt_dict['naive'],
                                    "UB-repr", variable, "GEFS")

        # Save to {fig_root}/meteograms/ for consistency with heatmaps pattern
        meteogram_dir = os.path.join(clyfar_fig_root, "meteograms")
        utils.try_create(meteogram_dir)

        fig.savefig(fpath := os.path.join(meteogram_dir, fname))
        print("Saved figure to", fpath)
        plt.close(fig)
    return

#################################################
############## CLYFAR FUNCS #####################

# TODO - redo the data loading to be more intelligent than this
def reorganise_data(forecast_data: dict):
    """Reorganise forecast data into a dictionary of dataframes.

    Args:
        forecast_data (dict): Dictionary of forecast data. The format
            is forecast_data['variable']['member']['array_name'] like
            forecast_data['snow']['p01']['sde'].

    Returns:
        dict: Dictionary of dataframes. The format is
            data_dict['member']['variable'] which gives a dataframe
            of the data for that member and variable.
    """
    data_dict = {}
    for variable, member_data in forecast_data.items():
        for member, df in member_data.items():
            for array_name, series in df.items():
                if member not in data_dict:
                    data_dict[member] = {}
                if variable not in data_dict[member]:
                    data_dict[member][variable] = pd.DataFrame(index=series.index)
                data_dict[member][variable][array_name] = series
    return data_dict

############## CLYFAR FUNCS #####################

def gefs_to_clyfar_membername(gefs_member: str) -> str:
    """Convert GEFS member name to Clyfar member name.

    c00 -> clyfar000 (control)
    p01 -> clyfar001
    p30 -> clyfar030
    """
    if gefs_member == 'c00':
        return 'clyfar000'
    elif gefs_member.startswith('p'):
        return f'clyfar{int(gefs_member[1:]):03d}'
    elif isinstance(gefs_member, int):
        return f'clyfar{gefs_member:03d}'
    else:
        raise ValueError(f"Unknown GEFS member format: {gefs_member}")

def run_singlemember_inference(init_dt: datetime.datetime, member, percentiles,
                               forecast_cache: Optional[Dict[str, Dict[str, pd.DataFrame]]]=None,
                               diagnostics: Optional[List[Dict]] = None,
                               forecast_data_root: str = "./data"):
    """Run Clyfar driven by a single member of GEFS.

    init_dt should be naive.
    """
    # scikit-fuzzy clears term memberships inside compute() on its 1000th
    # unique input, before we can read them. Each member has only 104 steps.
    clyfar.simulation.reset()
    clyfar_member = gefs_to_clyfar_membername(member)

    # Some shortcuts
    snow_ = L.string_dict['snow']['array_name']
    mslp_ = L.string_dict['mslp']['array_name']
    wind_ = L.string_dict['wind']['array_name']
    solar_ = L.string_dict['solar']['array_name']
    temp_ = L.string_dict['temp']['array_name']

    all_vrbl_dfs = {}
    all_vrbls = ['snow', 'mslp', 'solar', 'wind', 'temp']
    for variable in all_vrbls:
        # Prefer freshly processed data when available to avoid disk I/O
        if forecast_cache and variable in forecast_cache:
            member_df = forecast_cache[variable].get(member)
            if member_df is not None:
                all_vrbl_dfs[variable] = member_df.copy()
                continue

        all_vrbl_dfs[variable] = load_forecast_data(
            variable, init_dt, member_names=[member,],
            dataroot=forecast_data_root)[member]

    # data_dict = reorganise_data(all_vrbl_dfs)

    # Get the datetime of all rows possible (solar not on first)
    indices = all_vrbl_dfs['snow'].index.copy()
    output_df = pd.DataFrame(index=indices)

    poss_records: List[Dict[str, float]] = []

    # Safe lookups - use NaN if timestamp missing (incomplete GEFS data)
    def safe_loc(df, col, ts):
        """Get value at timestamp, or NaN if not available."""
        try:
            return df[col].loc[ts]
        except KeyError:
            return np.nan

    persistence_alpha = float(
        os.getenv("CLYFAR_OZONE_PERSISTENCE_ALPHA", str(DEFAULT_OZONE_PERSISTENCE_ALPHA))
    )
    persistence_alpha = float(np.clip(persistence_alpha, 0.0, 1.0))
    prev_pc: Dict[int | float, float] = {}
    prev_poss: Dict[str, float] = {}

    for nt, dt in enumerate(indices):
        if nt == 0:
            print("Solar radiation is unavailable for first time.")
            for pct in percentiles:
                output_df.loc[dt, f'ozone_{pct}pc'] = np.nan
            continue

        snow_val = safe_loc(all_vrbl_dfs["snow"], snow_, dt)  # mm
        # MSLP may have coarser time resolution - use nearest available value
        mslp_series = all_vrbl_dfs["mslp"][mslp_]
        try:
            mslp_val = mslp_series.iloc[mslp_series.index.get_indexer([dt], method='nearest')[0]]  # hPa
        except (KeyError, IndexError):
            mslp_val = np.nan
        wind_val = safe_loc(all_vrbl_dfs["wind"], wind_, dt)  # already in m/s?
        # After +240 the native six-hour DSWRF windows align with the snow grid.
        solar_val = safe_loc(all_vrbl_dfs["solar"], solar_, dt)  # already w/m2
        temp_val = safe_loc(all_vrbl_dfs["temp"], temp_, dt)  # already in C

        # UOD guard: warn/clip when inputs fall outside FIS domains
        val_map = {
            'snow': snow_val,
            'mslp': mslp_val,
            'wind': wind_val,
            'solar': solar_val,
        }
        clipped_flags = {}
        nan_inputs = []
        for v, val in val_map.items():
            u = clyfar.universes.get(v)
            if u is None:
                continue
            umin, umax = float(u.min()), float(u.max())
            if not np.isfinite(val):
                nan_inputs.append(v)
                continue
            if val < umin or val > umax:
                logger.warning(f"UOD clip: {v}={val:.3f} outside [{umin:.3f},{umax:.3f}] at {dt}")
                val = float(np.clip(val, umin, umax))
                clipped_flags[v] = True
            else:
                clipped_flags[v] = False
            val_map[v] = val

        if nan_inputs:
            logger.debug(f"NaN inputs at {dt}: {nan_inputs}")

        snow_val = val_map['snow']
        mslp_val = val_map['mslp']
        wind_val = val_map['wind']
        solar_val = val_map['solar']

        # Log first few timesteps for debugging
        if len(poss_records) < 3:
            logger.info(f"FIS inputs at {dt}: snow={snow_val:.1f}mm mslp={mslp_val:.1f}hPa "
                       f"wind={wind_val:.2f}m/s solar={solar_val:.1f}W/m²")

        # Use the variables in the function call
        pc_dict, poss_df = clyfar.compute_ozone(
            # Don't need temp, that's for visualising only
            snow_val, mslp_val, wind_val, solar_val,
            percentiles=percentiles)

        for pct in percentiles:
            raw_value = pc_dict[pct]
            prev_value = prev_pc.get(pct)
            if np.isfinite(raw_value) and prev_value is not None and np.isfinite(prev_value):
                smoothed_value = (persistence_alpha * raw_value
                                  + (1.0 - persistence_alpha) * prev_value)
            else:
                smoothed_value = raw_value
            output_df.loc[dt, f'ozone_{pct}pc'] = smoothed_value
            if np.isfinite(smoothed_value):
                prev_pc[pct] = float(smoothed_value)

        for cat in poss_df.index:
            raw_value = float(poss_df.at[cat, 'possibility'])
            prev_value = prev_poss.get(cat)
            if np.isfinite(raw_value) and prev_value is not None and np.isfinite(prev_value):
                smoothed_value = (persistence_alpha * raw_value
                                  + (1.0 - persistence_alpha) * prev_value)
            else:
                smoothed_value = raw_value
            output_df.loc[dt, cat] = smoothed_value
            if np.isfinite(smoothed_value):
                prev_poss[cat] = float(smoothed_value)

        poss_records.append(poss_df['possibility'].to_dict())

        # Also include the values above ending in _val
        output_df.loc[dt, 'snow'] = snow_val
        output_df.loc[dt, 'mslp'] = mslp_val
        output_df.loc[dt, 'wind'] = wind_val
        output_df.loc[dt, 'solar'] = solar_val
        output_df.loc[dt, 'temp'] = temp_val
        for v, was_clipped in clipped_flags.items():
            output_df.loc[dt, f'{v}_clipped'] = was_clipped
        pass
    # Do we have columns for possibility, etc?
    # Whatever is needed for plotting data

    pass
    print("Clyfar inference complete for member",
                clyfar_member, "driven by GEFS member ", member)

    if diagnostics is not None:
        diag_entry: Dict[str, float] = {'member': clyfar_member}
        input_cols = ['snow', 'mslp', 'wind', 'solar', 'temp']
        for col in input_cols:
            series = output_df[col].dropna()
            if series.empty:
                continue
            diag_entry[f'{col}_p10'] = float(series.quantile(0.1))
            diag_entry[f'{col}_p50'] = float(series.quantile(0.5))
            diag_entry[f'{col}_p90'] = float(series.quantile(0.9))

        poss_matrix = pd.DataFrame(poss_records)
        if not poss_matrix.empty:
            for cat in poss_matrix.columns:
                diag_entry[f'poss_mean_{cat}'] = float(poss_matrix[cat].mean())
                diag_entry[f'poss_active_{cat}'] = float((poss_matrix[cat] > 0).mean())

        diagnostics.append(diag_entry)

    return output_df



############## CLYFAR FUNCS #####################
#################################################

def main(dt, clyfar_fig_root, clyfar_data_root,
         maxhr='all', ncpus='auto', nmembers=None, visualise=True,
         save=True, verbose=False, testing=False, no_clyfar=False,
         no_gefs=False, log_fis=False, allow_incomplete=False):
    """Execute parallel operational forecast workflow.

    Note:
        * The testing parameter takes precedence if True over ncpus and nmembers.

    Args:
        dt (datetime.datetime): Initialization datetime for the forecast.
        maxhr (int): Maximum hours to run the models. 'all' for all.
            Currently not implemented, using all hours.
        ncpus (int): Number of CPUs to use. If 'auto', match nmembers.
        nmembers (int): Number of ensemble members to use. "all" for all.
        visualise (bool): Whether to generate visualizations. Default is True.
        save (bool): Whether to save the results. Default is True.
        verbose (bool): Whether to enable verbose logging. Default is False.
        testing (bool): Whether to enable testing mode. Default is False.
        do_clyfar (bool): Whether to run Clyfar. Default is True.
        do_gefs (bool): Whether to download GEFS data. Default is False.
    """
    # Find most recent run time - would have to wait for runs to come through
    # run = pd.Timestamp("now", tz="utc").floor('1h').replace(tzinfo=None)
    # Can also wait, maybe for 20 min intervals.
    # H = HerbieWait(run=run, model="rap", product="awp130pgrb",
    #                 wait_for="10s", check_interval="1s", fxx=0)

    percentiles = [10, 50, 90]

    if verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    utils.print_system_info()

    member_count = (DEFAULT_GEFS_MEMBER_COUNT if nmembers in (None, 'all')
                    else int(nmembers))
    if member_count < 1:
        raise ValueError("nmembers must be at least 1")
    if member_count > 31:
        raise ValueError("GEFS has max 31 members (c00 + p01-p30)")

    # GEFS members: c00 (control) + p01-p30 (perturbations)
    if member_count == 31:
        member_names = ['c00'] + [f'p{n:02d}' for n in range(1, 31)]
    else:
        # For smaller runs, use perturbation members only
        member_names = [f'p{n:02d}' for n in range(1, member_count + 1)]
    print(f"Using {len(member_names)} members: {member_names}")

    if testing:
        member_names = member_names[:10]
        member_count = len(member_names)
        ncpus = 10
    else:
        if ncpus in (None, 'auto'):
            ncpus = member_count * 5  # Adjust for both members and variables
        else:
            ncpus = int(ncpus)

    latlons = {
        '0p25': check_and_create_latlon_files("0p25"),
        '0p5': check_and_create_latlon_files("0p5")
    }
    try:
        from nwp.gefsdata import GEFSData
        GEFSData.LATLONS = latlons
    except ImportError:
        pass
    elev_df, masks = initialize_geography(latlons)

    init_dt_dict = utils.get_valid_forecast_init(force_init_dt=dt)

    variables = ['wind', 'solar', 'snow', 'mslp', 'temp']
    gefs_data_root = os.getenv(
        "CLYFAR_GEFS_DATA_ROOT",
        os.path.join(clyfar_data_root, "gefs_representative"),
    )

    results = None
    phase_timings = {}
    input_gaps = None
    snow_init = {"status": "cached" if no_gefs else "disabled"}
    logger.info("Clyfar v%s init=%s", get_clyfar_version(), init_dt_dict["naive"])

    def record_phase(name: str, phase_started: float) -> None:
        elapsed = time.perf_counter() - phase_started
        phase_timings[name] = elapsed
        print(f"PHASE_TIMING {name}={elapsed:.2f}s")

    if not no_gefs:
        print("Downloading GEFS data for", init_dt_dict['naive'])
        workflow_fn = (parallel_forecast_workflow
                        if verbose else parallel_forecast_workflow.__wrapped__)
        phase_started = time.perf_counter()
        results = workflow_fn(
            init_dt_dict['naive'], masks, member_names, variables, ncpus=ncpus,
            testing=testing, serial=args.serial_debug)
        record_phase("gefs_processing_seconds", phase_started)

        input_gaps = check_forecast_inputs(
            results, init_dt_dict['naive'], member_names, variables,
            testing=testing, allow_incomplete=allow_incomplete,
        )
        snow_init = initialize_snow_members(
            results["snow"], init_dt_dict["naive"],
            use_observations=os.getenv("CLYFAR_INITIALISE_SNOW") == "1",
        )
        logger.info("Snow initialization: %s", snow_init)

        print(f"{init_dt_dict['naive']=}, {masks=}, {member_names=}, "
              f"{ncpus=}, {testing=}")

        if save:
            print("Saving GEFS data for", init_dt_dict['naive'])
            phase_started = time.perf_counter()
            for variable, dfs in results.items():
                save_forecast_data(
                    dfs, variable, init_dt_dict, dataroot=gefs_data_root)
            record_phase("gefs_save_seconds", phase_started)

        if visualise:
            print("Visualizing GEFS data for", init_dt_dict['naive'])
            # Generate visualization suite
            phase_started = time.perf_counter()
            visualize_results(results, clyfar_fig_root, init_dt_dict)
            record_phase("gefs_visualize_seconds", phase_started)

    # Run Clyfar here - GEFS time series already exists if everything went well
    # Go member by member to compute Clyfar
    fis_diagnostics: Optional[List[Dict]] = [] if log_fis else None

    if not no_clyfar:
        print("Running Clyfar for", init_dt_dict['naive'])

        ############################
        # TODO Create daily values
        ############################

        clyfar_df_dict = {}
        dailymax_df_dict = {}
        phase_started = time.perf_counter()
        for nm, member in enumerate(member_names):
            clyfar_member = gefs_to_clyfar_membername(member)
            # TODO - no dicts; just save members in a folder for the run?
            member_df = run_singlemember_inference(
                init_dt_dict['naive'], member,
                percentiles, forecast_cache=results,
                diagnostics=fis_diagnostics,
                forecast_data_root=gefs_data_root)
            clyfar_df_dict[clyfar_member] = member_df
            dailymax_df_dict[clyfar_member] = utils.compute_local_daily_max(
                member_df, target_tz=LOCAL_TIMEZONE)
            pass
        record_phase("clyfar_inference_seconds", phase_started)

        print("Clyfar inference complete for", init_dt_dict['naive'])

        # TODO - save datatables so those can be used to export json files
        # Each member needs possibility of each category for each time (row)
        # then with third dimension of ensemble members.

        if save:
            phase_started = time.perf_counter()
            # subfolder for this run
            # Root gets us to subdir with date
            # subdir = os.path.join(clyfar_data_root,
                                  # init_dt_dict['naive'].strftime('%Y%m%d%H'),
                                  # )
            subdir = clyfar_data_root
            utils.try_create(subdir)
            for clyfar_member, df in clyfar_df_dict.items():
                df.to_parquet(os.path.join(
                    subdir, f"{clyfar_member}_df.parquet"))
            dailymax_dir = os.path.join(subdir, "dailymax")
            utils.try_create(dailymax_dir)
            for clyfar_member, df in dailymax_df_dict.items():
                df.to_parquet(os.path.join(
                    dailymax_dir, f"{clyfar_member}_dailymax.parquet"))
            print("Saved Clyfar dataframes to ", subdir)
            print("Saved daily-max ozone tables to ", dailymax_dir)

            # Archive parquets to _run directory for historical tracking
            archive_clyfar_parquets_to_run(
                clyfar_data_root, init_dt_dict['naive'], clyfar_df_dict,
                dailymax_df_dict=dailymax_df_dict)
            record_phase("clyfar_save_archive_seconds", phase_started)

        if log_fis and fis_diagnostics:
            diag_df = pd.DataFrame(fis_diagnostics)
            diag_means = diag_df.mean(numeric_only=True)
            logger.info("FIS diagnostics mean values per member:\n%s",
                        diag_means.to_string())

        if visualise:
            do_optim_pessim = False
            do_heatmap = True
            do_dailymax_heatmap = True

            # TODO - create folders by run date and GEFS v Clyfar output

            print("Visualizing Clyfar data for", init_dt_dict['naive'])
            phase_started = time.perf_counter()
            if do_optim_pessim:
                for clyfar_member in clyfar_df_dict.keys():
                    fig, ax = plot_percentile_meteogram(
                                    clyfar_df_dict[clyfar_member],
                                    )
                    fname = utils.create_meteogram_fname(init_dt_dict['naive'],
                                        "UB-pc", "ozone", clyfar_member)
                    subdir = os.path.join(clyfar_fig_root, "optim_pessim")
                    utils.try_create(subdir)
                    fig.savefig(os.path.join(subdir,fname))
                    plt.show()
                    plt.close(fig)
                    print("Saved optimist/pessimist plots to ", subdir)

            if do_heatmap:
                heatmap_count = 0
                for clyfar_member in clyfar_df_dict.keys():
                    try:
                        fig, ax = plot_ozone_heatmap(
                                        clyfar_df_dict[clyfar_member],
                                        )
                        fname = utils.create_meteogram_fname(init_dt_dict['naive'],
                                        "UB-poss", "ozone",
                                        clyfar_member, actually_heatmap=True,)
                        subdir = os.path.join(clyfar_fig_root, "heatmap")
                        utils.try_create(subdir)
                        fpath = os.path.join(subdir, fname)
                        fig.savefig(fpath)
                        plt.close(fig)
                        heatmap_count += 1
                        logger.debug(f"Saved 3-h heatmap: {fname}")
                    except Exception as e:
                        logger.error(f"Failed to create 3-h heatmap for {clyfar_member}: {e}")
                print(f"Saved {heatmap_count} 3-h heatmaps of O3 categories to {subdir}")

            if do_dailymax_heatmap:
                dailymax_count = 0
                for clyfar_member in clyfar_df_dict.keys():
                    daily_df = dailymax_df_dict.get(clyfar_member)
                    if daily_df is None or daily_df.empty:
                        logger.warning("Skipping daily-max heatmap for %s "
                                       "due to empty aggregation",
                                       clyfar_member)
                        continue
                    try:
                        fig, ax = plot_dailymax_heatmap(daily_df)
                        fname = utils.create_meteogram_fname(init_dt_dict['naive'],
                                             "UB-dailymax", "ozone",
                                             clyfar_member, actually_heatmap=True,)
                        subdir = os.path.join(clyfar_fig_root, "heatmap")
                        utils.try_create(subdir)
                        fpath = os.path.join(subdir, fname)
                        fig.savefig(fpath)
                        plt.close(fig)
                        dailymax_count += 1
                        logger.debug(f"Saved daily-max heatmap: {fname}")
                    except Exception as e:
                        logger.error(f"Failed to create daily-max heatmap for {clyfar_member}: {e}")
                print(f"Saved {dailymax_count} daily-max heatmaps of O3 categories to {subdir}")
            record_phase("clyfar_visualize_seconds", phase_started)

    # Export to BasinWx website.
    # submit_clyfar.sh can disable this internal pass and run one central export stage
    # to avoid duplicate API uploads from both layers.
    if save and not no_clyfar and dailymax_df_dict:
        skip_internal_export = os.getenv("CLYFAR_SKIP_INTERNAL_EXPORT", "0") == "1"
        if skip_internal_export:
            print(
                "Skipping internal BasinWx export in run_gefs_clyfar "
                "(CLYFAR_SKIP_INTERNAL_EXPORT=1)"
            )
            phase_timings["internal_export_seconds"] = 0.0
        else:
            try:
                from export.to_basinwx import export_all_products, export_figures_to_basinwx
                upload_enabled = os.getenv("CLYFAR_ENABLE_UPLOAD", "1") == "1"
                print("Exporting forecast products to BasinWx...")
                print(f"Upload mode (run_gefs_clyfar): {'ENABLED' if upload_enabled else 'DISABLED'}")
                export_dir = os.path.join(clyfar_data_root, "basinwx_export")
                utils.try_create(export_dir)
                phase_started = time.perf_counter()

                # Export JSON products (63 ozone + 1 clustering + 32 weather = 96 files)
                export_results = export_all_products(
                    dailymax_df_dict=dailymax_df_dict,
                    init_dt=init_dt_dict['naive'],
                    output_dir=export_dir,
                    clyfar_df_dict=clyfar_df_dict,  # Full-resolution for weather export
                    upload=upload_enabled
                )
                total = sum(len(v) for v in export_results.values())
                print(f"Exported {total} JSON files to {export_dir}")

                # Export PNG figures (heatmaps + meteograms) and PDF outlooks
                if visualise:
                    fig_results = export_figures_to_basinwx(
                        fig_root=clyfar_fig_root,
                        init_dt=init_dt_dict['naive'],
                        upload=upload_enabled,
                        json_tests_root=os.path.join(clyfar_data_root, "json_tests")
                    )
                    print(f"Exported {len(fig_results.get('heatmaps', []))} heatmaps, "
                          f"{len(fig_results.get('meteograms', []))} meteograms, "
                          f"{len(fig_results.get('outlooks', []))} outlook PDFs")
                record_phase("internal_export_seconds", phase_started)

            except ImportError as e:
                logger.warning("Could not import export module: %s", e)
            except Exception as e:
                logger.error("Export to BasinWx failed: %s", e)

    print("Forecast workflow complete for", init_dt_dict['naive'])
    return {"phase_timings": phase_timings, "snow_initialization": snow_init,
            "gefs_input_gaps": input_gaps}

if __name__ == "__main__":
    # TODO - add data & figure paths (set by environment variables at runtime)
    parser = argparse.ArgumentParser(
            description="Run the parallel operational forecast workflow.")
    parser.add_argument(
        '-i', '--inittime', required=True,
        type=lambda s: datetime.datetime.strptime(s,
        '%Y%m%d%H'), help='Initialization time in YYYYMMDDHH format')
    parser.add_argument(
        '-n', '--ncpus', required=True, type=int,
        help='Number of CPUs to use')
    def parse_nmembers(value):
        """Parse nmembers: accepts int or 'all' (=31 for GEFS)."""
        if value.lower() == 'all':
            return 31  # GEFS: 1 control + 30 perturbations
        return int(value)

    parser.add_argument(
        '-m', '--nmembers', required=True, type=parse_nmembers,
        help="Number of ensemble members to use (or 'all' for 31)")
    parser.add_argument(
        '-d', '--data-root', required=True, type=str,
        help='Root directory for data output')
    parser.add_argument(
        '-f', '--fig-root', required=True, type=str,
        help='Root directory for figure output')
    # parser.add_argument(
    #     '-x', '--maxhr', type=int,
    #     help='Maximum hours to run the models')
    parser.add_argument(
        '-v', '--verbose', action='store_true',
        help='Enable verbose logging')
    parser.add_argument(
        '-t', '--testing', action='store_true',
        help='Enable testing mode')
    parser.add_argument(
        '-nc', '--no-clyfar', action='store_true',
        help='Disable Clyfar processing')
    parser.add_argument(
        '-ng', '--no-gefs', action='store_true',
        help='Disable GEFS processing')
    parser.add_argument(
        '--log-fis', action='store_true',
        help='Log fuzzy-system diagnostics for calibration')
    parser.add_argument(
        '--serial-debug', action='store_true',
        help='Process members sequentially (no multiprocessing) for debugging')
    parser.add_argument(
        '--allow-incomplete', action='store_true',
        help='Proceed with NaN-filled data if some forecast hours are unavailable (final retry)')

    args = parser.parse_args()
    # Leave maxhr for now - not implemented

    print("Parsed Arguments:")
    print(f"Initialization Time: {args.inittime}")
    print(f"Number of CPUs: {args.ncpus}")
    print(f"Number of Members: {args.nmembers}")
    print(f"Verbose: {args.verbose}")
    print(f"Testing: {args.testing}")
    print(f"Do Clyfar: {not args.no_clyfar}")
    print(f"Do GEFS: {not args.no_gefs}")
    print("Saving data to root directory:", args.data_root)
    print("Saving figures to root:", args.fig_root)

    if "CLYFAR_PERFORMANCE_LOG" not in os.environ:
        performance_log = os.path.join(args.data_root, "performance_log.txt")
        os.makedirs(os.path.dirname(performance_log), exist_ok=True)
        os.environ["CLYFAR_PERFORMANCE_LOG"] = performance_log

    run_label = args.inittime.strftime('%Y%m%d_%H%MZ')
    run_suffix = "smoke" if args.testing else "run"
    run_id = f"{run_label}_{run_suffix}"
    summary_root = (os.path.join(args.data_root, "baseline_0_9")
                    if args.testing else args.data_root)
    started_utc = datetime.datetime.utcnow()
    workflow_result = None
    try:
        workflow_result = main(
            dt=args.inittime,
            clyfar_fig_root=args.fig_root,
            clyfar_data_root=args.data_root,
            ncpus=args.ncpus,
            nmembers=args.nmembers,
            visualise=True,
            save=True,
            verbose=args.verbose,
            testing=args.testing,
            no_clyfar=args.no_clyfar,
            no_gefs=args.no_gefs,
            log_fis=args.log_fis,
            allow_incomplete=args.allow_incomplete,
        )
    except IncompleteForecastError as e:
        logging.error("Incomplete GEFS forecast, stopping before export: %s", e)
        sys.exit(EXIT_CODE_RETRY_404)
    except requests.exceptions.HTTPError as e:
        if e.response is None or e.response.status_code != 404:
            raise
        logging.error("GEFS data not yet available (404): %s", e)
        sys.exit(EXIT_CODE_RETRY_404)
    except KeyError as e:
        # A failed workflow has no products, even with --allow-incomplete.
        logging.error("Herbie index incomplete (KeyError): %s", e)
        sys.exit(EXIT_CODE_RETRY_HERBIE)
    except (requests.exceptions.Timeout, requests.exceptions.ConnectionError,
            ConnectionResetError) as e:
        # Network errors are usually transient
        logging.error(f"Network error (retryable): {e}")
        print(f"\n{'='*60}")
        print(f"NETWORK ERROR - TRANSIENT FAILURE")
        print(f"Error: {e}")
        print(f"Exiting with code {EXIT_CODE_RETRY_NETWORK} to trigger automatic retry.")
        print(f"{'='*60}\n")
        sys.exit(EXIT_CODE_RETRY_NETWORK)
    except TimeoutError as e:
        # Pool/processing timeout - may be transient (system load, slow I/O)
        logging.error(f"Processing timeout (retryable): {e}")
        print(f"\n{'='*60}")
        print(f"PROCESSING TIMEOUT - POOL DID NOT COMPLETE")
        print(f"Error: {e}")
        print(f"Exiting with code {EXIT_CODE_RETRY_TIMEOUT} to trigger automatic retry.")
        print(f"{'='*60}\n")
        sys.exit(EXIT_CODE_RETRY_TIMEOUT)
    finally:
        if workflow_result is not None:
            finished_utc = datetime.datetime.utcnow()
            cli_args = {
                "inittime": args.inittime.strftime("%Y%m%d%H"),
                "ncpus": args.ncpus,
                "nmembers": args.nmembers,
                "data_root": args.data_root,
                "fig_root": args.fig_root,
                "testing": args.testing,
                "no_clyfar": args.no_clyfar,
                "no_gefs": args.no_gefs,
                "log_fis": args.log_fis,
            }
            artifacts = {
                "forecast_data_dir": os.path.join(
                    os.getenv(
                        "CLYFAR_GEFS_DATA_ROOT",
                        os.path.join(args.data_root, "gefs_representative"),
                    ),
                    run_label,
                ),
                "figures_dir": os.path.join(
                    args.fig_root, args.inittime.strftime("%Y%m%d_%HZ")),
                "log_file": None,
                "performance_log": os.path.abspath(
                    os.environ["CLYFAR_PERFORMANCE_LOG"]
                ),
            }
            if args.testing:
                smoke_log = os.path.join(
                    args.data_root, "baseline_0_9", "logs",
                    f"smoke_{args.inittime.strftime('%Y%m%d%H')}.log")
                if os.path.exists(smoke_log):
                    artifacts["log_file"] = smoke_log
            env_info = {
                "python": platform.python_version(),
                "platform": platform.platform(),
                "conda_prefix": os.environ.get("CONDA_PREFIX"),
            }
            summary = {
                "run_id": run_id,
                "clyfar_version": get_clyfar_version(),
                "snow_initialization": workflow_result.get("snow_initialization"),
                "gefs_input_gaps": workflow_result.get("gefs_input_gaps"),
                "run_type": "smoke" if args.testing else "operational",
                "cli": {"argv": sys.argv, "args": cli_args},
                "timing": {
                    "started_utc": started_utc.isoformat() + "Z",
                    "finished_utc": finished_utc.isoformat() + "Z",
                    "duration_seconds": (finished_utc - started_utc).total_seconds(),
                    "phase_seconds": (
                        workflow_result.get("phase_timings", {})
                        if isinstance(workflow_result, dict)
                        else {}
                    ),
                },
                "artifacts": artifacts,
                "environment": env_info,
                "notes": "Baseline smoke run" if args.testing else "",
            }
            runlog_path = write_run_summary(summary_root, run_id, summary)
            print(f"Run metadata written to {runlog_path}")
