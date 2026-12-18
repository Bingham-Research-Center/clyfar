"""Reproject one archived operational forecast, with opt-in dev-only delivery."""
import argparse
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
import re
import socket
import tempfile

import numpy as np
import pandas as pd
import requests

from export.to_basinwx import export_all_products
from fis.seasonal import BackgroundTable, CANDIDATE, ppb_projection
from fis.v0p9 import Clyfar
from utils.utils import compute_local_daily_max

DEV = "https://www.basinwx.dev"
MEMBERS = [f"clyfar{i:03d}" for i in range(31)]
PERCENTILES = ["ozone_10pc", "ozone_50pc", "ozone_90pc"]
PREFIX = "experiment_clyfar_background_"


def project(frame, model, table):
    """Use unrounded original activations. Preserve unsupported rows and fallback days."""
    projected = frame.copy()
    centers = pd.Series([table.center(t) for t in frame.index], index=frame.index)
    active = frame.background.gt(0) & centers.ne(35)
    for center in centers[active].unique():
        mask = active & centers.eq(center)
        degrees = frame.loc[mask, list(model.mfs["ozone"])].to_numpy(dtype=float)
        if not np.isfinite(degrees).all():
            raise ValueError("Incomplete category activations")
        projected.loc[mask, PERCENTILES] = np.rint(ppb_projection(model, degrees, center))
    return projected


def products(directory, stamp, source):
    def read(product):
        data = json.loads((directory / f"forecast_{product}_{stamp}.json").read_bytes())
        if "metadata" in data:
            if data["metadata"]["data_source"] != source and source.startswith("Clyfar v"):
                raise ValueError("Wrong operational producer version")
            data["metadata"]["data_source"] = source
        return data

    return dict(
        possibilityDocs=[read(f"possibility_heatmap_{m}") for m in MEMBERS],
        scenarioDocs=[read(f"percentile_scenarios_{m}") for m in MEMBERS],
        exceedance=read("exceedance_probabilities"), clustering=read("clustering_summary"),
    )


def build(root, init, lookup, output):
    stamp = init.strftime("%Y%m%d_%H%MZ")
    run = root / f"{stamp}_run"
    info = json.loads((run / "run.json").read_bytes())
    if info["run_id"] != run.name or info["run_type"] != "operational":
        raise ValueError("Expected an archived operational run")
    table = BackgroundTable(lookup)
    if table.cutoff >= init.date():
        raise ValueError("Training must end before initialization")
    model = Clyfar()
    frames = {}
    digest = hashlib.sha256()
    times = init + pd.to_timedelta([*range(0, 241, 3), *range(246, 385, 6)], unit="h")
    for member in MEMBERS:
        path = run / "parquets" / f"{member}_df.parquet"
        digest.update(path.read_bytes())
        frame = pd.read_parquet(path)
        if not np.array_equal(frame.index.to_numpy(), times.to_numpy()) or not np.isfinite(
            frame.iloc[1:][list(model.mfs["ozone"])].to_numpy(dtype=float)
        ).all():
            raise ValueError(f"Incomplete activation grid for {member}: {frame.index}, expected {times}")
        frames[member] = project(frame, model, table)
    control = products(root / "basinwx_export", stamp, "Clyfar v" + info["clyfar_version"])
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        daily = {m: compute_local_daily_max(df) for m, df in frames.items()}
        export_all_products(daily, init, tmp, clyfar_df_dict=frames, upload=False)
        candidate = products(Path(tmp), stamp, "Clyfar " + CANDIDATE)
    for key in ("possibilityDocs", "scenarioDocs"):
        for member, a, b in zip(MEMBERS, control[key], candidate[key]):
            if any(d["metadata"]["init_datetime"] != init.isoformat() + "Z" or
                   d["metadata"]["member"] != member for d in (a, b)):
                raise ValueError("Unpaired member or cycle")
            if a["forecast_dates"] != b["forecast_dates"] or a.get("heatmap") != b.get("heatmap"):
                raise ValueError("Category or date mismatch")
    days = control["scenarioDocs"][0]["forecast_dates"]
    payload = dict(
        schema="clyfar.background.v1", stamp=stamp, init=init.isoformat() + "Z",
        candidate=CANDIDATE, operational=info["clyfar_version"], commit=info["code_commit"],
        inputSha256=digest.hexdigest(), lookupSha256=table.sha256,
        projectionSha256=hashlib.sha256(Path(__file__).read_bytes()
                                        + Path(__file__).resolve().parents[1].joinpath("fis/seasonal.py").read_bytes()).hexdigest(),
        trainingCutoff=table.cutoff.isoformat(),
        centers=[table.days[d[5:]]["center_ppb"] for d in days],
        windows=[table.days[d[5:]]["window_days"] for d in days],
        control=control, experiment=candidate,
    )
    out = output / f"{PREFIX}{stamp}.json"
    out.write_text(json.dumps(payload, allow_nan=False, separators=(",", ":")) + "\n")
    print(out, out.stat().st_size, "bytes", "31 paired members", len(days), "days")
    return out


def upload_dev(path):
    """One HTTPS destination. Never inherit operational fan-out or follow redirects."""
    if not re.fullmatch(PREFIX + r"\d{8}_(00|06|12|18)00Z\.json", path.name):
        raise ValueError("Invalid pilot filename")
    content = path.read_bytes()
    headers = {"x-api-key": os.environ["DATA_UPLOAD_API_KEY"], "x-client-hostname": socket.getfqdn()}
    reply = requests.post(DEV + "/api/upload/forecasts", headers=headers,
                          files={"file": (path.name, content, "application/json")},
                          timeout=(5, 30), allow_redirects=False)
    if reply.status_code != 200:
        raise RuntimeError(f"Dev upload failed ({reply.status_code})")
    url = DEV + "/api/static/forecasts/" + path.name
    check = requests.get(url, timeout=(5, 30), allow_redirects=False)
    if check.status_code != 200 or check.content != content:
        raise RuntimeError("Dev readback did not match")
    print("Verified", url, hashlib.sha256(content).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("init", type=lambda value: datetime.strptime(value, "%Y%m%d%H"))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--lookup", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--upload-dev", action="store_true")
    args = parser.parse_args()
    path = build(args.root, args.init, args.lookup, args.output)
    if args.upload_dev:
        upload_dev(path)
