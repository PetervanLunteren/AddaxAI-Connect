# Developer documentation

## Project overview

**AddaxAI Connect** is a real-time camera trap platform that:
- Ingests images from remote camera traps via FTPS
- Processes images through ML models (detection, then classification)
- Provides a web interface for viewing and analyzing results

**Architecture:** microservices in a monorepo, orchestrated with Docker Compose
**Deployment:** Ubuntu VM (DigitalOcean or similar), automated with Ansible
**Scale:** hundreds of images per day, 1-10 concurrent users
**Development:** this repo is still in development. Testing and deployment happen on a dev server, not on the local device. To run the whole stack on your own computer, see [try it on your own computer](docs/try-it-locally.md).

---

## Role-based access control

Three-tier system:
- **server-admin** has full access to all projects and manages all users
- **project-admin** manages specific projects, can invite users to their projects, and can create a new project (becoming its admin); deleting a project stays server-admin only
- **project-viewer** sees specific projects and can verify, tag, like and flag photos, set their own notifications and complete the service tasks assigned to them. Those routes ask for membership only. Every other write needs an admin

Users can have different roles in different projects (e.g., admin of Project A, viewer of Project B).

### Permission model
- `users.is_superuser` boolean flag for server admins
- `project_memberships` table maps users to projects with roles
- No role = no access to that project

### Site-restricted viewers
A project-viewer membership can carry a site allow-list in
`project_memberships.site_ids`. Null means all sites (every membership
made before this feature), a non-empty list restricts the viewer to
those sites, an empty list is rejected so "all sites" has one
representation. Only viewers can be scoped; admins are always
project-wide.

The rules for a restricted viewer:
- Hard hide: out-of-scope sites do not exist for them anywhere (site
  lists, cameras, images, statistics, exports, image bytes).
  Totals mean totals over their sites.
- Fail closed: data without a resolved site (images with no deployment,
  rejections, inventory cameras) is invisible to them.
- A camera is visible when its current site (latest deployment) is in
  the allow-list. Statistics filters use the image's own deployment,
  which is time-correct for historical data.
- Alert rules are clamped to the allow-list at write time (API) and at
  evaluation time (worker), so rules created before a restriction cannot
  leak. Project-wide preference emails (`email_report`,
  `excessive_images`) are blocked for them.
- New sites are not visible until an admin adds them to the scope.

The scope is resolved in one place, `get_allowed_site_ids` in
`services/api/auth/project_access.py` (None = unrestricted, list = only
these sites), and the shared SQL clauses and pure helpers live in
`services/api/utils/site_scope.py`. Every new viewer-reachable endpoint
that touches per-site data must apply the scope through these helpers.

### Inviting users
**Server admin:** adds other server admins on the Server admins page, and users to any project on that project's Users page
**Project admin:** can add users to their own projects only, on the project's Users page

Both take an email address. An existing account is added at once, a new one gets an invitation, made by `create_invitation` in `services/api/auth/invitations.py`.

Registration needs an invitation. A project invitation makes the membership at registration, a server admin invitation makes none.

## Two-factor login

Optional per account, and a project can require it (`projects.require_two_factor`).
The rules are in `services/api/auth/two_factor.py`, the routes in
`two_factor_routes.py`, the user documentation in `docs/two-factor.md`.

```
POST /auth/login (email + password)
   ├─ two-factor off, not required      → access token
   ├─ two-factor on, browser remembered → access token
   ├─ two-factor on                     → {two_factor: "code_required",  pending_token}
   └─ off, but a project requires it    → {two_factor: "setup_required", pending_token}

POST /auth/login/two-factor (pending_token, code, remember) → access token
POST /auth/two-factor/setup, then /enable (code)            → recovery codes (+ access token)
```

What to know before changing it:

- **The gate is in the login flow, not in the access token check.**
  Change-password, `/api/demo-login` and `scripts/verify-server.sh` mint
  access tokens for accounts that are already in. A check in
  `PasswordChangeAwareJWTStrategy.read_token` would break the update test.
  Every new route that hands out an access token must go through
  `login_outcome`.
- **Three kinds of token, kept apart by their audience.** An access token, a
  pending token (password was right, 15 minutes, opens nothing) and a
  remember token (30 days, in an `HttpOnly` cookie on `/auth`). All signed
  with `JWT_SECRET`.
- **An access token lasts an hour and renews itself.** `api/client.ts` calls
  `POST /auth/refresh` when a call succeeds with less than 30 minutes left.
  Renewal needs calls, so a tab in the background (React Query stops
  polling there) logs out after an hour, while a running bulk upload keeps
  calling and stays logged in.
  The token carries `auth_time`, the moment the password was typed, and a
  renewed token keeps it, so renewal stops after `MAX_SESSION` (24 hours,
  `auth/users.py`). Refresh skips the two-factor gate like change-password
  does, because the session already passed it; a project that starts
  requiring two-factor reaches an open session at most a day later. It
  answers 403, not 401, so a refused renewal does not log the user out
  while the token still runs.
- **No table for remembered browsers.** A remember token is valid while it is
  younger than `password_changed_at` and `two_factor_enabled_at`. So a new
  password, switching off, a reset and a new setup end all of them. One
  browser cannot be revoked on its own.
- **Stamps are whole seconds** (`auth/stamps.py`). A JWT `iat` has no
  microseconds, so a stamp with microseconds rejects a token minted right
  after it.
- **`JWT_SECRET` is also the key for the stored secrets**, through HKDF. A new
  `JWT_SECRET` makes them unreadable. Recovery codes are plain sha256 and keep
  working, `scripts/reset_two_factor.py --all` clears the rest.
  `scripts/restore.sh` clears two-factor on a dev server for the same reason.
- **A code works once.** `users.totp_last_step` holds the time step of the
  last accepted code, and the routes that check a code lock the user row,
  because the API runs more than one worker.
- **Wrong codes are counted per account and fail closed** when Redis is down
  (`auth/rate_limit.py`). The login throttle counts per address and fails
  open. The difference is on purpose.
- **Errors are 400 with a code in `detail`**, never 401. The frontend sends
  every 401 to the login page (`api/client.ts`), and the user is already
  there. The messages for the codes are in `twoFactorErrorMessage` in
  `services/frontend/src/api/auth.ts`.
- **Who may reset whom** is in `reset_two_factor` (never yourself) and in the
  project route (a member of that project, never a server admin).
- The FastAPI-Users auth and users routers are not mounted. Login and
  `GET /users/me` are our own. `PATCH /users/me` changed email and password
  without the current password. `tests/api/test_auth_routes.py` fails when
  they come back.

To test by hand without a phone, compute the code from the key on the setup
screen:

```bash
python -c "
import base64, sys, time
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.twofactor.totp import TOTP
key = sys.argv[1]
secret = base64.b32decode(key + '=' * (-len(key) % 8))
print(TOTP(secret, 6, hashes.SHA1(), 30).generate(time.time()).decode())
" THE_KEY_FROM_THE_SCREEN
```

The screenshot sweep cannot type a code. Keep two-factor off for the sweep
account and "Require two-factor login" off in every project on the dev server.

## Repository structure

Each service directory also contains a `Dockerfile` and `requirements.txt`,
omitted below to keep the tree readable.

```
addaxai-connect/
├── services/                          # All microservices
│   ├── ingestion/                     # FTPS watcher, validates and stores images
│   │   ├── main.py                    # Entry point (watchdog file observer)
│   │   ├── daily_report_parser.py     # Parses camera health reports
│   │   ├── exif_parser.py             # EXIF metadata extraction
│   │   ├── validators.py              # Image validation (MIME, size, etc.)
│   │   ├── resend_hold.py             # Holds incomplete photos of cameras that send them again
│   │   ├── db_operations.py
│   │   ├── storage_operations.py
│   │   └── utils.py
│   │
│   ├── detection/                     # Object detection worker
│   │   ├── worker.py                  # Entry point (MegaDetector inference)
│   │   ├── detector.py                # Detection logic
│   │   ├── cropper.py                 # Crop detected regions
│   │   ├── model_loader.py            # Model download and loading
│   │   ├── config.py
│   │   ├── db_operations.py
│   │   └── storage_operations.py
│   │
│   ├── classification/                # Species classifier, one worker for every model in the catalog
│   │   ├── worker.py                  # Entry point
│   │   ├── registry.py                # The loaded models: download at the pinned commit, load on first use
│   │   ├── fixed_model.py             # Fixed-class models through their own inference.py (the desktop contract)
│   │   ├── speciesnet_model.py        # SpeciesNet through the speciesnet package, rollup and the label CSV
│   │   ├── records.py                 # DetectionInfo, Classification, ProjectConfig
│   │   ├── live_alerts.py             # What a live photo shows, as events for notifications, with the blurred alert photo
│   │   ├── annotated_image.py         # Draws the boxes and labels on the alert photo
│   │   ├── config.py
│   │   ├── db_operations.py
│   │   └── storage_operations.py
│   │
│   ├── bulk-upload/                    # Bulk-upload worker (SD-card imports)
│   │   └── worker.py                  # Entry point (ingests staged files into the bulk pipeline)
│   │
│   ├── sparrow-receiver/              # Device API for SPARROW units, opt-in (see "SPARROW units")
│   │   └── main.py                    # Entry point (writes each photo into the upload folder)
│   │
│   ├── notifications/                 # Notification coordinator and scheduled jobs
│   │   ├── worker.py                  # Entry point (event loop + APScheduler)
│   │   ├── detection_alerts.py        # Real-time detection alert rules (live event path)
│   │   ├── email_report.py            # Daily/weekly/monthly email report generation
│   │   ├── scheduled_species_reports.py # Scheduled species report emails (per-user rules)
│   │   ├── report_stats.py            # Report statistics
│   │   ├── camera_alerts.py           # User-defined camera condition alert rules
│   │   ├── excessive_images.py        # Excessive image alerts
│   │   ├── project_inactivity.py      # Project inactivity alerts
│   │   ├── disk_usage_alert.py        # Disk usage alerts
│   │   ├── delivery_liveness.py       # Worker heartbeat and queue depth alerts
│   │   ├── integration_channel.py     # Project channel dispatch (EarthRanger, Sensing Clues, WildlifeNL) and queueing
│   │   ├── infra_alert.py             # Infrastructure health alerts
│   │   ├── latest_release.py          # Daily download of the latest release version
│   │   ├── sim_expiry.py              # SIM card expiry alerts
│   │   ├── reminders.py               # Project reminder digests
│   │   ├── templates/                 # Notification-specific email templates
│   │   └── db_operations.py
│   │
│   ├── notifications-email/           # Email delivery via SMTP
│   │   ├── worker.py                  # Entry point
│   │   ├── email_client.py            # SMTP sending logic
│   │   └── db_operations.py
│   │
│   ├── notifications-telegram/        # Telegram delivery via Bot API
│   │   ├── worker.py                  # Entry point (message queue + /start polling)
│   │   ├── telegram_client.py         # Telegram Bot API client
│   │   ├── image_handler.py           # Image sending for Telegram
│   │   └── db_operations.py
│   │
│   ├── notifications-earthranger/     # EarthRanger delivery via the Gundi sensors API
│   │   └── worker.py                  # Entry point (posts the event, attaches the image)
│   │
│   ├── notifications-sensingclues/    # Sensing Clues delivery via the Central API
│   │   └── worker.py                  # Entry point (posts the observation, attaches a thumbnail)
│   │
│   ├── notifications-wildlifenl/      # WildlifeNL delivery via the WildlifeNL API
│   │   └── worker.py                  # Entry point (posts the detection, no photo)
│   │
│   ├── minio/                         # MinIO server and mc, built from source
│   │   └── Dockerfile
│   │
│   ├── minio-init/                    # One-shot MinIO bootstrap (buckets, ILM rules)
│   │   └── entrypoint.sh
│   │
│   ├── minio-tier-watchdog/           # Cold-tier watchdog
│   │   ├── watchdog.py                # Entry point (tags old raw images for cold transition)
│   │   └── healthcheck.py             # Docker healthcheck
│   │
│   ├── api/                           # FastAPI backend
│   │   ├── main.py                    # Entry point (FastAPI app, middleware, route registration)
│   │   ├── v1.py                      # The public API for other platforms (/api/v1), an app of its own
│   │   ├── alembic/                   # Database migrations
│   │   │   └── versions/              # Migration files (chronological)
│   │   ├── alembic.ini
│   │   ├── migrate.sh                 # Run migrations inside the container
│   │   ├── auth/                      # Authentication and permissions
│   │   │   ├── routes.py              # Auth routes: our own login, plus the FastAPI-Users register, verify and reset
│   │   │   ├── users.py               # User auth backend and dependencies
│   │   │   ├── user_manager.py        # Registration, verification, password reset hooks
│   │   │   ├── invitations.py         # create_invitation, the one place a pending invitation is made
│   │   │   ├── two_factor.py          # Two-factor login rules: secret, codes, recovery codes, tokens, login outcome
│   │   │   ├── two_factor_routes.py   # Two-factor routes: code step, setup, enable, disable, admin reset
│   │   │   ├── api_keys.py            # API keys: what a key is, its scopes, and the check at the door of /api/v1
│   │   │   ├── rate_limit.py          # Login throttle per address, wrong two-factor codes per account
│   │   │   ├── stamps.py              # Whole-second stamps that login tokens are compared against
│   │   │   ├── permissions.py         # Role checks
│   │   │   ├── project_access.py      # Per-project access checks
│   │   │   └── schemas.py             # Auth request/response schemas
│   │   ├── mailer/                    # Email sending for auth flows
│   │   │   └── sender.py
│   │   ├── middleware/                # Request middleware
│   │   │   └── logging.py             # Request logging and correlation IDs
│   │   ├── routers/                   # API route handlers
│   │   │   ├── activity.py            # The activity log pages, per project and for the server
│   │   │   ├── admin.py               # Server admin endpoints
│   │   │   ├── api_keys.py            # The API keys pages: make, list and revoke keys, per project and for the server
│   │   │   ├── cameras.py             # Camera CRUD
│   │   │   ├── site_groups.py         # Merged sites (site groups) for the independence interval
│   │   │   ├── camera_reference_images.py # Reference images per camera
│   │   │   ├── service.py             # Service visits (the log) and planned service tasks
│   │   │   ├── sites.py               # Site CRUD
│   │   │   ├── deployments.py         # Deployment list and change site
│   │   │   ├── images.py              # Image queries
│   │   │   ├── image_admin.py         # Image admin operations
│   │   │   ├── bulk_upload.py         # Bulk-upload job management
│   │   │   ├── live_feed.py           # Live feed endpoints
│   │   │   ├── export.py              # Data export
│   │   │   ├── health.py              # System health checks
│   │   │   ├── ingestion_monitoring.py # Rejected files, upload monitoring
│   │   │   ├── logs.py                # Notification log queries
│   │   │   ├── notifications.py       # Notification preference management
│   │   │   ├── camera_alert_rules.py  # Camera condition alert rules
│   │   │   ├── integrations.py        # Project integrations (EarthRanger key, Sensing Clues account and group, WildlifeNL login, status, test)
│   │   │   ├── detection_alert_rules.py # Real-time detection alert rules
│   │   │   ├── scheduled_reports.py   # Scheduled species report rules
│   │   │   ├── rule_helpers.py        # Shared helpers for the rule routers
│   │   │   ├── reminders.py           # Project reminders
│   │   │   ├── projects.py            # Project CRUD
│   │   │   ├── project_documents.py   # Project document uploads
│   │   │   ├── project_images.py      # Project image uploads
│   │   │   ├── project_taxonomy.py    # A SpeciesNet project's label list (taxonomy mapping)
│   │   │   ├── species.py             # Species data and taxonomy
│   │   │   ├── statistics.py          # Dashboard statistics and pipeline status
│   │   │   ├── devtools.py            # Dev tools (test upload to the FTPS server)
│   │   │   └── users.py               # User management
│   │   ├── static/                    # Static files
│   │   └── utils/                     # API utilities
│   │       ├── activity_analysis.py   # Activity pattern analysis
│   │       ├── camera_recency.py      # Per-camera last-capture / last-arrival lookups
│   │       ├── deployment_edits.py    # Statements and rebuilds for the routers
│   │       ├── detection_filtering.py # Detection confidence and class filtering
│   │       ├── image_filters.py       # The filters the Images page and Curation share (dates, flags, tags, confidence, labels)
│   │       ├── image_delete.py        # Deleting photos: the rows in three statements, the files after the answer
│   │       ├── occupancy_model.py     # Naive occupancy estimation
│   │       ├── taxonomy_lookup.py     # Scientific name per label (exports, rule options, WildlifeNL rule check)
│   │       ├── project_labels.py      # The species name fields of a project answer
│   │       ├── preferred_counts.py    # Preferred per-image counts
│   │       ├── rate_trend.py          # The Trend page: mean of the site rates per week or month, with its interval
│   │       ├── image_processing.py    # Image helpers
│   │       ├── sun_time.py            # Sunrise/sunset times
│   │       ├── taxonomy_csv.py        # Parse and store a project's taxonomy mapping CSV
│   │       ├── timeline.py            # Deployment timeline
│   │       └── timeline_activity.py   # Activity over the timeline
│   │
│   └── frontend/                      # React + Vite + TypeScript web interface
│       ├── src/
│       │   ├── main.tsx               # Entry point: loads the language, then render.tsx
│       │   ├── render.tsx             # Renders the app
│       │   ├── App.tsx                # Root component, routing
│       │   ├── i18n.ts                # The language of the app and how its texts load
│       │   ├── languages.ts           # The languages a user can pick
│       │   ├── locales/               # Translation files, one folder per language
│       │   ├── api/                   # API client and typed endpoints
│       │   ├── components/            # Reusable UI components (grouped by feature)
│       │   ├── contexts/              # AuthContext, ProjectContext, ImageCacheContext
│       │   ├── hooks/                 # Custom React hooks
│       │   ├── lib/                   # Stores, query client, feature flags, helpers
│       │   ├── pages/                 # Page components (with admin/, insights/, server/ subdirs)
│       │   ├── geodata/               # Timezone lookup data
│       │   ├── workers/               # Web workers (bulk scan)
│       │   ├── styles/                # Global CSS
│       │   └── utils/                 # Helpers (colors, hex-grid, detection overlays)
│       ├── public/                    # Static assets served as-is
│       ├── nginx.conf                 # Nginx config for the frontend container
│       ├── FRONTEND_CONVENTIONS.md    # Frontend-specific conventions
│       ├── i18next.config.ts          # Settings of the tool that collects the texts
│       ├── eslint.config.js           # One rule: text goes through the translate function
│       ├── vite.config.js
│       └── tailwind.config.js
│
├── shared/                            # Shared Python library (addaxai-connect-shared)
│   └── shared/
│       ├── __init__.py                # Version reading
│       ├── config.py                  # Pydantic settings (env vars)
│       ├── database.py                # SQLAlchemy sync/async engines and sessions
│       ├── models.py                  # ORM models (Image, Camera, Detection, User, Project, etc.)
│       ├── queue.py                   # RedisQueue (publish, consume, consume_forever, priority)
│       ├── storage.py                 # StorageClient (MinIO/S3 wrapper)
│       ├── logger.py                  # Structured JSON logging with correlation IDs
│       ├── email_renderer.py          # Jinja2 email template rendering
│       ├── i18n.py                    # Translations and dates for emails and Telegram messages
│       ├── locales/                   # Their translation files (.pot and one .po per language)
│       ├── smtp.py                    # SMTP settings for every mail sender, login only when a username is set
│       ├── camera_profiles.py         # Per-camera-model metadata extraction
│       ├── camera_status.py           # Camera liveness rule (active / inactive / never_reported)
│       ├── earthranger.py             # Gundi event payloads and client for the EarthRanger channel
│       ├── sensingclues.py            # Cluey observation payloads and client for the Sensing Clues channel
│       ├── wildlifenl.py              # Detection payloads and client for the WildlifeNL channel
│       ├── project_channels.py        # The project channels (earthranger, sensingclues, wildlifenl) and their labels
│       ├── integration_delivery.py    # Delivery workers' database side: config, log status, integration health
│       ├── timestamps.py              # ISO 8601 with offset, for the outbound integrations
│       ├── classification_models.py   # The model catalog: pinned HF commits, labels, scientific names, memory rule
│       ├── model_taxonomy/            # Each model's taxonomy file, from its pinned commit
│       ├── notify_guard.py            # Development server allow-lists for outbound notifications
│       ├── device.py                  # The one rule for cpu vs cuda in the ML workers
│       ├── taxonomy.py                # SpeciesNet label mapping (walk-up, fallback label, scientific names)
│       ├── label_names.py             # The name a label is shown with, per model and language
│       ├── geo.py                     # GPS and spatial helpers
│       ├── deployment_build.py        # Deployments from readings and statements, no database
│       ├── deployment_rebuild.py      # rebuild_camera, the only writer of deployments
│       ├── counted_images.py          # Which photos a statistic counts (project, not hidden, dates, sites), for the app and the email reports
│       ├── independence_filter.py     # Independent-detection (capture event) filtering
│       ├── classification_visibility.py # Which AI species answers are shown and counted
│       ├── nothing_here.py            # The labels that mean "no animal in this box"
│       └── templates/                 # Shared email templates (base + per-notification)
│
├── models/                            # ML model weights (gitignored, downloaded at runtime)
│   ├── detection/                     # MegaDetector (auto-downloaded from GitHub)
│   └── classification/<model id>/     # One folder per model a project uses (downloaded on first use)
│
├── scripts/
│   ├── create_admin_invitation.py     # Create admin user invitation tokens
│   ├── update-translation-files.sh    # Bring the translation files in line with the code
│   ├── reset_two_factor.py            # Switch two-factor login off for an account, from the server
│   ├── reset-demo.sh                  # Start a demo server fresh, nightly from cron
│   ├── populate_demo_data.py          # Empty a demo server and build the demo projects
│   ├── demo_projects.py               # The demo projects as data: area, model, species, photos
│   ├── backfill_camera_tags_to_sites.py # Migrate legacy camera tags to sites
│   ├── carry_over_deployments.py      # Turn deployments from before statements into statements, once per server
│   ├── analyse_move_rule.py           # Read-only: GPS noise and what other move thresholds would give
│   ├── dev_deployment_scenarios.py    # Dev only: a project of cameras that each tell one deployment story
│   ├── dev_busy_project.py            # Dev only: a large project, for speed checks
│   ├── remove_live_twins.py           # Remove bulk copies of photos already sent over 4G (dry run first)
│   ├── flag_copied_verifications.py   # Tag verifications that may be copied from the photo before (dry run first)
│   ├── regenerate_thumbnails.py       # Rebuild image thumbnails
│   ├── rehydrate_cold_to_hot.py       # Pull cold-tier objects back to local storage
│   ├── cold_tier_orphan_check.sh      # Find cold-tier objects with no DB record
│   ├── backup.sh                      # Nightly database and image backup
│   ├── restore.sh                     # Restore from backup
│   ├── update-database.sh             # Run Alembic migrations and backfills
│   └── verify-redis-security.sh       # Redis security validation
│
├── skills/
│   └── ai-taxonomist/SKILL.md         # Instructions an AI assistant follows to build or change a SpeciesNet label CSV
│
├── tests/                             # Pytest test suite
│   ├── conftest.py                    # Shared fixtures and env setup
│   ├── api/
│   ├── classification/
│   ├── detection/
│   ├── ingestion/
│   ├── notifications/
│   ├── notifications_email/
│   ├── notifications_telegram/
│   └── shared/
│
├── ansible/                           # Deployment automation
│   ├── playbook.yml                   # Main playbook
│   ├── inventory.yml.example           # Which servers exist (your copy lives in a private repo)
│   ├── group_vars/all/                 # Settings shared by every server (example only)
│   ├── host_vars/                      # Per-server settings and passwords (example only, real ones vault-encrypted elsewhere)
│   ├── scripts/import-host-vars.sh     # Build host_vars from a running server
│   ├── README.md                       # Layout and how to target one server
│   └── roles/                         # app-deploy, docker, nginx, pure-ftpd, ssl,
│                                      #   security, security-check, dev-tools
│                                      #   (docker/tasks/nvidia.yml: container toolkit when use_gpu)
│
├── docs/                              # MkDocs documentation site
│   ├── index.md
│   ├── deployment.md
│   ├── setup-guide.md
│   ├── camera-requirements.md
│   ├── sites-and-deployments.md
│   ├── speciesnet-setup.md
│   ├── update-guide.md
│   ├── operations.md
│   ├── restore-guide.md
│   ├── install-as-app.md
│   ├── two-factor.md
│   └── architecture.md
│
├── docker-compose.yml                 # All services (profiles: full, demo)
├── docker-compose.gpu.yml             # Override: GPU for the ML workers, applied via COMPOSE_FILE in .env
├── mkdocs.yml                         # Docs site config
├── pyproject.toml                     # Pytest config
├── CONVENTIONS.md                     # Code conventions
├── DEVELOPERS.md                      # This file
├── VERSION                            # Current version, written before each release tag
├── LICENSE                            # MIT
└── README.md                          # User-facing project description
```

## Message queue pipeline

```
FTPS upload → Ingestion → [image-ingested]
                              → Detection → [detection-complete]
                                                → Classification → [notification-events]
                                                                        → Notifications → [notification-email]
                                                                                        → [notification-telegram]
                                                                                        → [notification-earthranger]
                                                                                        → [notification-sensingclues]
                                                                                        → [notification-wildlifenl]

Bulk upload → API stages files → [bulk-upload-job-process]
                                     → Bulk-upload worker → [image-ingested-bulk]
                                                                → Detection → [detection-complete-bulk]
                                                                                  → Classification → ...
```

Camera uploads and bulk (SD-card) uploads run through the same detection and
classification workers. Bulk-origin images use parallel `-bulk` queues, and the
workers consume both with strict priority, so live camera traffic always jumps
ahead of a large import.

Before a bulk upload the server tells the browser which scanned files are
already in the project (`/check-duplicates`). Per camera and camera-clock
second, a file with the name of an existing image is skipped, then as many
remaining files as there are existing images left over, first by name. That
second step catches the resized copy a 4G camera sends of the first photo of
a burst. The rule is `files_already_present` in `shared/shared/bulk_dedup.py`.
The worker's byte-hash check stays as the safety net.

Queue names (defined in `shared/shared/queue.py`):
- `image-ingested` carries new images from ingestion to detection
- `detection-complete` carries detected images from detection to classification
- `notification-events` carries notification triggers (from classification and other producers) to the notification coordinator
- `notification-email` carries email messages to the email worker
- `notification-telegram` carries Telegram messages to the Telegram worker
- `notification-earthranger` carries Gundi events to the EarthRanger worker
- `notification-sensingclues` carries Cluey observations to the Sensing Clues worker
- `notification-wildlifenl` carries WildlifeNL detections to the WildlifeNL worker
- `image-ingested-bulk` and `detection-complete-bulk` are the lower-priority bulk-upload variants of the two pipeline queues
- `bulk-upload-job-process` carries finished uploads to the bulk-upload worker, one message per job
- `failed-jobs` is the dead-letter queue

## Docker Compose profiles

- **`full`** is the whole stack. `deepfaune` and `speciesnet` are aliases
  from before projects picked their own model; servers deployed then still
  have one of them in `.env` until Ansible rewrites it.
- **`demo`** runs the API, the database, Redis, MinIO and the frontend (no ML
  workers), to look at the interface. Ansible no longer picks it, the demo
  server runs `full`.

## Demo server

A demo server is a normal server with other data. It runs every service, so
a visitor can upload photos and see a model name the animals. What makes it
a demo is `demo_mode: true` in its host_vars, which does three things:

- The login page gets the "Log in as demo visitor" button
  (`/api/demo-login`). The visitor is one shared account, project admin of
  the demo projects, and can create projects like any project admin.
- The shared account cannot set up two-factor login, or one visitor would
  lock everyone out.
- Cron runs `scripts/reset-demo.sh` at 03:00. It stops the workers, runs
  `scripts/populate_demo_data.py` and starts them again.

**The reset is one rule: empty, then seed.** The script removes every row of
every table (the list comes from the models), every stored file except its
own seed photos, the upload folders and everything in Redis. Then it builds
the projects of `scripts/demo_projects.py` from now backwards, so the
dates are always current. The photos are fetched and every row is made in
memory before anything is removed, so a mistake in a project or a photo that
cannot be fetched stops the run while yesterday's data is still there. Nothing tracks what a visitor touched, so nothing
can be forgotten. Both scripts refuse to run unless `DEMO_MODE` is true,
because on any other server they would destroy real data.

**A demo differs by its settings and its data, not by its code.** Before
adding an `if demo_mode`, check whether the nightly reset already covers the
problem. No outgoing email is a setting: the demo's host_vars set
`mail_server: "127.0.0.1"`, where nothing listens, and the app then says
that the email could not be sent. An empty value does not work, because the
email worker refuses to start without a mail server.

**The projects are data.** A `DemoProject` in `demo_projects.py` holds the
area, the model, the species with their share and habits, and real photos
per species (`demo_photos.py`) with a box per animal. A photo with several
boxes is a group, and only such a photo gives a detection of several
animals: the generator never makes up a box. The generator in
`populate_demo_data.py` knows no project. To add a species, add it to
`species` and `photos` with a label the model gives;
`tests/api/test_demo_projects.py` checks that. The photos are fetched once,
scaled down to 1280 px and kept under `demo/` in storage.

The seeded detections and labels are made up. Only what a visitor uploads
went through the models.

**The charts need figures that hang together.** The generator writes rows
with SQL and skips what the app does on the way in, so it sets by hand what
the charts read: the last photo of each deployment (effort, and with it
every rate per trap night), as many verified animals as a photo has boxes
(the performance page compares animal by animal), a set of species per site
(occupancy), boxes above the detection threshold (or the photo counts as
empty), and nothing dated later than now. `tests/db_api/test_demo_reset.py` checks each. After a change to the
generator, look at the Dashboard and the Insights pages of a project.

## Classification models

Each project picks its species model when it is created
(`projects.classification_model`) and keeps it. The catalog is
`shared/classification_models.py`: every model's HuggingFace repo at a
pinned commit, its kind, and the memory rule. Two kinds:

- **Fixed-class models** (DeepFaune and the other zoo models) run through
  the model's own `inference.py`, the same contract AddaxAI desktop runs
  (`services/classification/fixed_model.py`). Labels are the class names
  in lowercase with underscores. Each model's `taxonomy.csv` is vendored in
  `shared/model_taxonomy/` from the same commit; it gives the API its label
  list and the exports and integrations their scientific names. The
  project's `included_species` renormalises the probabilities.
- **SpeciesNet** runs through Google's `speciesnet` package with the
  project's label CSV (see "SpeciesNet labels"). Its `taxonomy_release.txt`
  is vendored in `shared/model_taxonomy/` from the same commit, as
  `<model id>.txt`. That file is the one list of names a label CSV can use.
  It has three readers: the API refuses an uploaded CSV with a name that is
  not in it, the worker refuses to load a model whose own taxonomy differs
  from it, and the AI taxonomist skill reads it from GitHub.

The worker (`services/classification/registry.py`) loads the models the
server's projects use at start, loads a new project's model on its first
image, and never drops one. After every message it writes
`models:classification` (free memory and the loaded ids) to Redis;
`/api/classification-models` turns that into which models a new project can
still pick: a loaded model always fits, a new one needs its measured load
peak in free memory plus a 1 GB margin. After each load the worker hands
the freed checkpoint memory back to the kernel (`malloc_trim`), which is
about a gigabyte for the DeepFaune models. The create dialog greys out the
rest, and the create endpoint runs the same check.

To add a model: a catalog entry with the commit sha, the weights file name
and the load peak measured on a CPU server, its `taxonomy.csv` from that
commit (its class names must equal the model's, the worker refuses the
model otherwise), and a parity run against the desktop app on the same
crops.

To move SpeciesNet to another commit: change the revision, replace the
vendored `.txt` from that commit (the curl line is in the docstring of
`shared/classification_models.py`), and update the file's URL in
`skills/ai-taxonomist/SKILL.md` when the model id changes. Names can change
between releases (`cetartiodactyla` became `artiodactyla`, the domestic pig
got another name), so check which stored mapping rows the new file no longer
knows before the release.

## Species names

A label has a stored form that never changes (`red_deer`) and a shown form.
Rules, thresholds, filters, links and the `species` column of the exports use
the stored form. Only the text a person reads is the shown form.

The shown form is the name the project's language has for the label, or else
the label itself with spaces and a first capital ("Red deer"). One module
holds that rule, `shared/shared/label_names.py`:

- `label_names(model_id, language)` gives `{stored label: shown name}`, empty
  for `original`.
- `display_name(label, names)` gives the text to show.

Every place that shows a label goes through `display_name`: the species
filter options (`routers/images.py`), the alerts and what the integrations
receive (`detection_alerts.py`), the label on the alert photo
(`annotated_image.py`), the email reports, the label change email and the
`common_name` column of the exports. Do not format a label by hand. The
frontend gets the same map with the project (`label_names` on the project
answer, `utils/project_labels.py`) and `normalizeLabel` reads it
(`services/frontend/src/utils/labels.ts`).

- **Names are fixed data of a model.** A `common_name_<language>` column in
  the model's `taxonomy.csv` on HuggingFace, one name per class, vendored with
  the file. `model_class` stays the English name, so `common_name_en` is only
  for a model whose class names are not readable English.
- **The language is a BCP 47 tag**, so any language fits, not only the large
  ones. Take the shortest ISO 639 code: two letters when there is one (`fr`,
  `nl`), else the three letters of ISO 639-3 (`wbp` for Warlpiri). Never
  invent a code. A language or dialect without any code gets a private-use
  tag (`x-noongar`). Two limits for such languages today: the settings row
  takes the language's name from the browser, which shows the bare code for
  one it does not know, and Camtrap DP has no place for a private-use tag.
- **A language counts only when its column is complete.** A half-translated
  list looks like a bug, so `languages(model_id)` leaves such a column out,
  and a test refuses a vendored file with one. An empty cell means missing.
  Never write a fallback name into the file.
- **The setting is per project**, `projects.label_language`, default
  `original`. One server can hold projects in different languages, and the
  label drawn on an alert photo has no user to follow. The settings row only
  shows for a model that has a language, so never for SpeciesNet, whose
  labels are the project's own.
- **Labels that are in no model file** (person, vehicle, animal, empty,
  blank, unknown animal) have their names in `FIXED_LABEL_NAMES`.
- **It only changes what is shown**, so a project can switch at any time.
  Alert photos that were already drawn keep their labels.
- **Interface text is not part of this.** The sentences on the privacy
  placeholder and in theft watch stay English until the interface gets
  languages.

To add a language: a line in `LANGUAGES` (with its ISO 639-3 code, which
Camtrap DP asks for), the six names in `FIXED_LABEL_NAMES`, and the column in
the model file. A native speaker who knows the species checks every name;
GBIF and Wikidata names are drafts at best.

**The model file has other readers.** AddaxAI desktop reads the same
`taxonomy.csv` by column name. Keep these, a test checks them on the vendored
copies: new columns after the existing ones and `model_class` first, every
row with all its fields, UTF-8 without a byte order mark, no line break
inside a field. Every edit on HuggingFace shows "Update available" in the
desktop app, so push changes in one batch.

**Taxon id.** The optional `taxon_id` column holds the Catalogue of Life id
of the scientific name the row states, as `col:T56G`, the form the Camtrap DP
example uses. It is the id of that name also when Catalogue of Life calls the
name a synonym, so the id always matches `scientificName`. It is written to
`taxonID` in the Camtrap DP export. Look one up with:

```bash
curl "https://api.gbif.org/v2/species/match?scientificName=Cervus%20elaphus&checklistKey=7ddf754f-d193-4cc9-b351-99906754a03b"
```

## MinIO image

MinIO stopped publishing images in 2025 and deleted `minio/minio` and
`minio/mc` from Docker Hub on 11 Sep 2026, so a fresh deploy could no longer
pull them. `services/minio/Dockerfile` builds both binaries from the Go
module proxy instead, at the exact commits every server ran from the old
image: minio `RELEASE.2025-09-07T16-13-09Z` and mc
`RELEASE.2025-08-13T08-35-41Z`. One image, `addaxai-connect-minio`, serves
both `minio` and `minio-init`.

- **Cost.** The compile takes about 6.5 minutes on a 2 vCPU server and peaks
  at about 1.1 GB of real memory (`GOFLAGS=-p=1` and `GOMEMLIMIT` keep it
  there). It runs on the first update to this image and again after the
  weekly `docker builder prune`, the same as the Python services.
- **Bumping.** Change the `ARG`s in the Dockerfile and the two version greps
  in `.github/workflows/minio-image.yml`. A new minio is a storage upgrade:
  run the full dev check on restored production data. A new mc must be
  checked against `services/minio-init/entrypoint.sh` on a server with the
  cold tier on, because a newer mc once broke the tier detection.
- **Rollback.** Tags before v0.13.1 reference the deleted image names. The
  retag step in `docs/update-guide.md` puts them back.

## GPU inference

Off by default. One boolean in `host_vars`, `use_gpu`, and everything
follows from it; a server that never sets it runs exactly as before.

- **The device rule** is `select_device` in `shared/shared/device.py`, the
  one place that turns `USE_GPU` into `cpu` or `cuda`. False is always cpu.
  True with a visible CUDA device is cuda. True without one raises, and the
  worker never starts. No silent CPU fallback: it would leave a GPU server
  twenty times slower with nobody told, while a crash-looping worker stops
  its heartbeat and the liveness alert fires within the hour. The function
  takes `cuda_available` as an argument, so it is tested without torch and
  `shared` never imports torch.
- **Workers** decide once in `main()`, before the model download, and pass
  the device to `load_model(device)`. Detection uses megadetector's
  `force_cpu`; DeepFaune keeps reading the checkpoint onto the CPU and only
  moves the model; SpeciesNet passes `device` to its classifier. After the
  load each worker writes the device to `device:detection` or
  `device:classification` (`RedisQueue.record_device`), which the health
  endpoint shows as a GPU or CPU pill, only on a healthy row because the
  key has no TTL.
- **The images need no change.** The PyPI torch wheel they install is the
  CUDA build, so every image, CPU server or not, already carries the CUDA
  13 runtime (which is most of their size). That also sets the host floor:
  CUDA 13 needs the 580 driver branch or newer.
- **Compose.** `docker-compose.gpu.yml` adds `gpus: all` and `USE_GPU=true`
  to the detection and classification workers and nothing else; `docker-compose.yml` is not
  touched. Ansible writes `COMPOSE_FILE=docker-compose.yml:docker-compose.gpu.yml`
  into `.env` when `use_gpu` is true, and compose reads that from `.env`,
  so no script needs a `-f`. The flag lives in the override on purpose: one
  file grants the device and sets the flag, so they cannot disagree. A
  device request on a host without the NVIDIA runtime fails the container
  start, which is why it cannot be unconditional.
- **Ansible.** `roles/docker/tasks/nvidia.yml`, imported when `use_gpu` is
  true: asserts `nvidia-smi` reports 580 or newer with the fix in the
  message, installs `nvidia-container-toolkit`, registers the runtime with
  docker and restarts it only when it was missing (never
  `--set-as-default`). The driver itself is a prerequisite, documented in
  `docs/deployment.md`: the Canonical-signed `nvidia-driver-580-server`
  package, which works under Secure Boot and rebuilds nothing on kernel
  updates. The toolkit repo is not a security origin, so unattended-upgrades
  never touches it.
- **Gate.** `scripts/verify-server.sh` has a `gpu` check that only appears
  when `.env` says `USE_GPU=true`: each running ML worker must see a CUDA
  device from torch.
- **Known interaction.** A kernel or driver security update can leave
  `nvidia-smi` with a version mismatch until the 04:30 reboot; a worker
  restarted in that window refuses to start, by design, and comes back
  after the reboot. No `apt-mark hold`.

## Database migrations

Migrations live in `services/api/alembic/versions/`. To create a new migration:

```bash
docker compose exec api alembic revision --autogenerate -m "description_of_change"
```

To apply migrations on a running server:

```bash
bash scripts/update-database.sh
```

## Timestamp conventions

Two column kinds, do not mix them up:

- **Camera-clock** (`Image.captured_at`, `CameraHealthReport.reported_at`): naive `TIMESTAMP`, holds the camera's wall-clock reading as-is, interpreted under `ServerSettings.timezone`. Ingestion never converts or anchors it. Never infer the tz from GPS, the server setting is canonical.
- **Server wall-clock** (`verified_at`, `liked_at`, `sent_at`, any `server_default=func.now()`): aware `TIMESTAMPTZ`, always UTC.

Rules:

- Filters on camera-clock columns must use naive datetimes. Use `_server_now(db)` from `services/api/routers/statistics.py`, or `datetime.now(ZoneInfo(server_tz)).replace(tzinfo=None)`. Passing `datetime.now(timezone.utc)` crashes with `can't subtract offset-naive and offset-aware datetimes`.
- Never reintroduce `AT TIME ZONE 'UTC'` on these columns, that was a fix-on-read hack for the pre-refactor mistagged-UTC storage and is gone.
- When serializing a camera-clock value to ISO 8601, localize first with `.replace(tzinfo=ZoneInfo(server_tz))` so the output carries the correct DST-aware offset.
- Server wall-clock filters stay aware UTC as before.

One deliberate exception: a bulk upload can correct a wrong camera clock.
The uploader sets the offset in the review step (`ClockOffsetDialog`,
ported from the desktop AddaxAI), it is stored as
`bulk_upload_jobs.time_offset_seconds`, and the worker adds it to every
EXIF capture time through `get_corrected_datetime` in
`services/ingestion/exif_parser.py`, before the image row and its
deployment are written. The raw EXIF stays in `Image.image_metadata`. The
browser shifts its scan once (`shiftEntries` in
`services/frontend/src/utils/clock-offset.ts`), so the manifest date range
(the Mode B deployment dates), the duplicate pre-check and the resume
check all use corrected time too. Offset arithmetic runs on the naive wall
clock, never through the browser's timezone, or a summer time switch moves
the result an hour. There is no correction after import.

## GPS readings

Every photo and every daily report keeps the camera's own GPS reading in
`gps_lat` and `gps_lon` (`images` and `camera_health_reports`). A reading is
written once and never changed. It is empty when the camera sent no GPS or an
invalid one: out of range, or exactly (0, 0), the rule of `is_valid_gps` in
`services/ingestion/utils.py`.

- `create_image_record` stores `gps_reading` as it is, also for a bulk upload
  to a chosen site: that is the photo's own EXIF GPS, never the site's pin.
- `update_camera_health` stores the reading on the report row of that day.
  A second report on the same day overwrites it, like the other health values.
- `image_metadata` keeps the raw EXIF as before. Read GPS from the columns,
  not from the JSON.

Migration `20261119_gps_readings` filled the columns for older photos, from
`image_metadata['gps_decimal']` and, for INSTAR, from the position in
`image_metadata['relative_path']`. Daily reports kept no GPS before, so older
report rows stay empty.

## Deployments, statements and the rebuild

Three layers:

1. **Readings**: the GPS of every photo (above). Daily reports store theirs
   but are not readings: only photos make deployments.
2. **Statements** (`deployment_statements`): "this camera stood at this site
   from this moment to this moment", by a person, by an upload to a chosen
   site, or carried over from before phase 2. Never edited. A newer one wins
   where two overlap, and taking one back sets `removed_at`. An upload to a
   chosen site states it for the camera of its job: the camera a person
   chose in the form, else the placeholder of the site (see Placeholder
   cameras). Only cameras that never sent anything can be chosen
   (`_camera_for_site_upload` in `routers/bulk_upload.py`), because the
   statement would overrule the GPS of a camera that sends.
3. **Deployments**: the result, per camera.

The rules:

- **Only `rebuild_camera` (`shared/shared/deployment_rebuild.py`) writes
  `deployments` and `images.deployment_id`.** Everything else writes a
  statement or a photo and then rebuilds the camera. It runs in the caller's
  transaction and takes an advisory lock per camera, so two rebuilds of one
  camera never cross. The API calls it through `utils/deployment_edits.py`,
  which runs it on the request's session with `run_sync`.
- The build itself is `build_deployments` (`shared/shared/deployment_build.py`),
  without database access and tested in `tests/shared`. Without statements it
  is the 250 m rule with two far readings to confirm a move.
- A statement with an end is exactly that period. Without an end it fixes the
  past up to the camera's newest photo when it was made, and the GPS rule
  carries on after that, so a correction never locks a camera.
- Rows keep their id and number across rebuilds where they can: a built
  deployment keeps the row most of its photos were on. Numbers are never
  reshuffled, so they need not follow time after an old SD card.
- `deployments.start_at` and `end_at` are the period as camera clock, naive.
  `start_date` and `end_date` follow from them and are what effort and the
  exports read: the day of a move belongs to the new deployment.
- A live photo is stored and rebuilt in one transaction. A bulk job rebuilds
  once, when it ends.
- GPS is optional on a photo. A photo that no deployment covers has
  `deployment_id` NULL: it has no site yet. Admins see these photos, viewers
  limited to sites do not (`site_image_clause` fails closed). The count per
  camera is `utils/camera_unplaced.py`, the same pattern as rejected files.
- A person sets a deployment with `POST /api/projects/{id}/deployments/statements`
  (camera, site, first day, last day or none). The days become a period by
  `period_of_days` (`shared/deployment_build.py`): from the start of the first
  day to the start of the day after the last. The camera panel's Edit on a
  deployment uses the same endpoint, prefilled with the deployment's own days.
  `GET .../statements` lists the project's corrections in force,
  `DELETE .../statements/{id}` takes one back. The rules of an edit (what it
  replaces, which ends it keeps, Undo, "It stayed") are in
  `utils/deployment_edits.py`; `routers/deployments.py` only translates
  requests.
- GPS for alerts, integrations and exports comes from `images.gps_lat` and
  `gps_lon`, never from `image_metadata['gps_decimal']`: an accepted photo
  can carry (0, 0) in its EXIF.
- `scripts/carry_over_deployments.py` ran once per server in the update to
  phase 2. Cameras whose stored history the readings give back stay
  automatic, every other camera got `carried_over` statements, and the
  result was checked against what was stored before.

Three readers' rules, each in one place (step 2c):

- **Current site** of a camera: the deployment that started last, also when
  it has ended, so a retired camera keeps its last site. Never the highest
  `deployment_number`, which does not follow time. One rule in
  `shared/shared/deployment_queries.py`, as SQL text
  (`CURRENT_DEPLOYMENTS_SQL`) and as an expression (`current_deployments`,
  `site_on`), for every API route and worker.
- **Which deployment a photo belongs to**: `images.deployment_id`, the link
  the rebuild made. Never match photos by camera and date. An independent
  event belongs to the deployment of its first photo. Daily reports and
  maintenance visits are no photos and keep matching by time.
- **Effort** (trap nights): `shared/shared/effort.py`. A camera counts at a site
  from its first photo there to its last photo there, or to a last day a
  person typed (`deployments.last_day_set`, which the rebuild sets from the
  statement's `keeps_end` when the deployment ends where that statement
  ends). Changing only the site, "It stayed", uploads and carried-over
  history count to the last photo. Daily reports do not count. Every reader uses it: the
  map, the spatial export, the effort chart, occupancy, the scheduled species
  report, the timeline and the Camtrap DP `deploymentEnd`.
  `deployments.last_photo_at` holds the last photo; the rebuild keeps it.

**Deployments page** (`pages/DeploymentsPage.tsx`, under Admin tools next
to Curation, project admins only) lists every deployment of the project,
one row each, with the same facts as the deployment card. The app is
automatic first, so it is an overview for administration and history, not
a to-do list. The deployments are the one record; nothing about a move is
stored apart from them. A move is not a row of its own but how a
deployment started.

- **Rows** (`components/deployments/rows.ts`, `deploymentRows`, built in
  the browser from `GET .../deployments` and the project's corrections,
  `GET .../statements`). Per deployment:
  - **Moved from**: the deployment right before it (its end is this
    one's start) at another site, whoever made either;
  - **suspicious**: a short trip nobody answered (`checked_at` empty).
    A short trip is a deployment the GPS made (`site_source = 'auto'`)
    that is back at the site it left within a week, the usual shape of a
    GPS error. One SQL condition decides it, `SHORT_TRIP_SQL` in
    `shared/deployment_queries.py`: the list returns it per row
    (`short_trip`) and To do counts with it (`SUSPICIOUS_MOVES_SQL` in
    `utils/todo.py`), so page and count cannot differ. The browser has no
    copy of the rule. Cases in `tests/db_api/test_suspicious.py`;
  - **corrected**: a correction a person made (`source = 'person'`)
    covers part of its days (`covers`, also used by the cards).
  - The key is the camera and the start (`rowKey`), which come from the
    photos, not the row id, which a rebuild may change.
- **Table:** Site, Camera, First day, Last day, Trap nights, Photos, Status:
  where, what, when, how long, how much, in the order of the card.
  Trap nights come from the server (`trap_nights` on the list, `days_sql` in
  `shared/effort.py`), so the table and the statistics give the same
  number; the browser never subtracts days. No Moved from column (removed
  28 November 2026): it was empty for most rows and told half of a move;
  the panel shows both directions.
  One line per row, long names cut with the full text on hover. Status is
  quiet: a pill for Suspicious and Corrected only (`DeploymentStatus`,
  shared with the card). Shared `FilterBar`: site (where it stood), camera, status, date (the period overlaps the range),
  and Moved under More. Newest first until a header sorts, so rows stay
  put. No checkboxes and no bulk actions: nothing has to be answered, so
  there is nothing to answer in bulk.
- **Panel** (`DeploymentSheet.tsx`, a slide-out like a site's and a
  camera's): a row click opens it. A link opens one deployment's panel
  (`deploymentPanelHref`, `?deployment=<id>`; Details on a card uses it).
  The same for every deployment, top to bottom: the deployment's card
  (`DeploymentCards`, so Edit, Undo and the links are the panels' own);
  the map on satellite with the site it came from, its own site and the
  site it went to, and a bent arrow for each move (bent, so a trip there
  and back draws two curves); Moved from and Moved to with day and
  distance (`previous` and `next` of the row); the last photo at the old
  site next to the first one here, or the first two photos
  (`GET .../deployments/{id}/thumbnails`); Open in Curation. No Show in
  Images: the photo count on the card opens the same page.
  The page holds the key of the open row and reads the row fresh. An Edit
  or an Undo can move a deployment's start and with it its key; the row
  is gone then, and the page closes the panel with a message.
  Until 27 November 2026 this was a window in the frame of image
  verification with arrows to step through the rows. That came from when
  the page was a list of moves to answer; it is not one any more, so a
  deployment opens like a site and a camera do.
- **The question**, a block in the panel, only for a suspicious
  deployment: did the camera really go there.
  - **Right** (`PUT .../deployments/{id}/checked`) only records who
    said so and when (`checked_at`, `checked_by_user_id`); the warning
    goes. The panel then shows "Marked right by … on date" with Undo.
  - **Wrong** (`POST .../deployments/{id}/not-moved`): the GPS was
    off. One correction over the stay before and the trip, at the old
    site (`take_back_move`). At once, without a confirmation. The
    deployment is gone then, so the panel closes with a message; the
    correction shows on the card at the old site, with Undo, and after
    Undo the deployment comes back under the same key and asks again.
  - Every other deployment asks nothing. "It moved" on ordinary moves and
    the Checked status are gone (26 November 2026): a check that changes
    nothing is only worth asking where the app has a doubt. Older checks
    stay in `checked_at`, unused.
- **Two rules of the rebuild that corrections rely on:**
  - a site's pin follows only the deployments the app placed from the GPS
    (`RECOMPUTE_SITE_LOCATION_SQL` in `shared/geo.py`): a correction never
    moves a pin, since the build snaps other cameras to pins;
  - a GPS part keeps the site its stored row had only when the GPS chose
    it (`deployment_rebuild.py`): after Undo the GPS decides again.
- **A deployment's site is picked once, and that can depend on history.**
  The nearest site within 250 m of the deployment's pin at that moment,
  then kept, so GPS noise never hops a camera to a neighbouring site. Live,
  the pin at that moment is the first reading; built from scratch (after
  Undo, or the rebuild at a release) it is the mean of all readings. The
  two differ only for a camera between two close sites or one that moved
  less than 250 m (scenario S04: Stream west live, Stream east from
  scratch). Not a bug: such a camera needs a person either way, and the
  mean is the better guess. Making live and scratch equal means picking
  from the first reading always, which makes the scratch result worse
  (decided against, 26 November 2026).
- **One deployment card.** A deployment is drawn by `DeploymentJourney`
  (one card per deployment, never merged, days with `dayLabel`). The camera
  panel's and the site panel's Deployments tabs both use
  `DeploymentCards` (`components/deployments/`), the same cards seen from
  either side. A card always shows the same four lines with their icons:
  site and camera (each a link to its panel, `lib/panel-links.ts`), period,
  photos (a link to them on the Images page, empty ones included). For admins a card
  also carries Edit, Details (a link to that deployment's panel on the
  Deployments page), the Suspicious marker of the Deployments page
  (`deploymentRows` on the same cached list) and each correction
  on the card it made, "Last day set by … on date" with Undo (matched by
  camera and days). Only corrections a person made in this app show,
  the rule of the Corrected status (`byPerson` in `rows.ts`): a card the
  app placed, an upload set or the update carried over shows nothing
  (29 November 2026), since Undo there would take the site from photos
  nobody meant to touch. Those are changed with Edit. A new line on a
  card goes in `DeploymentCards`, so every panel gets it.
- **Edit deployment.** A deployment is a camera, a
  site and a period, and Edit deployment (`SetDeploymentDialog`) shows just
  those: the camera fixed (photos belong to the camera that took them), the
  site and the first and last day editable; "Add deployment" for a camera
  without a site. One rule covers every placement fix: the days given are
  at that site, and days an edit leaves out go back to the app, which
  places them from the GPS. A move the GPS missed is a later first day, a
  first photo a week late an earlier one. An edit replaces the corrections
  that made the deployment (`deployment_id` on the request; the replaced
  statements get `replaced_by_statement_id`), so leaving days out really
  gives them back instead of an older correction keeping them; Undo of the
  edit brings them back. A day the person typed stays an end
  (`keeps_start`, `keeps_end` on the statement, read by `join_same_site`;
  Add deployment with a last day sets `keeps_end` too):
  a shortened deployment splits in two, also when the GPS finds the same
  site for the rest, and each part can be edited. An end left as it was
  still joins, so changing only the site of a false trip folds it back into
  one, as "It stayed" does. The form shows the deployment as a card (Now)
  and the cards the save leaves that differ from now (After saving), from
  `POST .../deployments/statements/preview`: the same edit as Save
  (`set_deployment` in `utils/deployment_edits.py`) in a transaction that is rolled
  back, so the preview is the rebuild's own answer, never a guess in the
  browser. Everything is built before the rollback, which expires every
  object of the session. Cards are compared by content (site, days,
  photos), not id: after a split the old id can go to either part. The
  browser asks 400 ms after the form stops changing, never caches or
  retries, and cancels an older request. Days are bounded for Save and
  preview: 1 January 2000 to today in the server timezone (`check_days`;
  today comes from `utils/server_time.py`).
  The site panel has Name this site; a camera that had its own spot gets
  one from Edit on its card, with + New site. A correction deletes a site it emptied when that
  site still has the app's name (`drop_unnamed_sites_left_empty`); a site
  a person named is never deleted by the app. The screens say
  "correction"; the server stores one as a statement, and the browser code
  calls it `Correction` (`api/deployments.ts`). After any change the browser
  refreshes through one function, `invalidateDeployments`.
- Sites are added on the Sites page, one at a time or from a CSV
  (`POST .../sites/import-csv`). `utils/csv_upload.py` reads the file for
  this import and the camera import.

`scripts/populate_demo_data.py` is the one place that writes deployments
without the rebuild, for generated demo data.

The rebuild and the routes that write statements are tested against a real
PostGIS in `tests/db_ingestion` and `tests/db_api`, see "Running tests".

## SpeciesNet labels

A SpeciesNet project has its own label list, its taxonomy mapping: rows of `latin` (a SpeciesNet taxon) and `common` (the label users
see) in `taxonomy_mapping`, keyed by project. User docs:
`docs/speciesnet-setup.md`. Users make and change the CSV with the AI
taxonomist (`skills/ai-taxonomist/SKILL.md`), which any chat assistant with
web access can follow. In the project settings the list is one row of the
settings card (`SpeciesLabelsRow`), where a fixed-class project has its
Species filtering row: a new CSV is uploaded by Save changes like every other
setting, and the current list can be downloaded as the same two-column CSV.

- **No geofence, no country.** The label CSV is what narrows SpeciesNet to a
  place. A country geofence in front of it only removes information: it
  rolls an out-of-range look-alike up to a broad group before the CSV sees
  it. MegaDetector's own pipeline also drops the geofence when a taxa list
  is set. Projects had a country until v0.22.0; images from before the
  change keep the `raw_prediction` they got after the geofence.
- **Known names only.** `parse_taxonomy_csv` refuses a CSV with a `latin`
  that is not in `speciesnet_taxa()` (the vendored taxonomy), and lists every
  such row. A name SpeciesNet does not know would never match a prediction.
- **One name for the even-toed order.** The pinned model writes it as
  `cetartiodactyla` on most lines and `artiodactyla` on a few.
  `normalize_taxon` (`shared/taxonomy.py`) reads both as `artiodactyla`, in
  the CSV and in the walk-up, so one order row catches all of them.
- **One request.** A SpeciesNet project gets its CSV in the create request
  (`ProjectCreate.taxonomy_csv`), stored in the same commit, so a project never
  exists without its list. `routers/project_taxonomy.py` replaces it later
  and relabels the project's unverified classifications from `raw_prediction`.
- **Labels that disappear.** A project loses a label through a new CSV, or,
  for a fixed-class model, through a narrower species list in the project
  settings. One rule for both, in `services/api/utils/label_changes.py`: the
  label is removed from the detection rules and species reports that use it,
  a rule with no label left is deleted, and a confidence threshold on it is
  deleted. When rules are affected (a threshold alone goes without a
  question), the endpoint answers 409 with the impact and writes nothing until
  the request confirms (`confirm` on the upload, `confirm_label_changes` on
  the project update); the frontend shows `LabelChangeDialog`. After the
  commit every other affected owner gets one email, best effort. The impact
  holds counts and label names only, rules are private to their owner. The
  cleanup compares with the new list, not with the old one, so a label that
  disappeared before v0.23.0 leaves its rules at the project's next change.
- **What a list does to real photos.** Every classification keeps
  SpeciesNet's own answer next to the project's label
  (`classifications.raw_prediction`, stored after the rollup), and no screen
  shows it. To see why photos land on a catch-all, or which answers a label
  holds, ask the database. Read-only, so it is safe on a production server:

  ```bash
  docker exec addaxai-postgres psql -U addaxai -d addaxai_connect -c "
    SELECT cl.species AS label,
           split_part(cl.raw_prediction, ';', 7) AS speciesnet_said,
           count(*)
    FROM classifications cl
    JOIN detections d ON d.id = cl.detection_id
    JOIN images i ON i.id = d.image_id
    JOIN cameras c ON c.id = i.camera_id
    JOIN projects p ON p.id = c.project_id
    WHERE p.id = <project id>
      AND d.category = 'animal'
      AND d.confidence >= p.detection_threshold
      AND NOT i.is_hidden
    GROUP BY 1, 2
    ORDER BY 1, 3 DESC"
  ```

  A label with one big answer under it is missing a row for that answer.
  `cl.species` on a verified photo can still be the label of an older list,
  because an upload only relabels photos nobody verified. Fields 2 to 6 of
  `raw_prediction` are class, order, family, genus and species, for a finer
  look. A label report for users, built on this, was written and dropped on
  18 Nov 2026 as not needed yet (YAGNI).
- **Per detection.** The worker follows MegaDetector's `run_md_and_speciesnet`
  as it runs with a taxa list: the confidence rollup, a public speciesnet
  function (`speciesnet_model.py`), then the CSV walk-up (`shared/taxonomy.py`).
  The walk-up only matches rows that are in the CSV, from species up to
  class; unlike `restrict_to_taxa_list` it allows no parents of its own. Never
  `ensemble.combine()`, that combines one label per whole image.
- **Fallback.** One label, `UNKNOWN_ANIMAL` ("unknown animal"), for a
  prediction that matches no row. Not "animal", which is MegaDetector's
  category. `/api/species/available` adds it to the project's list so rules
  can target it. SpeciesNet's own "blank" is not this case either: it is
  stored as the label "blank", see "Labels that mean nothing is here". A
  classifier result without a top-5 is not this case: it
  fails the image (`read_top5`), because with the pinned speciesnet it only
  means a failure or a changed package (issue #98).
- **No mapping, no label.** The worker reads the project's mapping right
  before classifying, after the early returns, and fails the image when it
  is missing. There are no startup waits, so a fresh server is healthy
  before any project exists.
- **Scientific names.** For SpeciesNet labels they come from the project's
  CSV, only when a label has exactly one row (`scientific_names`).

## Labels that mean nothing is here

A species model can answer that the box MegaDetector drew holds no animal.
SpeciesNet says "blank", other models have a class "false detection",
"empty" or "vide". The design is the one of AddaxAI desktop
(`NON_LABEL_CLASSES` there):

- **The box is kept, with the model's own word as its label** and the
  model's score. For SpeciesNet the walk-up returns `BLANK` for the blank
  line (`shared/taxonomy.py`), a fixed model's class name is stored as it is.
- **One list, one rule.** `NOTHING_HERE_LABELS` in `shared/nothing_here.py`
  is the list for every model, in the stored form of the labels. The rule is
  in `shared/classification_visibility.py`, next to the species thresholds:
  such a classification never shows, whatever its score. Its three forms
  (`visible_classification()`, `visible_classification_sql()`,
  `is_visible_classification()`) are what every count, chart, filter, report
  and alert already reads, so a photo with only such boxes is an empty photo
  everywhere. Never write the threshold comparison out in a query of your
  own: five copies of that SQL once stood next to the shared one.
- **No score check and no setting.** A box the model calls blank is blank.
  On the first SpeciesNet pilot (Namibia, December 2026) this removed 130 of
  203 false boxes, and 15 of 142 real animals with them, mostly small birds.
- **Not a species, so never offered.** `species_labels()`
  (`shared/classification_models.py`) is the class list without these
  classes, for the rules, the thresholds, the species list and the
  verification picker. A label CSV with such a word as a label is refused,
  and so is a verification with such a word typed as a species
  (`save_verification`): an empty photo is verified without observations.
  A fixed-class project's species list cannot leave the class out either
  (`pick_species`): without it a rejected box gets the next best animal of
  the list.
- **The exports leave such a box out.** A photo with only such boxes gets
  the "blank" row of a photo without boxes.
- **The user sees why.** The photo detail names the reason under an empty
  photo (`hidden_by: nothing_here` from `strongest_hidden_detection`). To
  overrule the model, a person verifies the photo with the right species.

A new model with another word for this, such as "bait", adds it to the
list. `tests/shared/test_nothing_here.py` names every model's word and fails
on a model it does not know.

## Outbound integrations

EarthRanger (via Gundi), Sensing Clues (via Central) and WildlifeNL are
delivery channels next to email and Telegram, not mirrors of the database.
A rule with a project channel in `channels` posts one payload per alert
(per camera for camera alerts), with the annotated image attached where
the platform takes one, and the platform shows it to the team behind the
integration. Sent payloads are never updated or deleted, and nothing is
backfilled. User docs: `docs/integrations/earthranger.md`,
`docs/integrations/sensingclues.md` and `docs/integrations/wildlifenl.md`.

What they share:

- The channel is project level. The set of project channels lives in
  `shared/shared/project_channels.py`, and `check_project_channel` in
  `routers/rule_helpers.py` is the one check: only project admins may put a
  project channel on a rule, only when the project has an enabled row in
  `project_integrations` of that kind, and never together with another
  channel. Rule lists take `?channel=<kind>` to show every project rule on
  that channel, `load_rule_row` lets any admin edit those whoever made
  them, and the personal notifications page never shows them.
- `project_integrations` holds one row per project and kind. `config`
  carries the kind's settings (`api_key` for earthranger; `username`,
  `password`, `group_id` and `group_name` for sensingclues; `email` and
  `token` for wildlifenl) and the
  delivery worker stamps `last_sent_at`,
  `events_sent`, `last_error` and `health_status` on it.
  `routers/integrations.py` serves status, get and delete for any kind,
  and configure and test per kind.
- `services/notifications/integration_channel.py` is the coordinator side:
  the site, camera and taxonomy lookups, `build_detection_payload` and
  `build_camera_payload` that pick the vendor builder for the kind, and
  `queue_event`, which writes the notification log row (`channel=<kind>`,
  user = the rule creator) and publishes `{notification_log_id,
  project_id, event, attachment_minio_path}` on the kind's queue. The three
  alert modules have one project-channel block each. A payload without
  coordinates is skipped, nobody can act on it.
- Every integration page is the shared `IntegrationPage`
  (`services/frontend/src/components/IntegrationPage.tsx`): header, about
  box, connection row, rule rows and sheets, disconnect. A page passes its
  texts and its connect form. The rule types a channel offers are the keys
  of its entry in `PROJECT_SHEET_COPY` (`src/utils/channels.ts`), which also
  holds the sheet headers and the row copy.
- Each kind has its own delivery worker with its own queue, heartbeat,
  health row and liveness alert, shaped like the email and Telegram
  workers: no retry, a failed send is logged with the reason and dropped.
  The database side every worker shares (read the config, mark the log
  row, stamp the integration's health) is `shared/shared/integration_delivery.py`;
  a worker binds its kind once with `functools.partial`.
- Development servers: `scripts/restore.sh` deletes the restored
  `project_integrations` rows on a dev box, the same way it drops the
  Telegram bot config, so dev only holds what someone set up there on
  purpose.

### EarthRanger

- The Gundi API key is per project, in `config`. Gundi forwards each event
  to the EarthRanger site the project's Gundi connection points at.
- Payloads are built by the pure functions in `shared/shared/earthranger.py`
  (`build_detection_event`, `build_camera_event`, `build_test_event`), so the
  coordinator, the worker and the API test endpoint agree. `recorded_at`
  is the naive camera-clock `captured_at` localised with
  `ServerSettings.timezone`; a naive timestamp would be read as UTC by
  Gundi.
- Gundi's own dedupe is a one hour content hash, and it stores no id in
  EarthRanger, so the notification log is the record of what was sent.
  Gundi itself retries delivery to EarthRanger.
- Event type slugs (`addaxai_connect_detection`, `addaxai_connect_camera_alert`)
  are constants in `shared/earthranger.py` and must exist on the
  EarthRanger site with the schema from the user docs. Type and detail
  keys carry the `addaxai_connect_` prefix (EarthRanger's
  one-namespace-per-source convention). The plain `addaxai_` namespace
  stays reserved for the desktop AddaxAI, whose events will carry verified
  labels and updates and so get their own type.
- A restored production database carries real Gundi keys, which is why
  restore.sh clears the rows on dev.

### Sensing Clues

- The account that posts (username and password) and the group id are per
  project, in the integration row's `config`. The address is one server
  setting, `config.sensingclues_base_url` (env `SENSINGCLUES_BASE_URL`,
  default the production URL, dev overrides to central-test), because a
  deployment talks to one Sensing Clues and no project needs a different
  one. `client_from_config(config, base_url)` takes the address as an
  argument, so the API and the worker inject the settings value and the
  shared lib stays free of config. One project still cannot post with
  another project's account. The password sits in the row like the Gundi
  key; their API has no application token for the alerts path, only a user
  login, which is why the page and the docs advise a separate account.
- Connecting is a two-step modal (`SensingCluesConnectModal`, slotted into
  the shared `ConnectionRow` via `renderConnectModal`). Step 1 logs in and
  posts the account to `POST .../integrations/sensingclues/groups`, which
  signs in and calls `SensingCluesClient.list_groups`; step 2 is a dropdown
  of the account's groups. Nothing is stored by the groups call, so the
  account travels in the body. Saving then only signs in again, because the
  group came from Cluey's list and is already proven. The API turns a 401
  into a sentence about the account. The address is server-set, so there is
  no per-request address validation any more.
- Connecting seeds one detection rule (`ensure_default_sensingclues_rule`
  in `routers/integrations.py`): species `null`, all sites, channel
  sensingclues, cooldown the project's independence interval (30 when it
  is off), and only when the project has no Sensing Clues detection rule
  yet. A `null` species list on any detection rule means every label, the
  same way a `null` `site_ids` means every site; the matcher, the validator
  and the rule editor all treat an empty labels selection as all.
- Their `type` (observationClass) is `detection` for what a camera saw
  (animal, person, vehicle) and `note` for camera condition alerts, theft
  watch and the test observation. Agreed with Sensing Clues, September
  2026.
- `GET /projects` is the only read we make, and it costs something: for
  roughly one to five seconds afterwards every call by that account is
  refused with a 401, a fresh login included. Measured against
  central-test on 8 September 2026 and reported to Sensing Clues. So it is
  called from the setup screen only, never on the delivery path, and
  `SensingCluesClient._request` waits `RETRY_AFTER_401_SECONDS` and tries
  once more on a 401 so an observation sent inside that window is not
  lost.
- The account's numeric id, which every observation must carry as
  `userid`, comes from the login response (`user.username`, despite the
  name), so nobody types or stores it.
- Payloads are built in `shared/shared/sensingclues.py`. An animal is an
  `animal_sighting` with the generic `species` field plus `latinName` (we
  never know the class of a label, so the class-specific fields are not
  used); person and vehicle are `human_activity` with a transport; camera
  alerts are a `point_of_interest` alert with our trigger name in
  `values.addaxAI.alert`. The observation id is ours (`uuid4().hex`), so a
  redelivered message updates the same observation. The client adds
  `pid`, `user` and `userid`. Facts confirmed against central-test are in
  the module docstring.
- The worker downscales the annotated image to 800 px before attaching it
  (Cluey wants about 100 KB) and builds one client per message from the
  project's row. So it logs in once per observation and keeps no token
  between messages: a changed account takes effect on the next one with no
  restart, and a token cannot go stale. Point a dev project at
  `central-test.sensingclues.org` so nothing from dev reaches a real group.

### WildlifeNL

- Agreed with WildlifeNL (Utrecht University) in November 2026: facts
  only, no photo and no link. The detection carries the scientific name,
  the camera ID as `deploymentID`, `sensorType: visual`, the location,
  `start` and `end` (both the capture time, localised with
  `ServerSettings.timezone`) and one `animals` entry per counted animal
  with the confidence as a percentage. Built by `build_detection` in
  `shared/shared/wildlifenl.py`.
- Detection rules only. `DETECTION_ONLY_CHANNELS` in
  `shared/project_channels.py` holds it out of camera condition and theft
  watch rules (`DEVICE_RULE_CHANNELS` in `routers/rule_helpers.py`), and
  `build_camera_payload` has no branch for it.
- Only species WildlifeNL knows. Their API answers a detection for any
  name outside its own species list with a 404 (29 names on the test
  server, 4 Dec 2026: 14 of the 38 DeepFaune labels match, and no class or
  family name does). So a WildlifeNL rule names its species, "all labels"
  is refused, and each label must be one WildlifeNL knows.
  `wildlifenl_labels` in `routers/integrations.py` is the one answer: the
  project's labels whose scientific name (`utils/taxonomy_lookup.py`) is on
  the list read from `GET /species/` with the project's token. It feeds the
  rule dialog (`GET .../integrations/wildlifenl/species`) and the rule
  check (`_check_wildlifenl_species` in `routers/detection_alert_rules.py`).
  The list is read live and not stored: it is only asked when an admin
  opens the dialog or saves a rule. An update checks only when the species
  or the channel change, so a rule can always be paused.
- The login. The API has no keys: `POST /auth/` emails a code to an
  address, `PUT /auth/` trades it for a bearer token. Tokens do not
  expire. Sending needs the `data-system` role, which the WildlifeNL team
  grants, by their convention to an organisation account and not to a
  person. `WildlifeNLClient.can_send` reads the role from the account's
  profile; connecting and the test button both ask it
  (`require_can_send`). The row stores `email` and `token`; the worker
  reads the token per message. A send refused for the login (401) or the
  role (403) is recorded with `CANNOT_SEND`, the same sentence the page
  shows, so the integration page and Needs attention say what to do.
- The test button asks `can_send` and posts nothing, because a test
  detection would stay in their open data and could raise an alarm for app
  users near the project.
- The address is one server setting, `config.wildlifenl_base_url` (env
  `WILDLIFENL_BASE_URL`), default the live API. Dev, and a server in a
  pilot, point it at `https://test-api-wildlifenl.uu.nl` in host_vars.
- No default rule is seeded on connect, unlike Sensing Clues: what goes to
  an open data platform is picked on purpose.

## Activity log

Who did what, and when: one line per action of a person or an API key. The
page is under Admin tools for a project admin (`pages/ActivityLogPage.tsx`)
and in the account menu for a server admin
(`pages/server/ServerActivityLogPage.tsx`), with one body
(`components/ActivityLog.tsx`) and two routers (`routers/activity.py`).

**Writing a line.** A write route calls `record_activity`
(`utils/activity.py`) before its commit, so the line is saved with the change
or not at all. An update takes a `snapshot` of the row first and passes
`changed(before, row)`, the old and new value of each field that differs. An
update that changed nothing leaves no line. A field in `SECRET_FIELDS` is named
as changed without its value, also inside a JSON config. A secret is known by
its name only, so `tests/api/test_activity.py` lists the columns of the tables
that get a snapshot, and a new column fails there until it is looked at.

An edit of many cameras or sites at once (tags, notes, habitat, SIM end date)
writes the same line per item as an edit of one, so what it overwrote stays in
the log. A delete keeps what went with it: the photos of a camera, the date and
work of a visit, the period of a correction. Photos come in thousands, so an
action on many photos passes `names` instead of `target`: one line, with the
count and the first 100 names in `target_label`, so the search finds them.
Things of several projects get a line per project (`record_per_project`).

```python
before = snapshot(site)
site.name = body.name
await record_activity(db, user, "site.update", project_id=project_id,
                      target=site.name, details=changed(before, site))
await db.commit()
```

**What a line holds.** Codes and values, never sentences: `action` is
`group.what` from `ACTIONS`, and the page turns it into words in
`lib/activity-texts.ts`, with the readable name of each field. The group is
the type filter of the page. The actor and the project are kept by name as
they were, and the table has no foreign keys, so deleting a user or a project
leaves its lines readable. Lines are only added. No route changes or deletes
one.

**The guard.** `tests/api/test_activity_guard.py` reads every write route and
fails when it neither calls `record_activity` (in its own body, a function of
its file, or a function it imports from another API file) nor is listed there
with a reason. A new route without either fails CI. The same test checks that
every action code has a text in the front end.

What is left out on purpose: logins and a user's own account, likes, test
sends, read-only POSTs, the work of the pipeline, and for now the personal
alert rules, reports, reminders and preferences (`NOT_YET_LOGGED`).

## API keys and the public API

The integrations above send data out. This is the other way: another
platform reads from Connect with an API key. The user documentation is
`docs/api.md`.

Two rules keep keys apart from people, and neither has an exception:

- **A key works only on `/api/v1`, and `/api/v1` accepts nothing but a
  key.** A key starts with `aac_` and is not a JWT, so every route of the
  web app refuses it without knowing about keys. No route accepts both.
- **A key cannot manage keys.** The routes of the API keys pages
  (`routers/api_keys.py`) take a logged-in admin.

Where things are:

- **What a key is**: `auth/api_keys.py`. The scopes (`SCOPES`), making and
  hashing a key, `key_status` (active, expiring, expired) and the check at
  the door (`authenticate`, with `api_key` and `require_scope` as the
  dependencies around it). `key_status` is the one rule for the page, for
  Needs attention and for the door.
- **The table**: `api_keys`. A key belongs to a project, or to the whole
  server when `project_id` is NULL, and never to a person: it keeps
  working when the admin who made it leaves. Only a SHA-256 of the key is
  kept, which is enough for 32 random bytes (the same reasoning as the
  recovery codes). Revoking deletes the row; the log line is what is left.
- **The pages**: `routers/api_keys.py`, two routers on the same three
  functions. The list of a project also holds the server keys, marked
  `server_wide`, because they work in the project too. A key is revoked
  through the router it belongs to.
- **The public API**: `v1.py`, a FastAPI app of its own that `main.py`
  mounts on `/api/v1`. Its reference at `/api/v1/docs` lists only its own
  routes, and `/api/docs` does not list them. The middleware of the main
  app (request log, database session) wraps it; its exception handlers
  and dependency overrides do not.
- **The browser**: `components/ApiKeys.tsx` is the body of both pages. It
  has the words for each scope.

The camera list is built from `camera_responses` (`routers/cameras.py`),
the rows of the Cameras page, so another platform sees the health people
see. A project key filters on its project, a server key does not filter.
`site` and `gps` are only filled for a key with `locations:read`.

**`/api/v1` is a promise to other people's code.** A field can be added.
A field that is out is never renamed, removed or given another meaning,
and a list that is complete today does not get pages tomorrow. A change
that breaks a reader goes in `/api/v2`. So before adding an endpoint:

- Give it its own response model in `v1.py`, never a model of the web app.
  Those change with the pages.
- An endpoint that can grow large (detections, images) gets a cursor from
  its first day.
- A new scope is one name in `SCOPES` and one entry in `PERMISSIONS` in
  `ApiKeys.tsx`. Name it `thing:read`, and keep the list short: a scope
  nobody can explain in one line is too fine.

`GET /api/v1/cameras` leaves placeholder cameras out, like every camera
list (see Placeholder cameras).

One scope writes: `cameras:add`, for `POST /api/v1/cameras`. It adds
cameras by the rules of the form and the CSV import, through the same two
helpers (`camera_in_service` and `new_camera` in `routers/cameras.py`),
and it never changes, moves or removes a camera. That limit is the point:
Connect stays the owner of the camera list, and another platform cannot
get into an argument with it about what a camera is. A camera that is in
the project already answers `exists` and is left as it was, so a caller
can send its whole list again. Each camera is inserted in a savepoint of
its own, so two calls at the same moment cannot break each other. A
request to update or remove cameras with a key is a new decision, not a
small extension of this one.

Not built on purpose: a rate limit per key (nginx limits every address on
`/api/`, and a key cannot be guessed), editing a key (revoke it and make a
new one), and an audit table (create and revoke are log lines).

`scripts/restore.sh` deletes the keys on a dev server, as it does with the
integration rows: a key that a platform holds for production would open
the restored copy too.

The request log cannot say which key asked, because the route runs in
another task than the middleware. `authenticate` writes its own line,
"API key used", with the key id and the same `request_id`.

## Photos without a site

A photo reaches its site through `images.deployment_id`. A camera without
GPS has photos with no deployment until a person sets its site (Add
deployment in the camera panel). The rule for those photos:

- **Counted where no place is needed**: totals, species, activity, the
  Observations export (with an empty site).
- **Left out where a place is needed**: map, occupancy, timeline, the
  trend per 100 trap nights, and the spatial, detection history and
  Camtrap DP exports. Camtrap DP requires a location on every deployment,
  so leaving them out is forced. Never a made-up place.
- **Said where left out**, in `components/sites/NoSiteNote.tsx`: "56
  photos have no site yet and are not on this map", with a link for
  project admins to the cameras that have them.
  - Always inside the card it explains, as one part of its info line
    (`ui/CardCaption`): Insights map, Sites map, occupancy, timeline, and
    on the Dashboard the trend and the mini map.
    `useNoSiteText(projectId, consequence, hidden, link)`, with `hidden`
    set when the page has a site filter, and `link` false on the mini map
    (the whole card is one link). Also in an empty state, so a project
    whose cameras all lack GPS still learns why.
  - Exports: silent until someone downloads spatial, detection history or
    Camtrap DP; then a `ConfirmDialog`, "Some photos are left out", with
    Download anyway.
- **The number** comes from the cameras list (`useUnplacedPhotos`, the
  sum of `unplaced_photo_count`), so it equals the camera panels and
  follows a fix at once. It is the project total, not narrowed to the
  page's dates or species. Null for a viewer with a site list, who never
  sees these photos (`site_image_clause` fails closed).
- **Images** and **Curation** take `site_id=none` for these photos
  (`image_site_filter` in `utils/site_scope.py`); for a viewer with a site
  list "none" matches nothing. A camera's "photos have no site yet"
  line links to both pages with the right filters (`imagesHref` and
  `curationHref` in `lib/panel-links.ts`). The Edit and Add deployment
  form has no links (removed 29 November 2026): it is about site and
  days, and it is opened from a card or that line, which have them. Other site filters have no "none": on the server they are
  hand-written SQL in about ten places, and the views need a place anyway.
- **The trend** asks the daily trend helpers for `placed_only`, because it
  divides by trap effort, which only knows deployments.
- Not counted: photos of a deployment whose site was deleted (they have a
  deployment and no site). The rebuild always gives a site, so this is
  rare; the Map's About text names it.

## Placeholder cameras

A bulk upload to a chosen site that names no camera still needs a camera
row, because photos and deployments hang on one. It gets the placeholder of
that site: device id `bulk-cam-<site id>`, one per site, reused, marked
`cameras.is_placeholder` (`_get_or_create_synthetic_camera` in
`routers/bulk_upload.py`). The rule, since 9 December 2026: on screen and in
messages a placeholder is no camera.

- **Lists and counts leave it out**, with the plain condition
  `Camera.is_placeholder.is_(False)` or `NOT c.is_placeholder`: the camera
  list (and with it every picker, filter and the map colours), tags, To do,
  the camera totals, the camera count of a site, the cameras export,
  `GET /api/v1/cameras`, the email report and the excessive images alert.
- **It has no name.** Where a camera stands as the camera of a photo, a
  deployment or an upload, the API sends null, by the one rule in
  `shared/shared/camera_names.py` (as SQL text, as expression and for a
  loaded row). The front end prints "Not known" through `cameraLabel`
  (`components/deployments/format.ts`) and gives no link.
- **Export files keep the device id**, because a file needs an id: Camtrap
  DP, observations, spatial.
- **Its photos, deployments and effort are untouched.** They are real
  survey data of the site.

Left alone on purpose: the single camera routes by id (Edit on its
deployment card reads them), the project delete preview (it lists the
placeholder with its photo count and no name, or it would understate what is
destroyed), and the alert scans, which never fire for a camera that never
reported.

Known limits. A placeholder's photos without a site are in no "photos have
no site yet" number; they arise only when Edit shortens its deployment or the
worker stops before the statement, and show as "No site" on the upload's row.
An upload without a camera cannot be split over two sites afterwards, that
took Add deployment in the camera panel: delete its photos and upload in two
parts. Photos never move from a placeholder to a camera registered later.

## Needs attention (To do)

The one nudge of the app (decided 24 November 2026): an icon in the top bar,
next to the avatar, with what needs somebody now. Users see it as "Needs
attention" (the panel has no title, the tooltip and empty state use the
name); the code calls it To do (`TodoMenu`, `/api/todo`, `utils/todo.py`).
Not "To do" for users: most lines are states of the project, not tasks you
tick off. It replaced the sidebar
badges, the "Needs attention" bar and the Dashboard species banner, which
used different limits for the same thing and which people learned to ignore.

- **A line is state, not a message.** No read state, no dismiss, no history,
  no table. A line is there while its rule holds and leaves when it is fixed.
- **The server decides** (`services/api/utils/todo.py`, `GET /api/todo`):
  per project a list of `{kind, count}`, plus server lines for server admins.
  Only lines with something open, only projects with lines.
- **The browser words it** (`src/lib/todo-lines.ts`): text and link per
  kind. Every link opens the page with the filter that shows exactly the
  counted rows. `TodoMenu.tsx` groups them: inside a project only that
  project (For you, then its lines). Outside a project an accordion: Server
  first and open (server admins), then one closed group per project, those
  with something new first, a "3 new" pill on each header, and a Dismiss
  all per open group so you never dismiss lines you did not see.
- **Who sees what:** a line goes to whoever can act on it.
  - Every member: camera health, fixed in the field (inactive, low battery,
    SD nearly full, rejecting files), at the sites they may see; a
    site-restricted viewer gets no rejecting line, they see no rejections
    anywhere. And their own service tasks, which they can mark done.
  - Project admins also: suspicious moves, photos without a site, SIM cards
    expiring, failing integrations, others' overdue tasks, choose the
    species. Only admins can fix those in the app.
  - Server admins also, outside a project: services not running, files of
    unknown cameras, Telegram not set up, a newer release.
- **One set of camera rules.** The camera lines count the same rows as the
  Cameras page (`camera_responses` in `routers/cameras.py`) and their flags,
  whose limits live in `shared/camera_status.py`: battery under 30, SD over
  80, SIM expiring before the 1st of the month after next. The email report
  and the SIM email read them too. Retired cameras and cameras that never
  reported never warn.
- **Each line has the icon of the page it opens** (Deployments, Cameras, Service,
  Settings, the integration, System health, File management), so it shows
  what it belongs to. Broken things (inactive, rejecting, a failing
  integration or service) come first in their group.
- **Dismiss makes a line quiet, for you only.** Every line stays in the
  list; a new one is loud (bold, light background, counted on the icon), a
  dismissed one is a plain row you can still click. Dismiss on hover, or
  Dismiss all at the bottom. A dismissal (`todo_dismissals`) remembers the
  items the line held: camera, move, task or file ids (`keys` on each item,
  never sent to the browser). The line turns loud again when an item
  appears that was not there; the API keeps only the keys still in the
  line, so the same camera failing again after it recovered is new too.
  A line back after a dismissal shows the total and a "1 new" pill.
  Dismiss sends the keys the user was shown, and only keys still in the
  line are stored: a camera that arrived while the panel was open stays
  new, and nobody stores keys they cannot see.
  Species and Telegram have nothing to add, so once dismissed they stay
  quiet. Why: a count that never changes teaches people to ignore the icon
  (badge fatigue), and hiding would lose the overview. The read model of
  Discourse and Gmail, with the resurfacing of Sentry's "archive until
  escalating" and Linear's snooze. Per person, so nobody quiets a problem
  for someone else. Decided 25 November 2026, replacing a shared "Not
  needed" on three lines.
- **A newer release** (`utils/latest_release.py`, issue #104): the
  notifications worker downloads the `VERSION` file of the latest release
  once a day (`services/notifications/latest_release.py`) and keeps the tag
  in Redis. The API reads it there and compares it with `VERSION`. A server
  without the worker, such as one on the `demo` profile, has no line. The tag is the key of
  the line, so a dismissed line turns loud again at the next release. It
  speaks only when both are
  `vX.Y.Z` and the latest is higher, so a dev server on `main` is never
  nagged, and a failed check logs a warning and shows nothing. The line
  opens the update guide in a new tab, the only line that leaves the app:
  updating is done on the server, not in the UI. There is no email, the
  line covers the request.
- **Fresh:** polled every 5 minutes, and any successful change in the app
  refreshes it (`MutationCache` in `src/lib/query-client.ts`).
- **Adding a nudge:** count it in `_lines` with the keys of what it counts, add its kind to
  `todo-lines.ts`, add a test in `tests/db_api/test_todo.py`. An unknown
  kind is ignored by an older browser.

## Camera liveness status

The `active / inactive / never_reported` badge has one rule, in
`shared/shared/camera_status.py`. It is driven by **last contact**: the most
recent moment a camera reached the server, either with a daily health report
or with a live image.

- Never use health reports alone. Some camera models send no daily report at
  all (INSTAR), and report parsing can break while the camera keeps sending
  photos. A report-only rule marks those cameras silent forever.
- Always pass server receive times (`CameraHealthReport.created_at`,
  `Image.ingested_at`), never the camera-clock columns (`reported_at`,
  `captured_at`). A camera trap clock is often unset or years off at
  deployment. The helper raises on a naive datetime so a camera-clock column
  cannot be wired in by accident.
- Only `Image.origin == 'live'` counts. A bulk upload is an SD card carried
  in by hand, so it must never make a stolen camera look alive.

A camera that was retired is `retired`, whatever its last contact: it left on
purpose, so it is neither alive nor silent. A row of the deployment timeline is
a site, and takes the status of its liveliest camera that is not retired
(`_site_status` in `services/api/utils/timeline.py`).

The API side gets the timestamps from `fetch_camera_recency` in
`services/api/utils/camera_recency.py`, which returns both clocks in two
grouped queries. The camera alert rules and the theft watch define contact the
same way, so all of them agree.

## Trend page

Insights > Trend draws the detection rate over time with its uncertainty.
The desktop AddaxAI has the same page with the same statistic
(`backend/app/api/crud/rate_trend.py` there). A change to a rule below goes
into both, so the two apps keep showing the same thing.

The rules, in `services/api/utils/rate_trend.py`:

- **The place is the sampling unit.** A site, or a "Merged sites" group as
  one place. `PLACE_POOL_SQL` in `shared/shared/independence_filter.py` is
  the one definition, used by the event grouping and by the effort query, so
  events and effort cannot disagree on the place.
- **Per place and period, rate = detections / trap nights × 100.** A
  detection counts individuals, the sum the dashboard trend uses. Effort is
  `shared/shared/effort.py`, and cameras at one place on the same day add up.
  A place with effort and no detections is a rate of 0.
- **A place counts in a period when it was active on at least 80% of its
  days** (`MIN_ACTIVE_SHARE`), counted over the whole calendar period even
  where the date filter cuts it. A period without such a place is a gap, not
  a zero.
- **Per period: mean, SD and 95% interval** over the places, mean ± t × SD /
  √n with t from Student's distribution, the lower bound stopped at 0. One
  place gives a mean only.
- **Periods are ISO weeks and calendar months**, never days: a site rate
  over one day is a 0 or a spike.
- **Photos and deployments without a site are left out.**
- **Always independent events**, with an interval of 0 for a project that
  sets none, as Group size does.

`GET /api/statistics/rate-trend` returns `series`, one per line. Without
`per_species` that is one series with `species` null, every species in the
filter summed. With it, one series per species in the filter, which must
hold 1 to 4 (`MAX_SPECIES_LINES`). The effort side is the same for every
series and is computed once.

The page (`pages/insights/TrendPage.tsx`) has one control for this, Lines:
Summed, Per species, One chart per species. The last two are the same
request, drawn differently. Lines is not a filter, but it is the main choice
of the page, so it sits in the filter bar like Metric on the Map, and Site
tags make room in More. Period is under Display.

Two things differ from the desktop app on purpose: effort and events follow
this app's own rules, and t comes from scipy where the desktop reads a table
rounded to three decimals, so the interval differs in the second decimal.

The maths is tested without a database in `tests/api/test_rate_trend.py`,
with the cases and numbers of the desktop app, and the endpoint in
`tests/db_api/test_rate_trend.py`.

## Rejected files

A file ingestion refuses is moved to `<upload_root>/rejected/<reason>/` and
gets one row in `rejections` (`shared/shared/models.py`). The row is the
record: reason, details, EXIF, device id, `camera_id` and `project_id`
resolved at reject time, and `source_path`, where the file sat under the
upload root before the move. There is no sidecar file. Every reader (Live
feed, the per-camera count and tab, File management, the daily alert) reads
the table; nothing scans the filesystem at read time.

- `camera_id` is set only when the device id was readable before the
  reject (missing or invalid GPS, missing date). Those rows count on the
  camera. Rows without one (no metadata, unknown camera model) show only on
  the server-admin File management page.
- Reprocess moves the file back to `source_path` (`reprocess_destination`
  in `services/api/routers/ingestion_monitoring.py`), so a path-based
  profile identifies it again. Rows from before the column existed have
  NULL and fall back to the upload root; they age out.
- Site-restricted viewers see no rejections anywhere: a rejection has no
  site, fail closed. The API sends `rejected_count_recent: null` for them
  and the UI hides the column, the filter and the tab, so the number is
  never a false zero.
- One query per camera list (`fetch_recent_rejections`) over the last
  `REJECTED_RECENT_DAYS` (7) gives a count and the latest rejection time.
  The count drives the Rejected files column (off by default) and the
  slide-out Overview row. The Rejected tab lists every row still kept and
  splits them on the same cutoff (`recent` flag): recent open, older
  collapsed. Users see "recent" and "older", never 7 days. On drenthe 30 of
  30 cameras had a rejection in 30 days, 24 of them exactly one old setup
  shot; only 2 had rejected anything that week.
- The warning is a state, not a count. A camera is *rejecting* while its
  latest rejection in that window is newer than its latest live image
  (`is_rejecting` in `shared/shared/camera_status.py`, server receive
  times, bulk uploads never clear it). It drives the To do line ("N
  cameras rejecting files"), the Cameras filter, and the daily rejection
  rule, which fires only for cameras with N or more in the last day that
  are still rejecting at run time. The reason is the drenthe battery round
  of 29 Oct 2026: 19 cameras rejected a photo or two before their GPS fix
  and all recovered the same day, but a count kept the chip on for a week.
  Camera 29 there, 106 rejections and never a good photo, stays flagged.
- Rejected files have no stored thumbnail. List views ask the live-feed
  image endpoint for `?thumb=true`, which downscales on the fly
  (`REJECTION_THUMB_WIDTH`); a camera with 50 rejections is a few hundred
  KB instead of 20 MB of originals.
- File management shows what is inside a rejected file, through two
  server-admin routes in `ingestion_monitoring.py`: `/image` and `/text`.
  The files are untrusted, every camera shares the FTPS password, so three
  rules hold. The server decides the kind from the extension ingestion
  routes on (`preview_kind`, with `base_extension` from
  `shared/upload_names.py`): jpg and jpeg are a photo, txt is text, anything
  else has no preview. A photo is decoded and saved again at 1280 px, so the
  uploaded bytes never go to a browser. Text is cut at 64 KB and sent as a
  JSON string. The photo is not blurred, because most of these rows have no
  project to take the blur setting from, and every view writes "Rejected
  file preview served" to the API log with the viewer.
- Retention is 30 days, files and rows together, in
  `cleanup_old_rejected_files` (`services/ingestion/main.py`). Every count
  is therefore "within the last 30 days" without a parameter.

## The bulk upload line

A browser tab sends one bulk upload at a time. Folders confirmed while one
uploads wait in the tab's line (`services/frontend/src/lib/bulkUploadStore.ts`)
and go up in the order they were added. One runner, `drain`, starts every
upload. The rule:

- An upload that started and ended, as done, paused or stopped, lets the
  next one start.
- An upload that could not start (the job was refused, no connection) goes
  back to the front, and the line stops with the reason until the user
  clicks Continue.

A new folder gets its server job only when its turn comes, so the disk check
and `MAX_CONCURRENT_JOBS_PER_PROJECT` (50) in `routers/bulk_upload.py` see
the state of that moment. The line lives in the tab only: closing the tab
asks first, and the folders that still wait are lost.

The table (`components/bulk-upload/`) shows waiting folders as rows next to
the server's jobs, and a row click opens the upload's panel (`UploadSheet`)
with its details and actions. `uploadStatus` in `upload-rows.ts` is the one
place that decides what a row's status says.

The Site column shows where an upload's photos are today, also for an
upload whose photos found their site by GPS. Until it has photos in the
project it shows the site chosen for it, if any. `_photo_tally` in
`routers/bulk_upload.py` reads the sites and the progress count in one
pass over the photos, because the list refreshes every 5 s while an
upload runs.

With many jobs waiting, the bulk worker skips a message for a job that is
no longer `processing` (stopped while it waited) and for a job with nothing
staged (a second message after a restart). After a restart it also meets
every job that only waits for its analysis: such a job keeps its total, the
photos it created plus the skipped ones, and is closed by the list once they
are all analysed. `tests/db_ingestion/test_bulk_worker_guards.py`.

## SPARROW units

A SPARROW unit is Microsoft's edge device for camera traps: a Raspberry Pi
with its own Wi-Fi for the cameras, MegaDetector on board and Starlink to the
server. It speaks the device API of Sparrow Studio. `sparrow-receiver` serves
that API with Microsoft's `sparrow-comm` package and writes each photo into
the upload folder, so ingestion stays the only way in.

The flow:

1. The camera puts a photo on the unit over FTP, named
   `<camera name>_<channel>_<YYYYMMDDhhmmss>.jpg`. The installer names the
   camera after its serial number (for a Reolink, the UID in the app's device
   info), because the camera name becomes the device ID.
2. The unit runs its model and posts the photo to `/v1/uploads/image`.
3. The receiver writes it to `<upload root>/SPARROW/<file name>`, hidden first
   and then renamed, as Pure-FTPd does.
4. Ingestion matches the `SPARROW` path profile (`shared/shared/camera_profiles.py`):
   device ID and camera clock from the file name, no GPS. From here it is a
   photo like any other: the camera must be registered, and the photo has no
   site until someone adds a deployment.

**What the units send** is set per server: three host_vars, passed as env to
the receiver, which answers the unit's model settings call with them (Studio
column names in `device_settings`). The unit asks every minute. The settings,
their defaults and their effect on people and boxes are on the user page,
`docs/cameras/sparrow.md`, with the setup of a unit. The switch is
`sparrow_enabled`: the compose profile `sparrow` plus `/v1/` in nginx, on
HTTPS only.

Known limits:

- The unit opens and saves every JPEG again, so Connect never gets the
  camera's original bytes.
- Metrics and audio are not kept.
- The keys live in `data/sparrow-receiver/sparrow-comm.db`, a host folder in
  the nightly backup (`scripts/backup.sh`). Without it, every unit would
  need onboarding again.
- `sparrow-comm` is alpha and pinned. The receiver runs on Python 3.12, the
  only service that does.

## Broken uploads that the camera sends again

Measured on lab, Namibia, Nov 2026, one Willfine 4.0T CG on a weak link:
an upload breaks halfway, the camera sends the rest as a loose piece 7 to
51 s later, then sends the whole photo again 25 to 125 s after the first
copy. Ingestion used to take every piece at once, so 94 photos were stored
twice (mostly truncated next to complete) and the loose pieces were
rejected as `validation_failed`.

So a profile can hold incomplete photos (`resends_broken_uploads` in
`shared/shared/camera_profiles.py`, on for Willfine-2025 only; turn it on for
another model only after measuring it). The rule lives in
`services/ingestion/resend_hold.py`, the file moves in `main.py`
(`_hold_step`, `release_held_images`):

- Complete means the file ends with the JPEG end marker `ff d9`. A complete
  photo enters at once, as before, and held copies of it are dropped.
- An incomplete photo moves to `uploads/held/`, for `HOLD_SECONDS` (180)
  counted from its first copy. Same photo is the same camera, file name and
  camera clock second, the key of `shared/shared/bulk_dedup.py`.
- When the hold is over, the biggest held copy enters as it is. Truncated
  photos are never blocked, they still hold useful pixels.
- A copy of a photo that is already an image is rejected as `late_duplicate`,
  on its camera, with a warning. Frequent late copies mean the hold is too
  short.
- The held file's name carries the photo key and its arrival time, so a
  restart loses nothing; the startup run of `release_held_images` picks them
  up. The watcher and the startup scan skip `held/` like `rejected/`.
- An incomplete photo, and its alert, shows up to 3 minutes later.

The loose pieces stay `validation_failed`. Joining them to the held copy was
built in commit `19aeb3ae` and taken out as too fragile: it pairs pieces by
file name and arrival order, and a wrong pair gives a corrupt photo that
looks complete. Whether to bring it back depends on how the camera continues
a broken upload, which the verbose FTP log (`ftps_verbose_log`) shows. With
`REST` Pure-FTPd can join by offset itself, if the hold leaves the first
piece in place; with `APPE` or a plain `STOR` only our own join works.
`scripts/remove_resent_copies.py` removes the doubles stored before this.

## Verifications copied onto the next photo

Until v0.24.1 the photo window kept the previous photo and its form on
screen while the next one loaded, and a quick second Enter or 0 saved the old
rows onto a photo nobody had seen (SPW, November 2026). The rule that stops
it is in `FRONTEND_CONVENTIONS.md`, "A form saves the record it shows".
`scripts/flag_copied_verifications.py` finds the old cases and gives them the
image tag "check verification", without changing the verification itself.
Its docstring has the rule, which is a guess with false positives and misses.
Dry run first, `--remove` takes the tag off again.

## Service tasks and visits

Two tables, one history. `camera_maintenance_events` is the service log
(a visit: date, actions, performer, note). `camera_service_tasks` holds
open work only. Completing a task inserts the visit and deletes the task
in one commit; cancelling deletes it. There is no status column: open
means the row exists, overdue is derived on read (`is_overdue`, due date
before today in the server timezone). Everything lives in
`services/api/routers/service.py`, project scoped under
`/api/projects/{id}/service-visits` and `/service-tasks`, so one
`camera.project_id == project_id` check covers access and membership.
User docs: `docs/service.md`.

- Stored per camera, shown by site. A visit's site is the newest
  deployment that started on or before its date (end dates ignored, a
  bulk-upload deployment ends at its last photo while the camera stays),
  a task's site is the camera's current site. Both come from `site_of_camera` in
  `utils/site_scope.py`, which is also what the viewer scope filters on,
  so a row without a site is invisible to a restricted viewer.
- Every member reads, admins write, with one exception: whoever a task is
  assigned to may mark it done, as their own work (`complete_tasks`), so a
  viewer in the field can close what Needs attention shows them. Planning,
  assigning and cancelling stay with admins. The frontend has one place to act,
  the Service page; the camera and site slide-outs only summarise
  (`ServiceSummaryRows`) and link there.
- The action vocabulary is `ACTION_LABELS` in `service.py`, mirrored in
  `services/frontend/src/lib/service-actions.ts` and pinned by
  `tests/api/test_service.py`.
- The assignment email is sent by the API after the commit, best effort,
  one per request, never to yourself (`_email_assignee`).

## Worker liveness

Every long-running worker proves it is alive by stamping a Redis key with
the current UTC time. One writer, `RedisQueue.stamp_heartbeat`, and one
staleness rule, 15 minutes, in `shared/shared/queue.py`.

- Queue consumers stamp inside `consume_forever` and
  `consume_forever_priority`, at the top of the loop and **before** the
  pop. That asserts "the loop is alive", not "the process exists": a
  callback wedged on a hung inference never comes back to stamp again.
- The BRPOP timeout is therefore finite (`HEARTBEAT_TICK_SECONDS`). An
  idle worker has to return to the loop top and tick, or a quiet night
  would look like an outage.
- Ingestion consumes no queue, it watches the filesystem, so it stamps
  from its own loop and only while the watchdog observer thread is alive
  (`heartbeat_due` in `services/ingestion/main.py`). Watchdog can die
  while the process survives, and nothing would be picked up again. So
  the loop also exits when the thread is dead (`exit_if_watcher_died`):
  Docker restarts the container and the startup scan takes in what
  waited in `uploads/`. An exception in an event handler kills the
  thread, which is what a schema mismatch during an update does.
- No TTL on the keys, so the last seen time survives a restart, and a
  missing key means the worker never ran against this Redis.

Two readers, and they must agree: `/api/health/services` for the page,
and `check_delivery_liveness` for the hourly alert. Never judge a worker
by whether its queue is readable. A queue accepts publishes with no
consumer, so that reported three dead workers as healthy for months.

The queue-depth trigger applies to the delivery workers only. For the
pipeline workers a deep queue is a normal backlog, not a fault.

## Usage numbers

How many servers run AddaxAI Connect, without knowing which ones.

Every release has its `VERSION` file attached. Each running server downloads
it from the latest release once a day, at a random moment of the day, for
the update line of Needs attention
(`services/notifications/latest_release.py`). GitHub counts the downloads of
a release file, and that count is the only thing that comes back: no
address, no version, no name. So there is no setting to switch it off, and
[privacy](docs/privacy.md) says in one line that GitHub counts the question.

`.github/workflows/metrics.yml` saves the number every Monday, because
GitHub keeps no history of downloads. It adds one row to
`metrics/version_downloads.csv`: the downloads of `VERSION`, summed over all
releases, and `live_servers`, which is the number to read. It is the growth
of the total since the row before, divided by the days between the two
(`add_row` in `.github/scripts/fetch_metrics.py`). Only the growth means
something: the total started at 7, from tests and the dev server, and every
server downloads from the latest release. The first row has no
`live_servers`, and the number is an average with one decimal.

Views and clones of the repo are not saved. Clones are not installs: more
than half came from our own CI when it was measured in December 2026, and
GitHub does not say who the rest are.

What the number is not:

- A person or a bot that opens the file adds one, so it is slightly high.
- A server counts from the release that has this, v0.34.0. Older ones ask
  the GitHub API, which counts nothing.
- A server on the `demo` profile, or one that cannot reach GitHub, is not
  counted.
- GitHub does not document how it counts. Tested on 29 Dec 2026: two
  downloads within seven seconds counted as one, also from two addresses,
  and two downloads two minutes apart counted as two. The count shows up
  about ten minutes later. That is why the servers spread over the whole
  day, and why the number is a lower bound that gets lower as servers are
  added.
- A server that restarts before its moment of that day skips the day.

The job never runs at start-up, or every restart would count as a server.
A release without the file silences the update line and the count, so the
`release-partner` skill attaches it and checks the address.

## Server hardening

Set by the `security` ansible role, checked afterwards by `security-check`.

- **Firewall.** ufw denies incoming by default. Open: SSH, 80, 443, 21, 990
  and the passive FTP range. Postgres and Redis stay on the docker network
  and are never published to the host.
- **Published ports are loopback only.** Docker writes its own iptables
  rules and bypasses ufw, so `"8000:8000"` in compose is open to the internet
  whatever ufw says. Until Nov 2026 the API (8000) and the frontend (3000)
  were reachable that way over plain HTTP, past nginx, TLS and the rate
  limits. Every published port is now `127.0.0.1:...` (MinIO already was),
  and nginx proxies to `127.0.0.1`, not `localhost`, because `localhost` also
  resolves to `::1`, where nothing listens. nginx proxies the API and the
  frontend only. MinIO has no public address: until Dec 2026 `/minio/` and
  `/minio-console/` passed the internet on to it, for nothing, and MinIO
  gets no security fixes any more (archived in 2026). Manage it with
  `docker compose exec minio mc ...`. `tests/shared/test_compose_file.py`
  fails CI on a port without `127.0.0.1:`, and `security-check` fails on a
  listener on all addresses.
- **FTPS.** Cameras must log in over TLS (Pure-FTPd `TLS 2`), so the shared
  camera password never crosses the network in plain text. Photo data is
  encrypted when the camera asks for it. `ftps_require_tls: false` in
  host_vars allows plain FTP for cameras that cannot do TLS. Pure-FTPd reads
  one combined file, `/etc/ssl/private/pure-ftpd.pem`. The pure-ftpd role
  runs before the ssl role and builds it from the self-signed fallback, so
  the ssl role hands it the Let's Encrypt certificate, and a certbot deploy
  hook (`/etc/letsencrypt/renewal-hooks/deploy/ftps-cert.sh`) does that again
  after every renewal. Before this, servers kept serving the self-signed
  certificate from deploy day. `security-check` fails when that file expires
  within 14 days.
- **Content Security Policy** on the app pages, set in
  `services/frontend/nginx.conf`, so it ships with the code. Scripts only
  from the server itself; the outside hosts are the map layers. A new map
  layer host goes in both `BaseLayersControl.tsx` and that header. The sweep
  runs against vite and never sees the header, so check a CSP change on a
  server build, with the console open on a map page.
- **A wall for a dev server.** With `web_allowed_ips` in host_vars, nginx
  answers the web app and the API only to those addresses, and to the server
  itself (`visitor_wall` in the nginx template). Everyone else gets a 403. It
  is for a server that holds restored production data: the production
  passwords work there, and `scripts/restore.sh` switches two-factor login
  off. It sits in front of the app, so a restore cannot undo it. FTPS and the
  Let's Encrypt renewal do not pass it. Apply a change with `--tags nginx`.
- **Passwords** need 15 characters, checked when a password is set
  (`MIN_PASSWORD_LENGTH` in `services/api/auth/user_manager.py`, mirrored in
  `services/frontend/src/lib/password.ts`). Existing passwords keep working.
- **Login limits**, in `services/api/auth/rate_limit.py`, counted in Redis.
  Logins per address (20 in 5 minutes), wrong passwords per account (10 in
  15 minutes, from any address), reset mails per account (3 per hour, the
  mail is skipped and the answer stays the same) and wrong two-factor codes
  per account. Nginx limits every `/auth/` route to 10 requests per minute
  per address on top of that. The block on an account ends by itself. The
  price is that whoever knows an email address can keep that account out
  while they keep trying. A failed login is logged as "Login failed" with
  the email and the address, and the request log holds the visitor's
  address from `X-Real-IP`, so `docker compose logs api` shows who knocked.
- **CORS** allows only `CORS_ORIGINS`, by default the server's own https
  origin. No wildcard: the app reaches the API on its own origin.
- **Log retention.** Container logs are capped at 5 files of 10 MB per
  service (`x-logging` in compose), so by size, not by age. The cron logs in
  `logs/` and `/var/log/certbot-renew.log` rotate weekly, 13 kept.
- **Backup retention.** Old versions of every backed-up object expire 90
  days after they were replaced or deleted (bucket rule). `backup.sh` deletes
  dumps older than 90 days, which makes them old versions, so a deleted
  database record is gone from the backup within 180 days, a file within 90.
- **Automatic security updates.** `unattended-upgrades`, security origins
  only. The `#clear` in the config matters: apt appends to a list instead of
  replacing it, so without it the distro defaults stay.
  Docker is **not** covered. It comes from `download.docker.com`, which is not
  a security origin, and that is on purpose: an unattended daemon upgrade
  restarts every container mid-upload. Upgrade docker during a normal update.
- **Reboots happen only when a patch needs one**, at 04:30, which is a kernel
  or a core library and so roughly monthly. It is not a scheduled reboot: with
  no `/var/run/reboot-required` nothing happens. Measured on dev, the server
  was back in 15 seconds and all 13 containers came up on their own
  (`restart: unless-stopped`). `security-check` warns while a reboot is still
  pending, so a server sitting on a patched-but-not-running kernel is visible.
- **fail2ban on SSH only.** No FTPS jail on purpose. Every camera signs in
  with the same account from a mobile network, and a carrier shares one
  address over many devices, so one camera with a wrong password could ban a
  whole site silently. Pure-FTPd already caps clients per IP.
- **SSH keys only.** Password login off, root reachable by key because
  ansible connects as root. The drop-in is named `01-addaxai-hardening.conf`
  because sshd uses the **first** value it reads for a keyword and cloud
  images leave a `50-cloud-init.conf` behind that turns password login back
  on. A file sorting after that one is read and ignored, which looks hardened
  and is not. The role reads `sshd -T` back and fails the deploy if the
  setting did not take, on every run, so drift shows up too.

If you lock yourself out, the ban lasts one hour. There is no `ignoreip`, so
a fumbled key counts like anyone else. Get in through the provider's web
console and run `fail2ban-client set sshd unbanip <your-ip>`.

`security-check` must run as root (`sudo security-check.sh`). It shells out to
sudo, and as an unprivileged user without a terminal every one of those checks
reports a failure that is not real.

What this does not do: there is no intrusion detection, no file integrity
monitoring and no log shipping. The server notices damage (disk filling,
workers dying, backups failing), not a quiet intruder.

## Infrastructure deployment

See [docs/deployment.md](docs/deployment.md) for deployment, and [docs/update-guide.md](docs/update-guide.md) for updates.

### Which code a server runs

Servers run tagged releases, never the head of `main`. A tag is the commit the
dev sweep tested against every production dataset; main between tags is work
in progress. Three places agree on this:

- The playbook checks out `git_version` (`ansible/roles/dev-tools`). Unset,
  it resolves the newest `vX.Y.Z` tag on the remote at deploy time, so a fresh
  server always gets the latest release. A tag pins one. `main` is for a dev
  server only, set in its host_vars.
- An update is `git fetch origin --tags && git checkout vX.Y.Z` plus a
  rebuild (update guide), so a server sits on a detached HEAD at the tag.
  Rollback is the same command with the previous tag.
- `VERSION` is written and committed before the tag is made, so
  `git show vX.Y.Z:VERSION` equals the tag. Tags before v0.7.0 carry the
  previous version; work out an old server's position from its commit, not
  from VERSION.

`--tags env-refresh` also runs the checkout task, so on an existing server it
moves the code to `git_version` and rebuilds. That is an update, not a config
change. Use `sync-config` for config.

## Logging and debugging

All services write structured JSON to stdout, captured by Docker.

**How to log in your code:**
```python
# Backend (Python)
from shared.logger import get_logger
logger = get_logger("my-service")
logger.info("Processing started", image_id="abc-123", duration_ms=450)
logger.error("Processing failed", error=str(e), exc_info=True)
```

```typescript
// Frontend (TypeScript)
import { logger } from '../utils/logger';  // a relative path, there is no @ alias
logger.info('Component mounted');
logger.error('API call failed', { component: 'Dashboard', status: 500 });
```

**View logs:**
```bash
docker compose logs api --tail 50
docker compose logs -f api  # Follow
```

**Correlation IDs for tracing:**
- `request_id` is auto-generated per API request
- `image_id` tracks one image through the entire pipeline
- `user_id` tracks user actions

`duration_ms` on "Outgoing response" stops when the handler returns, before
the body is sent. A response that is slow to send looks fast in the log, so
measure the time to the last byte in the browser.

## Sending bytes from the API

Bytes that are already in memory go out as `Response(content=...)`.
`StreamingResponse` is only for a generator that produces the body bit by bit.

`StreamingResponse(io.BytesIO(data))` looks harmless but iterates the buffer
line by line, so binary data is cut at every newline byte. A 2.3 MB photo went
out as 15,586 pieces and took 3.5 s instead of under 1 ms, and the worker
served nothing else meanwhile. `tests/api/test_response_types.py` enforces the
rule.

CPU work in an `async def` handler, such as the privacy blur, also blocks the
worker. Run it with `await asyncio.to_thread(...)`.

Storage calls block too, and deleting photos makes three or more per photo,
about 30 ms each. Every path that deletes photos (a camera, a project,
Curation, the photos of a bulk upload) uses `utils/image_delete.py`: the rows
go in three statements, and after the commit the files go in a
`BackgroundTasks` job, so the answer does not wait for them. Before this, a
camera of 3,000 photos took 103 s on dev, past nginx's 60 s.

### Downloads that open in a spreadsheet

Every CSV, TSV and XLSX download is written through `utils/spreadsheet.py`:
`SafeCsvWriter` in place of `csv.writer`, `write_xlsx_rows` in place of
`ws.append`. A lot of what they write is typed by a person or sent by a
camera, and a spreadsheet program runs a cell that starts with `=`, `+`, `-`
or `@` as a formula. In CSV and TSV such a text gets a single quote in front,
in XLSX the cell is stored as text and stays as typed. Numbers are not
touched. `tests/api/test_spreadsheet_safety.py` fails on a download that is
written around it.

The observations, cameras and service visits tables answer through
`_table_response` in `routers/export.py`, which sets the file name, the
media type and the encoding once. A CSV starts with a byte order mark, so
Excel reads accented names right when the file is double-clicked.

### Cover images and reference photos

A project cover and a camera reference photo are files on the host
(`data/project-images`, `data/reference-images`), not objects in MinIO. Only
the api container mounts the two folders. The routes in
`routers/project_images.py` and `routers/camera_reference_images.py` serve
them through `stored_image_response` (`utils/image_processing.py`), a cover to
the members of its project and a reference photo to who may see its camera
(`load_visible_camera`). The frontend shows them with `AuthenticatedImage`.

What is stored is never the upload itself. `save_uploaded_image` saves the
pixels again as a JPEG under a name the server chooses (`camera_<id>.jpg`,
`project_<id>.jpg`), which leaves out the EXIF with the phone's GPS position
and anything else hidden in the file. The upload's own file name is not used.
`scripts/clean_uploaded_images.py` lists and removes files from before these
rules that no camera or project names any more.

Never mount a folder into the frontend container. Everything in its web root
is public, and a reference photo shows where a camera hangs. Both folders
were mounted there once, under names anyone could count through.
`tests/api/test_uploaded_images_private.py` and
`tests/api/test_uploaded_image_storage.py` enforce both rules.

### The photo zip

The one body that is produced bit by bit is the zip of photos from Curation
(`routers/image_admin.py`). It can be tens of gigabytes, so it is written
while it is sent, one photo at a time (`utils/zip_stream.py`, the standard
`zipfile` on a write-only object), and the browser saves it as a normal
download instead of fetching it through the API client.

- **Two requests.** A download the browser does by itself cannot send the
  login token. `POST /download-ticket`, with the normal login, checks access
  and the selection, stores the photo ids in Redis under a random id for ten
  minutes, and answers with the number of photos and an estimate of the
  zip's size (20 photos weighed, times the count). The page shows both in a
  confirmation window. `GET /download/{ticket}` takes the ticket with
  `GETDEL`, so it works once. Everything that can be refused is refused on
  the first request, where the page can still show why.
- **The download starts in the user's click** on Download in that window.
  Chrome holds a download that a page starts by itself after a request.
- **No session during the stream.** The download reads all it needs, as plain
  columns, inside its own `AsyncSessionLocal()` block and leaves it before
  the response starts. A session from `Depends` would stay open for the
  whole download, hours of an idle connection out of the pool.
- **Fail closed, and fail loudly.** A photo that is missing or cannot be
  blurred is left out and listed in `not-included.txt` in the zip. Any other
  storage error breaks the stream, so the browser shows a failed download
  and not a zip that silently lacks its photos.
- **Limits.** 20,000 photos per zip (`DOWNLOAD_MAX_IMAGES`). The ids go to
  the database as parameters, and the driver takes 32,767. There is no
  resume: a dropped connection starts over. nginx cuts a stream that sends
  nothing for 60 seconds (`proxy_read_timeout`), which one slow photo read
  could hit; `X-Accel-Buffering: no` keeps nginx from spooling the zip to
  disk.

## Emails

An email has one text, its template in `shared/shared/templates/`.
`render_email` returns the HTML and the plain text, and the plain text is made
from the HTML. Never write a plain-text body by hand. The notification emails
had one each until December 2026, and the two versions had drifted apart.

A template that fails to render means that email is not sent and the error is in
the log. There is no text-only fallback.

## Links to the web app

Every link the server sends, in emails, Telegram and the integrations, is
built with `settings.app_url("/path")` (`shared/shared/config.py`). It uses
`https` unless `ENABLE_SSL=false`, which Ansible writes from `enable_ssl`, and
it raises when `DOMAIN_NAME` is not set instead of sending a dead link.
Never write `f"https://{domain}/..."` by hand: a server without SSL serves
plain http and the link would not open (issue #83).
`tests/shared/test_app_links.py` enforces the rule.

### An app for viewers

A server can have a second, simpler web app for its project viewers, on its
own address. It holds only screens: the accounts, the API routes and the
access rules are Connect's.

Put its address in `viewer_app_url` in host_vars. Invitation and project
emails to a viewer then link there, and a password email links to the app it
was asked in. All other emails link to the web app. The viewer app needs the
pages `/login`, `/register` and `/reset-password`.

`tests/api/test_viewer_app_contract.py` lists the routes such an app uses, and
fails when a change here would break it.

## Translations

The web app, the emails and the Telegram messages follow the language of the
user, `users.language`, chosen on the Account page. Who never chose one
(`users.language_chosen`) has the server's, `server_settings.language`. It is
copied to them when a server admin changes it, so code that writes to a user
only reads `users.language`. An invitation is in the server's language, because
the receiver has no account yet. The bot's reply to an unknown chat is English.

The pages before the login show the last language used on that device, else the
browser's, else English.

**The rules, the same on both sides**

- English is written in the code, next to the call. There is no English file
  to edit.
- A text without a translation shows English. A missing translation is never
  an error, and never blocks a commit.
- You never run the extract commands and never edit a translation file during
  normal work. `scripts/update-translation-files.sh` does that before a
  release, run by the `translation-partner` skill, so the files change in one
  commit and a changed English text is found again.
- Words for the field (site, deployment) are in [`glossary.csv`](https://github.com/PetervanLunteren/AddaxAI/blob/main/glossary.csv) of the
  AddaxAI repo. The two apps share them, so there is one file.

**Not translated:** server error messages (`detail=`), log lines, stored
labels, export columns, the public API, text users typed, text that is
stored in the database, what goes to an integration, the error line in a
server admin alert, the status lines on the System health page, and the
descriptions of the models.

### In the browser

i18next with react-i18next. `src/i18n.ts` is the one place that knows the
language.

```tsx
const { t } = useTranslation();

t('sites.empty.title', 'No sites yet')
t('sites.add.failed', 'Could not create site, {{reason}}', { reason })
t('sites.bulk.updated', { count: n,
  defaultValue_one: 'Updated {{count}} site',
  defaultValue_other: 'Updated {{count}} sites' })
<Trans i18nKey="sites.merge.pick"
  defaults="Pick a site on the map to merge <source/> into."
  components={{ source: <b>{name}</b> }} />
```

- **Keys** are fixed names, `page.area.text`, at most three parts. Words many
  pages use are under `common.` (`common.cancel`). Never build a key from a
  variable, the tool cannot find it then.
- **One sentence, one text.** Never glue a sentence together from pieces, the
  word order differs per language. Put values in with `{{name}}`.
- **A sentence with a link or bold part** is a `<Trans>` with `defaults`. Never
  put the text between the tags: a changed English text is then not found.
- **A name from a user inside `<Trans>`** goes in as an element
  (`components`), not as a value, so it is never read as markup.
- **A plural** has `count` and one default per form. `{{count}}` prints the
  bare number. For "1,234" pass the written number as a second value, as
  `noSiteSentence` does.
- **A shared component gets whole texts**, never a word such as `noun="site"`
  to put in a sentence of its own.
- **Text outside a component** (a column list, an option list) imports `t`
  from `i18next`. This works because `main.tsx` loads the language before it
  imports the app. Do not import `App` or a page from `main.tsx`.
- **Dates and numbers** stay with `utils/datetime.ts` and `formatNumber`.
  `formatLocale()` takes the language from the user and the region from the
  device.
- `npm run lint` reports text that is not in `t()`. A string counts as text
  when it has more than one word or starts with a capital, so one lowercase word
  slips through. Code it reports by mistake, such as class names, gets an
  `eslint-disable` comment on that line.
- **Never compare on a shown text** (`label === 'Other'`) or save it. Give it an
  id, the text changes with the language.

To find forgotten texts and texts that do not fit, run
`localStorage.setItem('fake-language', '1')` in the console of `npm run dev`
and reload. Every text that goes through `t()` then shows in brackets and 40%
longer. For all pages at once: `SWEEP_FAKE_LANGUAGE=1 npm run sweep`.

Only the chosen language is loaded, as one file, and English loads none.
Changing the language saves it on the account and reloads the page. The
browser keeps a copy of the choice, so the right file loads before the login.
After login the account wins.

### On the server

gettext, with Babel. `shared/shared/i18n.py` is the one place.

```python
from shared.i18n import translations, format_date

_ = translations(user.language).gettext
ngettext = translations(user.language).ngettext
subject = _("%(species)s detected at %(site)s") % {"species": name, "site": site}
title = ngettext("%(count)s camera", "%(count)s cameras", n) % {"count": n}
date = format_date(captured_at, user.language)
html, text = render_email("detection_alert.html", language=user.language, ...)
```
```html
{{ _("View images") }}
{% trans site=site_label %}detected at {{ site }}{% endtrans %}
{% trans count=n %}{{ count }} site{% pluralize %}{{ count }} sites{% endtrans %}
{% trans project=strong(project_name) %}You were added to {{ project }}.{% endtrans %}
{{ day|date }} {{ total|number }}
```

- **The key is the English sentence.** Change the sentence and the old
  translation is kept, marked fuzzy, and English shows until it is redone.
- **Never an f-string inside `_()`**, and no `_()` inside an f-string. The
  tool skips both. Put values in with `%(name)s`.
- **One sentence, one text**, as in the browser. Never paste a word or an "s"
  into a sentence.
- **Code that collects data returns numbers, dates and codes, no words.** The
  template writes the body of an email. What Python writes itself (the
  subject, the Telegram message) is in one function per message that takes the
  language, such as `alert_texts` in `detection_alerts.py`.
- **A text in a constant** is built before any language is known. Mark it with
  `N_("Daily report")` and translate it where it is used, `_(TITLES[key])`.
- **A bold name in a sentence** goes in as a value, with `strong` from
  `_macros.html`, so the translation files hold no markup.
- **Dates and numbers** go through `format_date`, `format_month`,
  `format_period` and `format_number`, or the `date` and `number` filters in a
  template. Babel writes them for every language, English too.
- **A percent sign** is written `%%` inside `_()`, and `%` inside
  `{% trans %}`.
- **Pass the language of the receiver**, never a global. A message that goes
  to several people is rendered once per person.
- The `.po` files are read with Babel at first use. There are no `.mo` files.

The tests find a forgotten text. The `fake_language` fixture
(`tests/conftest.py`) puts every text the tool can find between ⟦ and ⟧, and
`words_outside` lists the words that are left. A new template needs sample
values in `tests/shared/test_email_templates.py`, and a new `*_texts` function
a test of its own.

### On the docs site

The Languages page shows the glossary and all texts beside the English. The
deploy makes that data with `scripts/docs_translations.py`, also after a change
in a translation file. A change in the glossary alone shows at the next deploy. To see it locally:
`pip install mkdocs-material`, then
`python scripts/docs_translations.py && mkdocs serve`.

### Adding a language

First the words, then the texts. Add a column to the glossary with the field
words, and in the rows in brackets the tone (form of address, buttons, writing
rules). Let a speaker look at it before anything is translated, because every
text is built on it. The `translation-partner` skill does both, one run each.

Then one line in `LANGUAGES` in `shared/shared/i18n.py`, one in
`services/frontend/src/languages.ts`, then
`pybabel init -i shared/shared/locales/messages.pot -d shared/shared/locales -l <code>`
(Babel writes `zh_Hans` for `zh-Hans`) and `scripts/update-translation-files.sh`.
Codes are BCP 47 tags, the same rule as for species names.

## Frontend UI development loop

How to see and verify UI changes in a real browser without deploying to a server. Code edits hot-reload in seconds while all data comes from the dev server.

### Local vite against the dev API

1. Create `services/frontend/.env.local` (gitignored):

   ```
   VITE_PROXY_TARGET=https://dev.addaxai.com
   SWEEP_EMAIL=<server-admin email on the dev server>
   SWEEP_PASSWORD=<its password>
   ```

2. Run the frontend locally:

   ```bash
   cd services/frontend
   npm install
   npm run dev
   ```

3. Open http://localhost:5173 and log in. Edits under `src/` hot-reload instantly.

Without `VITE_PROXY_TARGET` the proxy falls back to the docker-internal API, so container builds behave exactly as before. Auth is a bearer token in localStorage, so nothing cookie-related needs configuring.

There is no standing test account. Every restore replaces dev's users, so whatever account `SWEEP_*` names has usually vanished; check the login works before a sweep and invite a server-admin account again when it does not. The `SWEEP_*` values are only for the sweep script. For anything visual outside the sweep, log in yourself in the browser.

### Screenshot sweep

```bash
cd services/frontend
npm run sweep
```

Logs in with the `SWEEP_*` credentials, visits every page at phone (390px), tablet (768px), and desktop (1440px) widths, and writes screenshots plus `report.txt` to `services/frontend/ui-sweep-output/` (gitignored). The report flags console errors, page-level horizontal overflow and texts that are wider than their box (`TEXT-DOES-NOT-FIT`) per route. The vite dev server must be running. Run the sweep before and after UI changes and compare the screenshots.

`SWEEP_LANGUAGE=de npm run sweep` does the same in another language. German
has the longest words, Japanese has no spaces to break a line at.

`SWEEP_THEME=dark npm run sweep` does the same in the dark look. A change to
colours, or a new page or component, is checked in both looks.

The route list lives at the top of `scripts/ui-sweep.mjs`. When adding a page to `src/App.tsx`, add it there too.

The sweep refuses to run against anything but a dev server. It asks the target API via `/api/admin/dev-mode-status`, which answers from the server's `ENVIRONMENT` setting, so a wrong proxy target cannot point it at production.

### Interactive browser driving

`.mcp.json` in the repo root registers a Playwright MCP server. Claude Code sessions pick it up automatically and can open a browser, resize it to a phone viewport, click through pages, and take screenshots. Useful for reproducing one specific UI bug interactively; the sweep is for coverage.

### Verification gate for frontend changes

```bash
npm run build      # typechecks first, then bundles; must pass
npm run lint       # text that is not in t(), see Translations; must pass
npm run sweep      # at least the affected viewports, compare screenshots
```

`npm run build` runs `tsc --noEmit && vite build`, so a type error fails the
build and the container image never gets created. The bar is zero type errors,
not "no new errors". Use `npm run typecheck` while working to check types
without bundling.

Keep it at zero. Vite strips types without checking them, so the typecheck is
the only thing standing between a type error and production. A tolerated pile
of errors hides real bugs: the verification panel silently erased sex and
age-class data for months while `tsc` reported it on every run.

### The map is not covered by any of that

After touching maplibre or the base layers, open a map in a browser and check
the network panel for `.pbf` requests. Nothing else catches a blank map.

MapLibre fetches vector tiles and font glyphs inside a web worker, while the
style, the TileJSON and the sprites come from the main thread. So a worker that
never starts leaves a map that loads its style, sizes its canvas correctly,
logs nothing, and draws nothing. `npm run build`, CI, the sweep screenshots and
`verify-server.sh` all stay green. That is what happened on the first attempt at
maplibre 6 (commit `42904028`), and it cost a revert.

Since maplibre 6 the worker URL has to be given to the library, because it can
no longer find its own under a bundler. `MapLibreGLLayer.tsx` does that with
`setWorkerUrl` and a `?worker&url` import. It must be `?worker&url`, never plain
`?url`: the worker imports a sibling module that `?url` does not emit next to
it, and that difference only shows up in a production build, so check
`npm run preview` and not only `npm run dev`.

`npm run sweep` flags `NO-MAP-TILES` on the insights map route when no `.pbf`
was requested. It catches a missing `setWorkerUrl`, but not the `?url` mistake,
because the dev server it runs against tolerates both.

One trap when checking this by hand: the tile requests are made by the worker,
and `performance.getEntriesByType('resource')` in the page does not list a
worker's requests, so a working map looks like a map that fetches nothing.
DevTools and playwright both read them through CDP and do show them, so use
those and not resource timing.

## Running tests

```bash
# Run the tests of one folder. The whole tree in one run fails at
# collection, and the database tests need scripts/test-db.sh.
pytest tests/api -v

# Run tests for one service
pytest tests/ingestion/ -v

# Run a specific test file
pytest tests/ingestion/test_daily_report_parser.py -v

# The database tests, against a throwaway PostGIS (needs Docker)
bash scripts/test-db.sh
PYTHON=/path/to/python bash scripts/test-db.sh -k fixed
```

The database tests (`tests/db_ingestion`, `tests/db_api`) refuse any database
but the throwaway one, because every test empties the tables. CI runs them in
the `db` job of `.github/workflows/tests.yml` with the same PostGIS image as
production.
