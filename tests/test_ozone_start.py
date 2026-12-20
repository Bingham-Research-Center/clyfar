import json

from preprocessing.ozone_start import ozone_start


def test_same_hour_provenance_and_issue_time(tmp_path):
    file = tmp_path / "snapshot.json"
    init = "2026-12-19 18:00"
    doc = dict(product="ozone_week", units={"ozone": "ppb"}, source="Synoptic time series",
               generated_at="2026-12-19T17:42Z", hours=["2026-12-19T16:00Z", "2026-12-19T17:00Z"],
               stations=[dict(stid="QRS", ozone=[12, 16]), dict(stid="QV4", ozone=[20, 24]),
                         dict(stid="QHW", ozone=[80, 90])])

    def check(**changes):
        file.write_text(json.dumps({**doc, **changes}))
        return ozone_start(file, init)

    assert ozone_start(file, init)["ppb"] is None
    assert check()["ppb"] == 20.
    assert check(generated_at="2026-12-19T18:01Z")["ppb"] is None
    assert check(units={"ozone": "ppm"})["ppb"] is None
    assert check(stations=doc["stations"][:1]*2)["ppb"] is None
    assert check(hours=["2026-12-19T12:00Z", "2026-12-19T13:00Z"])["ppb"] is None
    doc["stations"][0]["ozone"][1] = None
    assert check()["age_hours"] == 2
    doc["stations"][1]["ozone"][0] = 999
    assert check()["ppb"] is None
