#!/usr/bin/env bash
# 2026-11-30: TRUE 80(60/20)/20 arm (60 % train / 20 % val / 20 % test), separate dir/contract.
#   code     : /home/user/lem2_p602020 @ research/protocol-602020-20261130 (21ce17d5), built on the
#              protocol comparison code d24d1cc; test rows asserted identical to nested_split per model.
#   deadline : none in practice (1e9 s), same as the protocol comparison run
#   output   : $HOME/lem2_runs/protocol_602020_20261130 (no other run directory is written)
#   budget   : deliberately small so the remaining protocol-comparison jobs are not starved
# Launched through WMI so it is independent of any Claude Code session.
set -uo pipefail
CODE="$HOME/lem2_p602020"
PY="$HOME/lem2_venv/bin/python"
TOOLS=/mnt/d/Desk/LEM2_expanded_resume/tools
REPORTS=/mnt/d/Desk/LEM2_expanded_resume/reports
OUT="$HOME/lem2_runs/protocol_602020_20261130"
DATASETS="$(cat $HOME/lem2_runs/protocol_compare_20261128/DATASETS.txt)"
DEFER="OML51:openml_41027,OML51:openml_41162,OML51:openml_4135,OML51:openml_42733,OML51:openml_42734,OML51:openml_42742,UCI20:adult_income"
mkdir -p "$OUT"
exec >>"$REPORTS/protocol_602020.log" 2>&1
echo "$(date -Is) 60/20/20 start (pid $$)"
if pgrep -f "orchestrate.py.*--main $OUT " >/dev/null; then
  echo "$(date -Is) a 60/20/20 driver is already running; refusing"; exit 1
fi
cd "$CODE" || exit 1
if [ -n "$(git status --porcelain)" ] || [ "$(git rev-parse HEAD)" != 21ce17d5f35b69c0d99262d41276892a32d66d89 ]; then
  echo "$(date -Is) 60/20/20 code mismatch; refusing to run"; exit 1
fi
"$PY" -I "$TOOLS/orchestrate.py" --repo "$CODE" --python "$PY" \
  --main "$OUT" --work "$HOME/lem2_runs/shards_p602020" \
  --profile "$HOME/lem2_runs/schedule_profile.json" \
  --max-jobs 6 --max-heavy 3 --mem-budget-gb 3.5 --mem-reserve-gb 2.0 --audit-every-min 60 \
  --source-cache "$HOME/lem2_runs/source_prefetch" --datasets "$DATASETS" --timeout 1000000000 --defer "$DEFER" \
  --module experiments.protocol_602020_20261130.run \
  >>"$REPORTS/protocol_602020_driver.log" 2>&1
echo "$(date -Is) 60/20/20 driver exited with code $?"
