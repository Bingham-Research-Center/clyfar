# Clyfar contributor guide

## Find the owner

- Clyfar owns the GEFS reductions, FIS, forecast products and CASE inputs. Start at `run_gefs_clyfar.py`, `fis/README.md` and `export/to_basinwx.py`.
- `../brc-ffion` owns Ffion logic, releases and numbering. Concurrent work there is common. Use an isolated review worktree and stage named files.
- `../preprint-clyfar-v0p9-five-winter` owns observation reduction, experimental comparisons, replay campaigns and scores. Pin the scorecard as described in `verif/README.md`. The historical evaluation branch in Clyfar is migration input.
- `../brc-tools` owns shared observation/NWP utilities and transport. `../ubair-website` owns ingestion and display. Durable reports belong in the project records and manuscripts.

## Change and verify the producer

- The season-start control in Clyfar 1.0.7 uses `fis/v0p9.py`. The FIS review selector defaults to `v0p9`. Select `1.1.0-rc.1` explicitly for the experiment. See `fis/README.md` for provenance. Science changes need an explicitly authorised treatment.
- For a human-issued outlook, start at “Write the official forecaster outlook” in `README.md`. BasinWx owns the authoring template and brc-tools handles the CHPC upload. For the generated narrative, use the Ffion bundle and the cutover procedure in `../brc-ffion/docs/MIGRATION.md`.
- Read `HIBERNATION.md` before seasonal operations and `README.md` for the upload-disabled two-member smoke. Run demanding jobs on Slurm. Check products and both job logs before accepting a run.
- Activate `clyfar-nov2025` using `~/software/pkg/miniforge3/etc/profile.d/conda.sh`. Run focused tests with `env PYTHONPATH=. pytest -q`; see `docs/TESTING.md`.
- Preserve spawn main guards, GEFS cache locking and Slurm initialisation anchoring. Replay resumes from a validated ledger success. Ffion completion requires its explicit stage markers.
- Keep run outputs, caches, figures, and logs outside Git. Preserve `data/geog/`. Use bounded inventories and the transfer procedure in `docs/STORAGE-GUIDE.md`.
- Use Uinta for the Basin and Uintah for civic names. Maintained references are indexed in `docs/README.md`.
