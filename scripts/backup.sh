#!/bin/bash
# Daily backup to Wasabi.
#
# Dumps postgres, mirrors every authoritative MinIO bucket, and mirrors the
# host-side project-images, reference-images and sparrow-receiver
# directories. No .env, no Redis, no model weights (those are regenerable).
#
# Retention. A bucket lifecycle rule expires old versions of every object 90
# days after they were replaced or deleted. The dumps need one more step:
# each night writes a new dated name, so a dump is never an "old version" and
# the rule alone would keep every dump forever. This script deletes dumps
# older than DUMP_RETENTION_DAYS, which turns them into old versions, and the
# rule removes them 90 days later. A deleted database record is gone from the
# backup within 180 days, a deleted file within 90.
#
# Scheduled by ansible at 02:00 UTC. Run manually for testing.

set -euo pipefail

APP_DIR="/opt/addaxai-connect"
DUMP_RETENTION_DAYS=90
LOG_PREFIX() { date -u +'%Y-%m-%d %H:%M:%S UTC'; }
log()  { echo "[$(LOG_PREFIX)] $*"; }

cd "$APP_DIR"
START_EPOCH="$(date +%s)"

# Load the vars we need from .env without using `source`. `source .env` breaks
# on values with unquoted spaces (e.g. a sender name in MAIL_FROM like
# "AddaxAI Connect <connect@example.org>"), which is valid for docker-compose
# but not for bash. Loaded before the skip-guards because we need
# REDIS_PASSWORD to write the "skipped" status to Redis on guard trip.
env_get() { grep -E "^$1=" .env | head -1 | cut -d= -f2-; }

BACKUP_ENABLED="$(env_get BACKUP_ENABLED)"
BACKUP_ENDPOINT="$(env_get BACKUP_ENDPOINT)"
BACKUP_BUCKET="$(env_get BACKUP_BUCKET)"
BACKUP_ACCESS_KEY="$(env_get BACKUP_ACCESS_KEY)"
BACKUP_SECRET_KEY="$(env_get BACKUP_SECRET_KEY)"
BACKUP_HOST_PREFIX="$(env_get BACKUP_HOST_PREFIX)"
POSTGRES_USER="$(env_get POSTGRES_USER)"
POSTGRES_DB="$(env_get POSTGRES_DB)"
MINIO_ROOT_USER="$(env_get MINIO_ROOT_USER)"
MINIO_ROOT_PASSWORD="$(env_get MINIO_ROOT_PASSWORD)"
REDIS_PASSWORD="$(env_get REDIS_PASSWORD)"

if [ "${BACKUP_ENABLED:-false}" != "true" ]; then
  log "BACKUP_ENABLED is not true; skipping"
  exit 0
fi

redis_set_status() {
  # Write status to Redis so /api/health/services can surface it AND so the
  # daily infra-alert at 03:00 UTC knows the backup state. Statuses:
  #   ok       - completed successfully
  #   error    - failed mid-run (trapped from ERR)
  #   skipped  - the script bailed deliberately (restore lock, fresh server)
  local status="$1"
  local error_msg="${2:-}"
  local now_iso duration payload
  now_iso="$(date -u +'%Y-%m-%dT%H:%M:%S+00:00')"
  duration="$(( $(date +%s) - START_EPOCH ))"
  if [ -n "$error_msg" ]; then
    payload=$(printf '{"status":"%s","timestamp":"%s","duration_s":%d,"error":"%s"}' \
      "$status" "$now_iso" "$duration" "${error_msg//\"/\\\"}")
  else
    payload=$(printf '{"status":"%s","timestamp":"%s","duration_s":%d}' \
      "$status" "$now_iso" "$duration")
  fi
  # 3-day TTL: if no backup runs for 3 days, key disappears and health flips.
  docker compose exec -T redis redis-cli -a "$REDIS_PASSWORD" \
    SET backup:last_run "$payload" EX 259200 > /dev/null 2>&1 || true
}

# Self-guard: restore.sh drops a .restore-in-progress file while it runs. Skip
# this backup if it's there (and fresh) so we don't mirror a half-restored
# state over the good remote backup. Ignore the lock if it's stale (>6 h),
# which means restore.sh probably died without cleaning up.
LOCK_FILE="$APP_DIR/.restore-in-progress"
if [ -f "$LOCK_FILE" ]; then
  lock_age_s=$(( $(date +%s) - $(stat -c %Y "$LOCK_FILE") ))
  if [ "$lock_age_s" -lt 21600 ]; then
    log "restore in progress (lock ${lock_age_s}s old); skipping backup"
    redis_set_status "skipped" "restore in progress (lock ${lock_age_s}s old)"
    exit 0
  fi
  log "WARNING: ignoring stale restore lock at $LOCK_FILE (${lock_age_s}s old)"
fi

# Fresh-server guard: ansible app-deploy drops .fresh-server on first
# provision. Skip backups for 24 h after that so a nightly cron cannot
# overwrite the good remote backup while the operator is still getting
# around to running restore.sh. `touch` the file manually to extend the
# quiet period; `rm` it to force backups to resume.
FRESH_FILE="$APP_DIR/.fresh-server"
if [ -f "$FRESH_FILE" ]; then
  fresh_age_s=$(( $(date +%s) - $(stat -c %Y "$FRESH_FILE") ))
  if [ "$fresh_age_s" -lt 86400 ]; then
    log "server freshly provisioned (${fresh_age_s}s ago); skipping backup for first 24h"
    redis_set_status "skipped" "server freshly provisioned (${fresh_age_s}s ago); backups paused for first 24h"
    exit 0
  fi
fi

HOST="${BACKUP_HOST_PREFIX:-$(hostname)}"
DATE="$(date -u +%F)"
BUCKET="$BACKUP_BUCKET"

on_error() {
  local line=$1
  local msg="backup failed at line $line"
  log "ERROR: $msg"
  redis_set_status "error" "$msg"
  exit 1
}
trap 'on_error $LINENO' ERR

log "Starting backup to wasabi://$BUCKET/$HOST/ (date=$DATE)"

# Register the backup-side Wasabi alias inside the minio container. Use a
# unique alias name so we don't collide with the existing cold-tier alias.
docker compose exec -T minio mc alias set backup-target \
  "$BACKUP_ENDPOINT" "$BACKUP_ACCESS_KEY" "$BACKUP_SECRET_KEY" > /dev/null

# Register the local MinIO alias so we can read from buckets.
docker compose exec -T minio mc alias set local \
  "http://localhost:9000" "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" > /dev/null

# Bucket setup. If the bucket already has a lifecycle rule, leave it alone.
# This lets multiple servers share the same backup bucket without rewriting
# the bucket-wide lifecycle config every night. The first run on a fresh
# bucket enables versioning and installs the 90-day noncurrent-version
# expiration rule. Every later run (on any host pointing at this bucket)
# sees the rule and skips.
# Capture first, then grep. With `set -o pipefail`, `mc ... | grep -q` fails
# whenever the listing is longer than grep needs: grep -q exits on the first
# match, mc dies on SIGPIPE, and the pipeline reports mc's failure. That sent
# every nightly run down the "first run" branch, which added one more rule
# each night (370 of them by August 2026) and needs bucket-level permissions
# a prefix-scoped key does not have.
EXISTING_RULES="$(docker compose exec -T minio mc ilm rule ls "backup-target/$BUCKET" 2>&1 || true)"
if grep -q Enabled <<< "$EXISTING_RULES"; then
  log "Backup bucket lifecycle already configured, skipping install"
else
  log "Configuring backup bucket: versioning + 90-day retention rule"
  docker compose exec -T minio mc version enable "backup-target/$BUCKET" > /dev/null
  docker compose exec -T minio mc ilm rule add \
    --noncurrentversion-expiration-days 90 \
    --expired-object-delete-marker \
    "backup-target/$BUCKET" > /dev/null
fi

log "Dumping postgres"
# --clean --if-exists makes the dump self-cleaning: DROP IF EXISTS before every
# CREATE, so `restore.sh` can pipe it into any state (empty or populated) without
# dropping the DB first. --no-owner and --no-privileges make the dump portable
# across DB users (e.g. restore runs with different password after a rebuild).
docker compose exec -T postgres pg_dump \
  --clean --if-exists --no-owner --no-privileges \
  -U "$POSTGRES_USER" "$POSTGRES_DB" \
  | gzip \
  | docker compose exec -T minio mc pipe "backup-target/$BUCKET/$HOST/postgres/$DATE.sql.gz"
log "Postgres dump uploaded"

# MinIO buckets. Live mirror into a single prefix; Wasabi versioning + the
# lifecycle rule (noncurrent-version-expiration 90 days) handles history.
# --skip-errors: keep going on per-object failures (e.g. a single corrupted
#   xl.meta on a thumbnail). mc still logs every error so the operator can
#   grep "<ERROR>" in logs/backup.log to see what was skipped.
# --retry: retry transient failures (network blips, Wasabi 5xx) once before
#   giving up on an object.
for MINIO_BUCKET in raw-images crops thumbnails project-images project-documents models; do
  log "Mirroring minio/$MINIO_BUCKET"
  docker compose exec -T minio mc mirror --overwrite --remove --skip-errors --retry \
    "local/$MINIO_BUCKET" "backup-target/$BUCKET/$HOST/minio/$MINIO_BUCKET" > /dev/null
done
log "All MinIO buckets mirrored"

# Host dirs, bind-mounted into the minio container at /host/*: the uploaded
# images, and the keys of the SPARROW units (empty on a server without them).
for HOST_DIR in project-images reference-images sparrow-receiver; do
  log "Mirroring host/$HOST_DIR"
  docker compose exec -T minio mc mirror --overwrite --remove --skip-errors --retry \
    "/host/$HOST_DIR" "backup-target/$BUCKET/$HOST/$HOST_DIR" > /dev/null
done
log "Host dirs mirrored"

# Last on purpose: tonight's dump and mirrors are already safe when this runs.
# With versioning on, this only writes a delete marker, which the per-server
# key is allowed to do; the lifecycle rule erases the version later.
log "Removing dumps older than $DUMP_RETENTION_DAYS days"
docker compose exec -T minio mc rm --recursive --force \
  --older-than "${DUMP_RETENTION_DAYS}d" \
  "backup-target/$BUCKET/$HOST/postgres/" > /dev/null
log "Old dumps removed"

redis_set_status "ok"
log "Backup complete in $(( $(date +%s) - START_EPOCH ))s"
