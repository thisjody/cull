#!/usr/bin/env bash
# Run one long stage detached-friendly, logging the markers the desk watches:
#   == <stage>            at start
#   == <stage> exit N     at end
#   == done               when the stage succeeded
#
#   bash scripts/stage.sh <stage> <command...>
# Log: ~/scratch/cull-<stage>/logs/run.log
# Start it detached on lid with:
#   setsid nohup bash scripts/stage.sh <stage> <command...> >/dev/null 2>&1 &
set -uo pipefail
stage=$1; shift
logdir="$HOME/scratch/cull-$stage/logs"
mkdir -p "$logdir"
log="$logdir/run.log"
{
  echo "== $stage"
  echo "start $(date -u +%FT%TZ)"
} >>"$log"
"$@" >>"$log" 2>&1
rc=$?
{
  echo "end $(date -u +%FT%TZ)"
  echo "== $stage exit $rc"
  [ "$rc" -eq 0 ] && echo "== done"
} >>"$log"
exit "$rc"
