# Operations and monitoring

Once your server is running, here is how to check that everything is healthy and diagnose issues.

Run the commands on this page on the server, in `/opt/addaxai-connect`. Some use a value from `.env`, like `$REDIS_PASSWORD`. Read those into your shell first:

```bash
cd /opt/addaxai-connect
for name in REDIS_PASSWORD MINIO_ROOT_USER MINIO_ROOT_PASSWORD BACKUP_BUCKET; do
  export "$name=$(grep "^$name=" .env | cut -d= -f2-)"
done
```

## System health page

The web interface has a built-in health page, System health in the account menu (server admins only). It checks connectivity to all infrastructure services (PostgreSQL, Redis, MinIO), verifies that the API and frontend are responding, and shows queue depth for each worker. The depth on the detection and classification rows includes images from an SD-card upload, so a large upload shows there as a backlog while the worker stays healthy.

![System health page](https://github.com/user-attachments/assets/c0708b35-a2b6-4c4a-8000-8c4022cde0b9)

If a service shows as unhealthy, check its logs (see below).

## Viewing logs

All services write structured JSON to stdout, captured by Docker. Use `docker compose logs` on the server to inspect them.

```bash
# View recent logs for a specific service
docker compose logs api --tail 50
docker compose logs ingestion --tail 50
docker compose logs detection --tail 50

# Follow logs in real time
docker compose logs -f api

# Follow all services at once
docker compose logs -f --tail 20
```

Each log entry includes a timestamp, service name, and log level. Most entries also carry correlation IDs (`image_id`, `request_id`, `user_id`) so you can trace a single image or request across services.

## Checking service status

```bash
# See which containers are running
docker compose ps

# Check if any container is restarting (sign of a crash loop)
docker compose ps | grep -i restarting
```

All services should show `Up` or `running`. If a container shows `Restarting` or `Exit`, check its logs.

## Monitoring the pipeline

Images flow through the pipeline in order: ingestion, detection, classification, notifications. If images are uploading but not appearing in the web interface, you can narrow down where they are stuck.

**Check queue depths** from the System health page, or from the command line:

```bash
# Check how many messages are waiting in each queue
docker compose exec redis redis-cli -a "$REDIS_PASSWORD" LLEN image-ingested
docker compose exec redis redis-cli -a "$REDIS_PASSWORD" LLEN detection-complete
docker compose exec redis redis-cli -a "$REDIS_PASSWORD" LLEN image-ingested-bulk
docker compose exec redis redis-cli -a "$REDIS_PASSWORD" LLEN detection-complete-bulk
docker compose exec redis redis-cli -a "$REDIS_PASSWORD" LLEN notification-events
docker compose exec redis redis-cli -a "$REDIS_PASSWORD" LLEN failed-jobs
```

A growing `image-ingested` queue means detection is falling behind or stuck. A growing `detection-complete` queue means classification is the bottleneck. The two `-bulk` queues hold the photos of an SD card upload, which wait until the camera photos are done. The `failed-jobs` queue collects messages that could not be processed after repeated failures.

## File management

The File management page (account menu in the top right, server admins only) shows rejected files and their rejection reasons. Common reasons: no matching camera profile, missing timestamp metadata, wrong file format, or file too large. Late duplicate means the camera sent a photo again after its first copy was already stored. If one camera shows many of them, the server does not wait long enough for the better copy, so [open an issue](https://github.com/PetervanLunteren/AddaxAI-Connect/issues). Click a file to see why it was rejected and what is in it: the photo, or the text of a daily report. The photo is shown without the privacy blur, and the server logs who looked at it. You can delete rejected files or move them back for reprocessing from this page. Reprocessing puts a file back on the path the camera uploaded it to, so it goes through ingestion exactly like a fresh upload.

When the server can read the camera ID from a rejected file (for example a missing date), the file also counts against that camera. Needs attention in the top bar shows the cameras that are rejecting files right now: their latest file was rejected and no good photo arrived since. It drops off Needs attention by itself with its first good photo. A camera that keeps rejecting stays there. The Rejected files filter on the Cameras page uses the same rule. The Cameras page also has an optional Rejected files column, off by default, with the number of rejected files of the last 7 days. The camera panel shows the same number on its Overview, and a Rejected tab with those recent files open and the older ones (everything still kept) collapsed below them. Every project member sees this; the pictures are blurred when the project hides people or vehicles. Files without a readable camera ID (no metadata, unknown camera model) only show on File management.

Rejected files are kept for 30 days and then deleted, from disk and from the count.

To get a message when a camera keeps rejecting files, add a camera alert rule of type Rejecting files on the notifications page. It is checked once a day together with the battery, SD card and silence rules, and only reports cameras that had at least the set number of rejected files in the last day and are still rejecting at that moment.

![File management page](https://github.com/user-attachments/assets/e1651680-7fce-4a27-8a21-10cb59e21408)

## Disk and storage

```bash
# Check disk usage on the server
df -h

# Check MinIO bucket sizes (from inside the container)
docker compose exec minio mc alias set local http://localhost:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD"
docker compose exec minio mc du local/raw-images
docker compose exec minio mc du local/crops
docker compose exec minio mc du local/thumbnails
```

## Cold storage tier

Older raw images can transition from local MinIO to a remote S3-compatible cold tier (Wasabi recommended) once on-disk `raw-images` exceeds a configurable budget. Reads stay on the same `raw-images` bucket; MinIO transparently fetches cold objects, so no application code changes. Thumbnails, crops, project documents, and models always stay hot.

Tiering is enabled when `COLD_TIER_ENABLED=true` in `.env`. Configure the cold-tier vars in `ansible/host_vars/<server>.yml` and re-run the playbook. Leave `cold_tier_enabled: false` to keep everything local.

Confirm the tier is registered and the ILM rule is installed:

```bash
docker compose exec minio mc alias set local http://localhost:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD"
docker compose exec minio mc admin tier ls local
docker compose exec minio mc ilm rule ls local/raw-images
```

Inspect a single object's tier. Look at the `Storage class` field; `STANDARD` is hot and the tier name (e.g. `WASABI_COLD`) is cold.

```bash
docker compose exec minio mc stat local/raw-images/<key>
```

Read the watchdog log. Each tick reports `hot=X GB, budget=Y GB` and, if over budget, how many objects were tagged for transition.

Only classified images move to the cold tier. During a large SD-card upload the disk can therefore stay over the budget until the images are processed. The budget is a target, not a limit. The health page reports a problem only when images were tagged and none of them reached the cold tier.

```bash
docker compose logs minio-tier-watchdog --tail 50
```

Change the budget by editing `cold_tier_hot_budget_gb` in `ansible/host_vars/<server>.yml`, re-running the playbook, and restarting the watchdog (`docker compose restart minio-tier-watchdog`).

Pause tiering with `docker compose stop minio-tier-watchdog`. Already-cold objects stay readable through the MinIO tier rule.

One-time Wasabi setup: create an account, create a bucket in your chosen region (e.g. Amsterdam is `eu-central-1`, endpoint `s3.eu-central-1.wasabisys.com`), create a bucket-scoped IAM key, fill the cold-tier vars.

## Automated backups

A host-side cron runs `scripts/backup.sh` daily at 02:00 UTC. The script dumps postgres, mirrors every authoritative MinIO bucket, and mirrors the host-side `data/project-images/`, `data/reference-images/` and `data/sparrow-receiver/` (the keys of SPARROW units) directories into a dedicated Wasabi bucket. Together with your ansible files on your local machine, this is everything needed to cold-start a replacement server.

Explicitly not backed up: `.env` (regenerated by ansible on restore), `data/redis/` (transient queue state), `models/` (re-downloaded on first worker boot), `uploads/` (FTPS staging), TLS certs (certbot regenerates).

### One-time Wasabi setup

1. Create a **new** Wasabi bucket in the same region as your cold-tier bucket (e.g. `addaxai-connect-backups-prod` in `eu-central-1`). Keep this separate from the cold-tier bucket so a compromise of one doesn't touch the other.
2. Create one IAM user per server with a policy locked to that server's prefix (`<domain_name>/`). One key per server means a leaked key exposes one server's data, not everyone's. Needed:
   - An explicit `Deny` for `s3:PutObject`, `s3:DeleteObject`, `s3:DeleteObjectVersion` and the tagging, ACL and restore actions with `NotResource` set to the server's own prefix in both buckets. Wasabi can let a key that may read an object also create a delete marker on it, and a Deny always wins, so this closes that regardless of what the Allow statements say.
   - `s3:ListBucket` and `s3:ListBucketVersions` on the bucket, with a condition `s3:prefix` like `<domain_name>/*` (and `<domain_name>`), so listing another server's folder is refused.
   - `s3:GetBucketLocation`, `s3:GetBucketVersioning`, `s3:GetLifecycleConfiguration`, `s3:ListBucketMultipartUploads` on the bucket. The script reads the lifecycle rule every night to decide whether setup is done.
   - `s3:GetObject`, `s3:GetObjectVersion`, `s3:PutObject`, `s3:DeleteObject`, `s3:AbortMultipartUpload`, `s3:ListMultipartUploadParts` on `<bucket>/<domain_name>/*`. `DeleteObject` is what `mc mirror --remove` uses; with versioning on it only writes a delete marker. Leave out `s3:DeleteObjectVersion` on purpose, so a stolen key cannot erase the 90-day history.
   - Only the very first run against a fresh bucket also needs `s3:PutBucketVersioning` and `s3:PutLifecycleConfiguration` on the bucket, to enable versioning and install the retention rule. Do that first run with a bucket-wide key, or set both up by hand in the Wasabi console, and keep the per-server keys without them.

   The cold-tier key gets the same shape on the cold-tier bucket, without the lifecycle actions.
3. Fill these ansible vars in `host_vars/<server>.yml`:
   ```
   backup_enabled: true
   backup_endpoint: "https://s3.eu-central-1.wasabisys.com"
   backup_bucket: "addaxai-connect-backups-prod"
   backup_region: "eu-central-1"
   backup_access_key: "..."
   backup_secret_key: "..."
   ```
4. Run `ansible-playbook -i inventory.yml playbook.yml --limit <server> --tags sync-config`, then `docker compose up -d --force-recreate` on the server. This writes the new `BACKUP_*` lines to `.env`, installs the daily cron, and restarts the containers with them.

Versioning and the 90-day retention lifecycle rule on the Wasabi bucket are applied automatically by `scripts/backup.sh` on its first run (and reconciled on every subsequent run). No manual `mc` commands needed.

### Verify the cron

Crontab entry: `crontab -l` should show `0 2 * * * cd /opt/addaxai-connect && bash scripts/backup.sh >> ...`.

System health page will show a `backup` row that flips to unhealthy if no successful run is recorded within 3 days.

### Manual test

```
ssh <server>
cd /opt/addaxai-connect
bash scripts/backup.sh
tail /opt/addaxai-connect/logs/backup.log
```

Then verify the bucket contents from the `minio` container:
```
docker compose exec minio mc ls backup-target/$BACKUP_BUCKET/<domain_name>/postgres/
docker compose exec minio mc du backup-target/$BACKUP_BUCKET/<domain_name>/minio/raw-images
```

### Restore from a backup

To spin up a new server from one of these backups, see the [restore guide](restore-guide.md). The restore script self-guards the 02:00 UTC cron via a lock file, so no manual toggling of `backup_enabled` is needed.

## Restarting services

```bash
# Restart a single service
docker compose restart detection

# Restart everything
docker compose down && docker compose up -d
```

Restarting a worker is safe. It will pick up where it left off since messages stay in the Redis queue until a worker acknowledges them.

### Making room for another species model

Each project picks a species model, and the classification worker keeps
every model it has used in memory until it restarts. When the create project
dialog says the server cannot take another model, free memory like this:

1. In the web app, delete the projects that use models nobody needs anymore.
   The dialog names the models that are loaded.
2. Restart the worker: `docker compose restart classification`. It comes back
   with only the models that projects still use.

If every loaded model is still in use, the choice is a smaller model or a
server with more memory. The dialog shows what the model needs and what is
free.

## Common issues

**Images uploading but not showing up:** check the ingestion logs and the File management page. Most likely a missing camera profile or missing metadata.

**Detection is slow or stuck:** check `docker compose logs detection --tail 20`. The detection worker processes one image at a time. If the queue is growing, the worker may have crashed. Restart it with `docker compose restart detection`. If it is only slow and the server mainly does bulk uploads, a GPU helps a lot, see `use_gpu` in the [deployment guide](deployment.md).

**Emails not sending:** check `docker compose logs notifications-email --tail 20`. Verify SMTP settings in `.env`. Some cloud providers block outbound SMTP ports by default (see the email tip at the end of the [deployment guide](deployment.md)).

**Telegram not working:** check `docker compose logs notifications-telegram --tail 20`. The bot token must be configured in Server settings, and each user must link their account from the Notifications page.

**A server admin cannot log in with two-factor login:** they lost their phone and their recovery codes. Another server admin can reset it in the app, on the Server admins page. If there is no other server admin, switch it off for that account on the server:

```bash
docker compose exec -T api python /app/scripts/reset_two_factor.py someone@example.org
```

The account then logs in with the password only.

**Nobody's two-factor code is accepted any more:** this happens when `JWT_SECRET` in `.env` has changed, for example after a rebuild of the server. The app needs that value to read the stored two-factor settings. Switch two-factor login off for all accounts, and everyone sets it up again:

```bash
docker compose exec -T api python /app/scripts/reset_two_factor.py --all
```

**EarthRanger events not arriving:** check `docker compose logs notifications-earthranger --tail 20`. The integration page shows the last error under the connection. A 403 from Gundi means the API key is wrong or revoked.

**Sensing Clues observations not arriving:** check `docker compose logs notifications-sensingclues --tail 20`. The account and the group are set per project on its Sensing Clues integration page, which also shows the last error. The address is a server setting (`SENSINGCLUES_BASE_URL` in `.env`, the same for every project). A 401 means the password changed on the Sensing Clues side, a 404 saying the user is not a member means the account was removed from the group.
