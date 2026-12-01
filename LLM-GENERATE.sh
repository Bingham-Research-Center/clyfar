#!/bin/bash
# Wrapper to render the Clyfar LLM prompt and send it to an LLM CLI.
# Usage:
#   ./LLM-GENERATE.sh YYYYMMDDHH
#   ./LLM-GENERATE.sh YYYYMMDD_HHMMZ
#
# Environment variables:
#   LLM_RENDER_PROMPT   (default 1)  - if set to 1, re-render the prompt file first
#   LLM_QA_FILE         - optional Q&A markdown passed to demo_llm_forecast_template.py
#   FFION_VERSION       - optional Ffion version override for fixed reforecasts
#   FFION_MANIFEST      - optional explicit Ffion manifest path
#   FFION_CHECKOUT      - absolute path to a pinned standalone brc-ffion checkout
#   CLYFAR_JSON_TESTS_ROOT - optional CASE root override for isolated replays
#   LLM_PROMPT_TEMPLATE - optional path to override templates/llm/prompt_body.md
#   LLM_OUTPUT_BASENAME - prefix for the LLM output file (default LLM-OUTLOOK)
#   LLM_CLI_COMMAND     - full shell command to run (reads prompt from STDIN)
#   LLM_CLI_BIN         - CLI binary name if LLM_CLI_COMMAND is unset (default claude)
#   LLM_CLI_ARGS        - arguments for LLM_CLI_BIN (space-separated; for complex quoting use LLM_CLI_COMMAND)
#
# PRODUCTION: Use DEFAULT path (do not set LLM_CLI_COMMAND)
#   Default uses: claude -p --model opus --allowedTools Read,Glob,Grep
#   WARNING: LLM_CLI_COMMAND is for debugging only; it causes meta-response failures

set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 YYYYMMDDHH | YYYYMMDD_HHMMZ" >&2
  exit 1
fi

INIT="$1"
RENDER_PROMPT="${LLM_RENDER_PROMPT:-1}"
QA_FILE="${LLM_QA_FILE:-}"
FFION_MANIFEST="${FFION_MANIFEST:-${LLM_FFION_MANIFEST:-}}"
PROMPT_TEMPLATE="${LLM_PROMPT_TEMPLATE:-}"
OUTPUT_BASENAME="${LLM_OUTPUT_BASENAME:-LLM-OUTLOOK}"
CLI_COMMAND="${LLM_CLI_COMMAND:-}"
CLI_BIN="${LLM_CLI_BIN:-claude}"
CLI_ARGS="${LLM_CLI_ARGS:-}"
SKIP_BASHRC="${LLM_SKIP_BASHRC:-0}"
SKIP_UPLOAD="${LLM_SKIP_UPLOAD:-0}"
PYTHON_BIN="${PYTHON:-python}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Auto-source ~/.bashrc_basinwx for API key if not already set (ad-hoc runs)
if [[ "$SKIP_BASHRC" != "1" && -z "${DATA_UPLOAD_API_KEY:-}" && -f ~/.bashrc_basinwx ]]; then
  echo "Sourcing ~/.bashrc_basinwx for API credentials..."
  source ~/.bashrc_basinwx
fi

# Ensure ~/.local/bin is in PATH (claude CLI location)
export PATH="$HOME/.local/bin:$PATH"

normalise_init() {
  local raw="$1"
  if [[ "$raw" == *_*Z ]]; then
    echo "$raw"
    return
  fi
  if [[ "${#raw}" -eq 10 && "$raw" =~ ^[0-9]+$ ]]; then
    local date="${raw:0:8}"
    local hour="${raw:8:2}"
    echo "${date}_${hour}00Z"
    return
  fi
  echo "Unrecognised init format: $raw" >&2
  exit 1
}

NORM_INIT="$(normalise_init "$INIT")"
DATE_PART="${NORM_INIT:0:8}"
HOUR_PART="${NORM_INIT:9:4}"
JSON_TESTS_ROOT="${CLYFAR_JSON_TESTS_ROOT:-${LLM_JSON_TESTS_ROOT:-$SCRIPT_DIR/data/json_tests}}"
JSON_TESTS_ROOT="$(realpath -m -- "$JSON_TESTS_ROOT")"
export CLYFAR_JSON_TESTS_ROOT="$JSON_TESTS_ROOT"
CASE_DIR="$JSON_TESTS_ROOT/CASE_${DATE_PART}_${HOUR_PART}Z"
PROMPT_PATH="$CASE_DIR/llm_text/forecast_prompt_${NORM_INIT}.md"
OUTPUT_PATH="$CASE_DIR/llm_text/${OUTPUT_BASENAME}-${NORM_INIT}.md"

if [[ ! -d "$CASE_DIR" ]]; then
  echo "Case directory not found: $CASE_DIR" >&2
  echo "Run scripts/run_case_pipeline.py or sync CASE folders first." >&2
  exit 1
fi

# Generate clustering summary if not present (for ensemble structure context)
CLUSTERING_FILE="$CASE_DIR/forecast_clustering_summary_${NORM_INIT}.json"
if [[ ! -f "$CLUSTERING_FILE" ]]; then
  echo "Generating clustering summary for $NORM_INIT..."
  if "$PYTHON_BIN" scripts/generate_clustering_summary.py --case-dir "$CASE_DIR" 2>/dev/null; then
    echo "  Created: $CLUSTERING_FILE"
  else
    echo "  Warning: Could not generate clustering summary (non-fatal)"
  fi
fi

publish_outlook() {
  if [[ "$SKIP_UPLOAD" == "1" ]]; then
    echo "Skipping outlook upload (LLM_SKIP_UPLOAD=1)"
    echo "STATUS_LLM_UPLOAD_PDF=SKIPPED init=$NORM_INIT reason=LLM_SKIP_UPLOAD"
    echo "STATUS_LLM_UPLOAD_MARKDOWN=SKIPPED init=$NORM_INIT reason=LLM_SKIP_UPLOAD"
  elif [[ -n "${DATA_UPLOAD_API_KEY:-}" ]]; then
    if "$PYTHON_BIN" -c "from export.to_basinwx import upload_outlook_to_basinwx; import sys; sys.exit(0 if upload_outlook_to_basinwx(sys.argv[1]) else 1)" "$PDF_PATH"; then
      echo "PDF uploaded to BasinWx"
      echo "STATUS_LLM_UPLOAD_PDF=SUCCESS init=$NORM_INIT path=$PDF_PATH"
    else
      echo "Warning: PDF upload failed (non-fatal)" >&2
      echo "ALERT_LLM_UPLOAD_PDF_FAILED init=$NORM_INIT path=$PDF_PATH" >&2
      echo "STATUS_LLM_UPLOAD_PDF=FAILED init=$NORM_INIT path=$PDF_PATH" >&2
    fi
    if "$PYTHON_BIN" -c "from export.to_basinwx import upload_outlook_to_basinwx; import sys; sys.exit(0 if upload_outlook_to_basinwx(sys.argv[1]) else 1)" "$OUTPUT_PATH"; then
      echo "Markdown uploaded to BasinWx"
      echo "STATUS_LLM_UPLOAD_MARKDOWN=SUCCESS init=$NORM_INIT path=$OUTPUT_PATH"
    else
      echo "Warning: Markdown upload failed (non-fatal)" >&2
      echo "ALERT_LLM_UPLOAD_MARKDOWN_FAILED init=$NORM_INIT path=$OUTPUT_PATH" >&2
      echo "STATUS_LLM_UPLOAD_MARKDOWN=FAILED init=$NORM_INIT path=$OUTPUT_PATH" >&2
    fi
  else
    echo "Skipping outlook upload (DATA_UPLOAD_API_KEY not set)"
    echo "STATUS_LLM_UPLOAD_PDF=SKIPPED init=$NORM_INIT reason=missing_api_key"
    echo "STATUS_LLM_UPLOAD_MARKDOWN=SKIPPED init=$NORM_INIT reason=missing_api_key"
  fi
}

if [[ -n "${FFION_CHECKOUT:-}" ]]; then
  if [[ "$FFION_CHECKOUT" != /* || ! -f "$FFION_CHECKOUT/ffion/__main__.py" ]] ||
      ! ffion_commit="$(git -C "$FFION_CHECKOUT" rev-parse HEAD)"; then
    echo "ALERT_LLM_BACKEND_FAILED init=$NORM_INIT reason=invalid_ffion_checkout" >&2
    exit 1
  fi

  ffion_args=(run "$NORM_INIT" --cases-root "$JSON_TESTS_ROOT"
    --max-retries "${LLM_MAX_RETRIES:-1}" --caller-publishes)
  if [[ -n "$FFION_MANIFEST" ]]; then
    if [[ "$FFION_MANIFEST" != "~/"* ]]; then
      FFION_MANIFEST="$(realpath -m -- "$FFION_MANIFEST")"
    fi
    ffion_args+=(--manifest "$FFION_MANIFEST")
  fi
  for setting in LLM_QA_FILE LLM_BIAS_FILE LLM_PROMPT_TEMPLATE; do
    value="${!setting:-}"
    if [[ -n "$value" && "$value" != "~/"* ]]; then
      export "$setting=$(realpath -m -- "$value")"
    fi
  done

  echo "STATUS_LLM_BACKEND=EXTERNAL init=$NORM_INIT commit=$ffion_commit"
  result=0
  (cd "$FFION_CHECKOUT" && "$PYTHON_BIN" -m ffion "${ffion_args[@]}") || result=$?
  case "$result" in
    0)
      PDF_PATH="${OUTPUT_PATH%.md}.pdf"
      if [[ ! -s "$OUTPUT_PATH" || ! -s "$PDF_PATH" ]]; then
        echo "ALERT_LLM_BACKEND_FAILED init=$NORM_INIT reason=missing_outlook_artifact" >&2
        exit 1
      fi
      publish_outlook
      ;;
    3) ;;  # PDF failed. Preserve legacy nonfatal behavior and skip publication.
    *) exit "$result" ;;
  esac
  exit 0
fi

echo "STATUS_LLM_GENERATION=START init=$NORM_INIT"

# Warn if Q&A context is active
if [[ -n "$QA_FILE" ]]; then
  echo ""
  echo ">>> Q&A CONTEXT ACTIVE: $QA_FILE"
  echo ">>> Notes from this file will be used only where relevant."
  echo ""
fi

if [[ "$RENDER_PROMPT" == "1" ]]; then
  cmd=("$PYTHON_BIN" scripts/demo_llm_forecast_template.py "$NORM_INIT")
  if [[ -n "$QA_FILE" ]]; then
    cmd+=(--qa-file "$QA_FILE")
  fi
  if [[ -n "$FFION_MANIFEST" ]]; then
    cmd+=(--ffion-manifest "$FFION_MANIFEST")
  fi
  if [[ -n "$PROMPT_TEMPLATE" ]]; then
    cmd+=(--prompt-template "$PROMPT_TEMPLATE")
  fi
  echo "Rendering prompt via: ${cmd[*]}"
  if ! "${cmd[@]}"; then
    echo "ALERT_LLM_PROMPT_RENDER_FAILED init=$NORM_INIT" >&2
    echo "STATUS_LLM_GENERATION=FAILED init=$NORM_INIT reason=prompt_render_failed" >&2
    exit 1
  fi
fi

if [[ ! -f "$PROMPT_PATH" ]]; then
  echo "Prompt file not found: $PROMPT_PATH" >&2
  echo "ALERT_LLM_PROMPT_MISSING init=$NORM_INIT path=$PROMPT_PATH" >&2
  echo "STATUS_LLM_GENERATION=FAILED init=$NORM_INIT reason=prompt_missing" >&2
  exit 1
fi

mkdir -p "$(dirname "$OUTPUT_PATH")"
ARCHIVE_DIR="$(dirname "$OUTPUT_PATH")/archive"
mkdir -p "$ARCHIVE_DIR"
echo "Canonical LLM output path: $OUTPUT_PATH"
echo "Using temp attempt files; canonical file is replaced only after validation passes."

# Retry configuration (override with LLM_MAX_RETRIES env var)
# Default 1 (no retry) to keep SLURM jobs predictable; set higher for ad-hoc runs
MAX_RETRIES="${LLM_MAX_RETRIES:-1}"
RETRY_DELAY=30  # seconds between retries

# Check CLI availability once before the retry loop
if [[ -z "$CLI_COMMAND" ]]; then
  if ! command -v "$CLI_BIN" >/dev/null 2>&1; then
    echo "CLI binary not found: $CLI_BIN (set LLM_CLI_COMMAND or LLM_CLI_BIN)" >&2
    echo "Hint: ensure ~/.local/bin is in PATH" >&2
    exit 1
  fi
fi

# Validation: detect meta-responses and incomplete output
validate_llm_output() {
  local file="$1"
  local errors=()

  [[ ! -f "$file" || ! -s "$file" ]] && errors+=("Empty/missing output")

  local lines
  lines=$(wc -l < "$file")
  [[ "$lines" -lt 50 ]] && errors+=("Too short: $lines lines (expected 50+)")

  local block_alerts=0
  for key in AlertLevel_D1_5 AlertLevel_D6_10 AlertLevel_D11_15; do
    if grep -q "^${key}:" "$file"; then
      block_alerts=$((block_alerts + 1))
    fi
  done
  if [[ "$block_alerts" -eq 0 ]]; then
    grep -q "^AlertLevel:" "$file" || errors+=("Missing AlertLevel:")
  elif [[ "$block_alerts" -ne 3 ]]; then
    errors+=("Missing block AlertLevel(s)")
  fi

  local block_conf=0
  for key in Confidence_D1_5 Confidence_D6_10 Confidence_D11_15; do
    if grep -q "^${key}:" "$file"; then
      block_conf=$((block_conf + 1))
    fi
  done
  if [[ "$block_conf" -eq 0 ]]; then
    grep -q "^Confidence:" "$file" || errors+=("Missing Confidence:")
  elif [[ "$block_conf" -ne 3 ]]; then
    errors+=("Missing block Confidence(s)")
  fi
  grep -q "## Days 1" "$file" || errors+=("Missing 'Days 1-5' section")

  # Meta-response detection
  if grep -qiE "I've completed|Would you like me|The key findings|ready for publication|save this to a file" "$file"; then
    errors+=("META-RESPONSE detected (LLM described task instead of completing it)")
  fi

  if [[ ${#errors[@]} -gt 0 ]]; then
    echo "----------------------------------------" >&2
    echo "LLM OUTPUT VALIDATION FAILED" >&2
    echo "----------------------------------------" >&2
    printf "  - %s\n" "${errors[@]}" >&2
    echo "----------------------------------------" >&2
    return 1
  fi
  echo "Validation passed: $lines lines, all markers present"
  return 0
}

archive_attempt_output() {
  local src="$1"
  local reason="$2"
  [[ ! -f "$src" ]] && return 0

  local ts
  ts="$(date +%s)"
  local base
  base="$(basename "$OUTPUT_PATH" .md)"
  local dst="$ARCHIVE_DIR/${base}_${reason}_${ts}.md"
  cp "$src" "$dst"
  echo "Archived failed output to: $dst"
}

# Retry loop: invoke LLM, post-process, validate
LLM_SUCCEEDED=false
for attempt in $(seq 1 "$MAX_RETRIES"); do
  echo ""
  echo "=== LLM attempt $attempt of $MAX_RETRIES ==="
  ATTEMPT_OUTPUT="$ARCHIVE_DIR/.$(basename "$OUTPUT_PATH").attempt${attempt}.tmp"
  ATTEMPT_STDERR="$ARCHIVE_DIR/.$(basename "$OUTPUT_PATH").attempt${attempt}.stderr.tmp"
  rm -f "$ATTEMPT_OUTPUT"
  rm -f "$ATTEMPT_STDERR"

  # Invoke LLM CLI
  CLI_OK=true
  CLI_STATUS=0
  if [[ -n "$CLI_COMMAND" ]]; then
    echo "Running custom CLI command: $CLI_COMMAND"
    set +e
    bash -lc "cd '$JSON_TESTS_ROOT' && $CLI_COMMAND --add-dir ." < "$PROMPT_PATH" > "$ATTEMPT_OUTPUT" 2> "$ATTEMPT_STDERR"
    CLI_STATUS=$?
    set -e
    if [[ $CLI_STATUS -ne 0 ]]; then
      echo "LLM CLI command failed (attempt $attempt, exit $CLI_STATUS)." >&2
      CLI_OK=false
    fi
  else
    # shellcheck disable=SC2206
    CLI_EXTRA=($CLI_ARGS)
    # Timeout prevents hangs in batch environments (10 min should be plenty)
    LLM_TIMEOUT="${LLM_TIMEOUT:-600}"
    echo "Running ${CLI_BIN} -p --model opus --allowedTools Read,Glob,Grep --permission-mode default --add-dir $JSON_TESTS_ROOT ${CLI_EXTRA[*]} (timeout ${LLM_TIMEOUT}s)"
    set +e
    timeout "$LLM_TIMEOUT" "$CLI_BIN" -p --model opus \
        --allowedTools "Read,Glob,Grep" \
        --permission-mode default \
        --add-dir "$JSON_TESTS_ROOT" \
        "${CLI_EXTRA[@]}" < "$PROMPT_PATH" > "$ATTEMPT_OUTPUT" 2> "$ATTEMPT_STDERR"
    CLI_STATUS=$?
    set -e
    if [[ $CLI_STATUS -ne 0 ]]; then
      if [[ $CLI_STATUS -eq 124 ]]; then
        echo "LLM CLI invocation timed out after ${LLM_TIMEOUT}s (attempt $attempt)." >&2
      else
        echo "LLM CLI invocation failed (attempt $attempt, exit $CLI_STATUS)." >&2
      fi
      CLI_OK=false
    fi
  fi

  if [[ "$CLI_OK" == false ]]; then
    if [[ -s "$ATTEMPT_STDERR" ]]; then
      echo "LLM CLI stderr (attempt $attempt):" >&2
      sed -n '1,80p' "$ATTEMPT_STDERR" >&2
    fi
    if [[ -s "$ATTEMPT_OUTPUT" ]]; then
      archive_attempt_output "$ATTEMPT_OUTPUT" "cli_failed"
    fi
    if [[ -s "$ATTEMPT_STDERR" ]]; then
      archive_attempt_output "$ATTEMPT_STDERR" "cli_stderr"
    fi
    rm -f "$ATTEMPT_OUTPUT"
    rm -f "$ATTEMPT_STDERR"
    if [[ $attempt -lt $MAX_RETRIES ]]; then
      echo "Retrying in ${RETRY_DELAY}s..."
      sleep "$RETRY_DELAY"
      continue
    fi
    echo "All $MAX_RETRIES LLM attempts failed (CLI error)." >&2
    echo "ALERT_LLM_GENERATION_FAILED init=$NORM_INIT reason=cli_error attempts=$MAX_RETRIES" >&2
    echo "STATUS_LLM_GENERATION=FAILED init=$NORM_INIT reason=cli_error" >&2
    exit 1
  fi

  # Post-process: ensure output starts with "---" (strip any LLM preamble)
  if [[ -f "$ATTEMPT_OUTPUT" && -s "$ATTEMPT_OUTPUT" ]]; then
    first_line=$(head -1 "$ATTEMPT_OUTPUT")
    if [[ "$first_line" != "---" ]]; then
      if grep -q "^---$" "$ATTEMPT_OUTPUT"; then
        sed -i '1,/^---$/{/^---$/!d}' "$ATTEMPT_OUTPUT"
        echo "Post-processed: stripped preamble before first '---'"
      else
        sed -i '1i---' "$ATTEMPT_OUTPUT"
        echo "Post-processed: prepended '---' (was missing)"
      fi
    fi
  fi

  # Validate
  if [[ -f "$ATTEMPT_OUTPUT" ]] && validate_llm_output "$ATTEMPT_OUTPUT"; then
    echo "Running replay validator before promoting canonical markdown..."
    if "$PYTHON_BIN" scripts/validate_llm_outlook.py "$ATTEMPT_OUTPUT"; then
      mv "$ATTEMPT_OUTPUT" "$OUTPUT_PATH"
      LLM_SUCCEEDED=true
      break
    fi
    echo "Replay validator failed; not promoting canonical markdown." >&2
  fi

  # Archive failed validation output
  if [[ -s "$ATTEMPT_OUTPUT" ]]; then
    archive_attempt_output "$ATTEMPT_OUTPUT" "validation_failed"
  fi
  rm -f "$ATTEMPT_OUTPUT"
  rm -f "$ATTEMPT_STDERR"

  if [[ $attempt -lt $MAX_RETRIES ]]; then
    echo "Retrying in ${RETRY_DELAY}s..."
    sleep "$RETRY_DELAY"
  fi
done

if [[ "$LLM_SUCCEEDED" == false ]]; then
  echo "========================================" >&2
  echo "All $MAX_RETRIES LLM attempts failed validation." >&2
  echo "Manual retry: ./LLM-GENERATE.sh $INIT" >&2
  echo "========================================" >&2
  echo "ALERT_LLM_GENERATION_FAILED init=$NORM_INIT reason=validation_failed attempts=$MAX_RETRIES" >&2
  echo "STATUS_LLM_GENERATION=FAILED init=$NORM_INIT reason=validation_failed" >&2
  exit 2
fi

echo "STATUS_LLM_GENERATION=SUCCESS init=$NORM_INIT outlook=$OUTPUT_PATH"

# Add texlive to PATH for PDF generation
# Note: CHPC module system has broken libreadline.so.6 dependency,
# so we add texlive bin directory directly to PATH.
# Pandoc 3.8+ is installed via conda in clyfar-nov2025 environment.
TEXLIVE_BIN="/uufs/chpc.utah.edu/sys/installdir/texlive/2022/bin/x86_64-linux"
if [[ -d "$TEXLIVE_BIN" ]]; then
  export PATH="$TEXLIVE_BIN:$PATH"
fi

# Generate PDF from the outlook markdown
if [[ -f "$OUTPUT_PATH" && -s "$OUTPUT_PATH" ]]; then
  PDF_PATH="${OUTPUT_PATH%.md}.pdf"
  if "$SCRIPT_DIR/scripts/outlook_to_pdf.sh" "$OUTPUT_PATH" "$PDF_PATH"; then
    echo "PDF generated: $PDF_PATH"
    echo "STATUS_LLM_PDF_GENERATION=SUCCESS init=$NORM_INIT pdf=$PDF_PATH"
    # Upload PDF and markdown to BasinWx API
    publish_outlook
  else
    echo "Warning: PDF generation failed (non-fatal)" >&2
    echo "ALERT_LLM_PDF_GENERATION_FAILED init=$NORM_INIT pdf=$PDF_PATH" >&2
    echo "STATUS_LLM_PDF_GENERATION=FAILED init=$NORM_INIT pdf=$PDF_PATH" >&2
    echo "STATUS_LLM_UPLOAD_PDF=SKIPPED init=$NORM_INIT reason=pdf_generation_failed" >&2
    echo "STATUS_LLM_UPLOAD_MARKDOWN=SKIPPED init=$NORM_INIT reason=pdf_generation_failed" >&2
  fi
fi

echo "Done."
