from datetime import datetime

import pandas as pd
import pytest

from fis.identity import CONTROL, forecast_metadata, producer_identity


def test_identity_survives_parquet_and_cannot_be_relabelled(tmp_path, monkeypatch):
    init = datetime(2026, 12, 1)
    monkeypatch.setenv("CLYFAR_VERSION", "99.0.0")
    identity = producer_identity(CONTROL, init)
    frame = pd.DataFrame({"ozone_50pc": [35.]})
    frame.attrs["clyfar_producer"] = identity
    path = tmp_path / "member.parquet"
    frame.to_parquet(path)
    restored = pd.read_parquet(path)
    metadata = forecast_metadata({"member": restored}, init)
    assert metadata["producer"]["fis_version"] == CONTROL
    assert metadata["producer"]["software_version"] != "99.0.0"
    assert metadata["producer"]["source_sha256"]["fis/v0p9.py"]
    with pytest.raises(ValueError, match="initialisation"):
        forecast_metadata({"member": restored}, datetime(2025, 12, 1))
    with pytest.raises(ValueError, match="Mixed"):
        forecast_metadata({"a": restored, "b": pd.DataFrame()}, init)
    assert "unknown" in forecast_metadata({"old": pd.DataFrame()}, init)["data_source"]
