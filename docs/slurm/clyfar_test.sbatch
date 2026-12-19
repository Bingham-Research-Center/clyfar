#!/bin/bash
#SBATCH --job-name=clyfar-smoke
#SBATCH --account=notchpeak-shared-short
#SBATCH --partition=notchpeak-shared-short
#SBATCH --time=00:45:00
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --output=/uufs/chpc.utah.edu/common/home/%u/logs/basinwx/clyfar_smoke_%j.out
#SBATCH --error=/uufs/chpc.utah.edu/common/home/%u/logs/basinwx/clyfar_smoke_%j.err

# Submit from the worktree root. Use a new scratch directory for every job.
set -eo pipefail
source "$HOME/software/pkg/miniforge3/etc/profile.d/conda.sh"
conda activate clyfar-nov2025
set -u
cd "$SLURM_SUBMIT_DIR"
export RUN_ROOT="/scratch/general/vast/$USER/clyfar/smoke/$SLURM_JOB_ID"
export NCPUS="$SLURM_CPUS_PER_TASK" NMEMBERS=2
export CLYFAR_ENABLE_UPLOAD=0 LLM_SKIP_UPLOAD=1 CLYFAR_SKIP_INTERNAL_EXPORT=0
export CLYFAR_INITIALISE_SNOW=0 CLYFAR_OZONE_MEMORY="${CLYFAR_OZONE_MEMORY:-0}"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
unset DATA_UPLOAD_API_KEY OVERWRITE DATA_ROOT FIG_ROOT PERFORMANCE_LOG PYTHON_BIN
unset CLYFAR_GEFS_DATA_ROOT CLYFAR_HERBIE_CACHE CLYFAR_PERFORMANCE_LOG MPLCONFIGDIR
echo "Clyfar $(git rev-parse HEAD)  memory=$CLYFAR_OZONE_MEMORY  $RUN_ROOT"
scripts/run_smoke.sh "${1:-2024010100}"
