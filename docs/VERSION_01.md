# GuideBot integrated 01

Robot path: `/home/lxy/GuideBot_full_flow_doubao_01`.

Before changes, the current project and original shared navigation integration
scripts were archived at `/home/lxy/guidebot_backups/20261205_224321`.
The old `/home/lxy/GuideBot_full_flow_doubao_20261205` stays unchanged.

## Changes

- Tour keyword detection: threshold .10 -> .02, score 2 -> 3, paths 4 -> 8;
  gain remains 1.2. Voice interruption remains available during narration and
  answers; navigation and arrival turns do not accept questions.
- A version-specific runner, `tour_integrated_01.py`, and relocalization helper
  are added alongside the old scripts. The old runner is not overwritten.
- Arrival recovery uses 1.2 seconds of quiet odometry rather than examining
  the entire 3.2-second history. Translation and rotation tolerances remain
  2 cm / .03 radians. Independent scan checks and correction limits remain.
- After successful localization, three fresh valid scans and the original
  .85-metre station radius permit stationary narration. Costmap clearing and
  its 3-second travel refill are postponed until the next departure. They
  must succeed before any travel. Out-of-radius recovery uses the original
  corrective-navigation path. This reduces redundant waits; it does not
  accept invalid localization or guarantee a fixed arrival latency.
- `tour_status_01_history.jsonl` preserves phase/result history to diagnose
  any remaining long recovery instead of losing P1 evidence when P2 starts.

## Verification and limits

Offline keyword audits are in `wake_01_audit.json` and
`wake_01_extended_audit.json`. The previously confirmed no-call P2 recording
has zero detections for the selected settings; the known real successful
call is still detected. Other clips have no independent labels, so zero
detections there do not prove that missed calls have been fixed. Live recall
must be checked by the operator, including during loudspeaker playback.

Deployment checks: 75 tour unit tests passed, 16 related motion/conversation
test executions passed, the real cached three-point/eleven-segment simulated
tour passed, and no-hardware local preflight plus mounted runner syntax passed.
The backup comparison verified 696 original source/config files unchanged.

Arrival tests execute the modified recovery/departure functions with ROS and
motion I/O mocked, ensuring that valid stationary presentation can defer
travel preparation and that departure performs it before continuing.
The full three-point/eleven-segment test also uses mocked hardware I/O.
No robot movement, live microphone or speaker is started by deployment.

The earlier `[Errno 111] Connection refused` lacks a recorded traceback and
has not been established or fixed by this version. Do not infer cloud or
motion-server failure solely from that message.

## Start manually

Stop an existing tour first. Confirm map localization and a clear route.

```bash
bash /home/lxy/GuideBot_full_flow_doubao_01/start_full_tour.sh
```

Press Enter to depart. During narration say 小创小创, then wait for 正在听
before asking. `stop` followed by Enter stops the tour.
