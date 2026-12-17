#!/bin/bash
# Deploy one commit of Anton's backend on the Hetzner host — RA3 (D2).
#
# What it does, in order (each step logged with a timestamp; any failure exits
# non-zero so the GitHub Actions run turns red):
#   1. Validates the commit SHA argument (full 40-char hex).
#   2. Preflight: refuses to run if tracked files in the server checkout have
#      drifted (`git status --porcelain --untracked-files=no` non-empty) — it
#      never clobbers hand edits on the server.
#   3. Pre-deploy snapshot: if the `anton` container is running, takes a
#      consistent `sqlite3 .backup` of /data/shoe_deals.db INSIDE the container
#      to /data/backups/pre-<short-sha>.db (= ~/anton-data/backups/ on the
#      host: inside the data volume, outside the repo, not replicated by
#      Litestream), checks it with PRAGMA integrity_check, and keeps only the
#      newest 5 pre-*.db snapshots. If the container is not running, it warns
#      and carries on (Litestream remains the safety net).
#   4. Updates the code: fetches origin/main, requires the SHA to be on
#      origin/main, then `git merge --ff-only <sha>` — fails (by design) if the
#      server's HEAD is not an ancestor of the SHA. Re-running for the SHA that
#      is already checked out is a no-op here (idempotent).
#   5. `docker compose up -d --build` (startup runs `alembic upgrade head`).
#   6. Waits up to 300 s for the compose healthcheck (/health) to report
#      `healthy`; on `unhealthy` or timeout, prints `docker compose ps` and the
#      last 50 log lines to stderr and fails.
#   7. Prints `DEPLOYED <sha>`.
#
# The frontend (rsync of the CI-built dist/ to /var/www/anton) and the public
# /health check are done by the CI workflow after this script succeeds —
# backend first, so a new UI never meets an old API.
#
# Secrets: production secrets live in backend/.env (gitignored) and stay on the
# host. This script never reads, prints or changes that file or any env var.
#
# How CI calls it (.github/workflows/ci.yml, job `deploy`): it streams this
# script from the commit being deployed over ssh into a temp file on the host
# and runs
#     bash <tmpfile> <sha>
# so the script must not assume it lives inside the repo: argument 2 is the
# repo checkout (default ~/anton) and the script cd's there. The whole body is
# in main(), called on the last line, so bash has parsed everything before git
# changes any file on disk.
#
# Run by hand on the host (the manual fallback):
#     cd ~/anton
#     bash deploy/deploy.sh <full-40-char-sha> [repo_dir]
# e.g. bash deploy/deploy.sh "$(git rev-parse origin/main)" after a `git fetch`.
#
# ROLLBACK RUNBOOK
#   Code-only bad deploy (no migration ran):
#     revert the commit on main and push — CI tests and redeploys the revert.
#   Bad deploy that ran a migration:
#     cd ~/anton
#     docker compose stop anton
#     cp ~/anton-data/backups/pre-<short-sha>.db ~/anton-data/shoe_deals.db
#       (<short-sha> = first 12 chars of the BAD deploy's SHA: the snapshot is
#        taken just before that deploy, so it holds the pre-migration DB.
#        Remove any stale shoe_deals.db-wal / -shm beside it first.
#        Litestream will replicate the restored DB as a new generation once
#        the container starts again.)
#     git checkout <previous-sha>        (the SHA that was live before)
#     docker compose up -d --build
#     Then revert the bad commit on main so the next push doesn't redeploy it,
#     and `git checkout main` on the server again before the next deploy
#     (deploy.sh fast-forwards from wherever HEAD is).
#   Last resort — snapshot missing or also bad:
#     Litestream point-in-time restore, see deploy/restore.sh.

set -euo pipefail

SERVICE="anton"
KEEP_SNAPSHOTS=5
HEALTH_TIMEOUT_S=300
HEALTH_INTERVAL_S=5

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*"; }
err() { echo "$(date '+%Y-%m-%d %H:%M:%S') ERROR: $*" >&2; }
die() {
    err "$*"
    exit 1
}

usage() {
    echo "usage: $0 <40-char commit sha> [repo_dir (default: \$HOME/anton)]" >&2
    exit 2
}

dump_diagnostics() {
    err "docker compose ps:"
    docker compose ps >&2 || true
    err "last 50 log lines of $SERVICE:"
    docker compose logs --tail 50 "$SERVICE" >&2 || true
}

snapshot_db() {
    local short_sha="$1"
    local snap="/data/backups/pre-${short_sha}.db"

    local running
    running="$(docker compose ps --status running -q "$SERVICE")" \
        || die "docker compose ps failed — cannot tell whether $SERVICE is running"
    if [ -z "$running" ]; then
        log "WARNING: $SERVICE container is not running — no pre-deploy snapshot taken (Litestream remains the net)"
        return 0
    fi

    log "Snapshot: sqlite3 .backup -> $snap"
    docker compose exec -T "$SERVICE" sh -c \
        "mkdir -p /data/backups && sqlite3 /data/shoe_deals.db \".backup ${snap}\"" \
        || die "pre-deploy snapshot failed"

    local check
    check="$(docker compose exec -T "$SERVICE" sh -c \
        "test -s ${snap} && sqlite3 ${snap} 'PRAGMA integrity_check;'")" \
        || die "pre-deploy snapshot $snap is missing or unreadable"
    check="$(printf '%s' "$check" | tr -d '\r')"
    [ "$check" = "ok" ] || die "pre-deploy snapshot $snap failed integrity_check: $check"
    log "Snapshot OK (integrity_check: ok)"

    log "Pruning snapshots: keeping newest $KEEP_SNAPSHOTS pre-*.db"
    docker compose exec -T "$SERVICE" sh -c \
        "ls -1t /data/backups/pre-*.db 2>/dev/null | tail -n +$((KEEP_SNAPSHOTS + 1)) | while read -r f; do rm -f \"\$f\"; done" \
        || die "pruning old snapshots failed"
}

update_code() {
    local sha="$1"

    log "Fetching origin/main"
    git fetch --quiet origin main || die "git fetch origin main failed"

    git merge-base --is-ancestor "$sha" origin/main \
        || die "$sha is not reachable from origin/main — refusing to deploy"

    if [ "$(git rev-parse HEAD)" = "$sha" ]; then
        log "HEAD is already $sha — nothing to merge (re-run)"
        return 0
    fi

    log "Fast-forwarding to $sha"
    git merge --ff-only --quiet "$sha" \
        || die "fast-forward to $sha failed — the server checkout has diverged from main; resolve by hand"
}

wait_for_healthy() {
    local cid status elapsed=0
    cid="$(docker compose ps -q "$SERVICE")"
    [ -n "$cid" ] || { dump_diagnostics; die "$SERVICE container not found after up"; }

    log "Waiting up to ${HEALTH_TIMEOUT_S}s for $SERVICE to be healthy"
    while [ "$elapsed" -lt "$HEALTH_TIMEOUT_S" ]; do
        status="$(docker inspect --format '{{.State.Health.Status}}' "$cid" 2>/dev/null || echo unknown)"
        case "$status" in
            healthy)
                log "$SERVICE is healthy (after ${elapsed}s)"
                return 0
                ;;
            unhealthy)
                dump_diagnostics
                die "$SERVICE reported unhealthy after ${elapsed}s"
                ;;
        esac
        sleep "$HEALTH_INTERVAL_S"
        elapsed=$((elapsed + HEALTH_INTERVAL_S))
    done

    dump_diagnostics
    die "$SERVICE not healthy after ${HEALTH_TIMEOUT_S}s (last status: ${status:-unknown})"
}

main() {
    [ "$#" -ge 1 ] || usage
    local sha="$1"
    local repo_dir="${2:-$HOME/anton}"
    [[ "$sha" =~ ^[0-9a-f]{40}$ ]] || usage
    local short_sha="${sha:0:12}"

    log "Deploying $sha in $repo_dir"
    cd "$repo_dir" || die "cannot cd to $repo_dir"

    log "Preflight: checking for drift in tracked files"
    local drift
    drift="$(git status --porcelain --untracked-files=no)" \
        || die "$repo_dir is not a usable git checkout"
    if [ -n "$drift" ]; then
        err "tracked files have local changes on the server:"
        git status --short --untracked-files=no >&2
        die "refusing to deploy over a drifted checkout"
    fi

    snapshot_db "$short_sha"
    update_code "$sha"

    log "docker compose up -d --build"
    docker compose up -d --build || { dump_diagnostics; die "docker compose up failed"; }

    wait_for_healthy

    echo "DEPLOYED $sha"
}

main "$@"
