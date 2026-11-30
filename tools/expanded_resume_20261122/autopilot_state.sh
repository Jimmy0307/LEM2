#!/usr/bin/env bash
# One-line JSON state of the main, protocol and 60/20/20 runs (read only). Used by 23_autopilot.ps1.
count() { find "$1/checkpoints" -name 'seed*__*.json' 2>/dev/null | wc -l; }
main=$(count /home/user/lem2_runs/expanded_188_42seeds)
prot=$(count /home/user/lem2_runs/protocol_compare_20261128)
p60=$(count /home/user/lem2_runs/protocol_602020_20261130)
PYPAT='^/home/user/lem2_venv/bin/python -I /mnt/d/Desk/LEM2_expanded_resume/tools/orchestrate.py --repo'
md=$(pgrep -fc "$PYPAT /home/user/lem2_expanded " || true)
pd=$(pgrep -fc "$PYPAT /home/user/lem2_protocol " || true)
sd=$(pgrep -fc "$PYPAT /home/user/lem2_p602020 " || true)
ml=$(pgrep -fc '^bash /mnt/d/Desk/LEM2_expanded_resume/tools/17_detached_pipeline_defer.sh' || true)
pl=$(pgrep -fc '^bash /mnt/d/Desk/LEM2_expanded_resume/tools/21_protocol_compare_pipeline.sh' || true)
sl=$(pgrep -fc '^bash /mnt/d/Desk/LEM2_expanded_resume/tools/24_protocol_602020_pipeline.sh' || true)
echo "{\"main_decided\": ${main:-0}, \"protocol_decided\": ${prot:-0}, \"p60_decided\": ${p60:-0}, \"main_driver\": ${md:-0}, \"protocol_driver\": ${pd:-0}, \"p60_driver\": ${sd:-0}, \"main_launcher\": ${ml:-0}, \"protocol_launcher\": ${pl:-0}, \"p60_launcher\": ${sl:-0}}"
