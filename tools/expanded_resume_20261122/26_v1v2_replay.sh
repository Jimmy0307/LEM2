#!/usr/bin/env bash
# 2026-12-02: V1 -> V2 default-class replay of the 10,166 affected models only (reconstruct + verify vs checkpoints).
# Detached (WMI) so it survives Claude Code background-shell reaping. Low priority, single process, ~1 GB.
cd /home/user/lem2_sep || exit 1
O=/mnt/d/Desk/LEM2_expanded_resume/research_closure_20261130/v1_v2_default_class
LOG=/mnt/d/Desk/LEM2_expanded_resume/reports/v1v2_replay.log
echo "$(date -Is) start (commit $(git rev-parse --short HEAD))" >> "$LOG"
PYTHONPATH=$PWD:$PWD/src nice -n 15 /home/user/lem2_venv/bin/python -m experiments.default_class_sensitivity_20261202.replay_v2 \
  --affected "$O/DEFAULT_CLASS_AFFECTED_MODELS.csv" --out "$O" >> "$LOG" 2>&1
echo "$(date -Is) exit=$?" >> "$LOG"
