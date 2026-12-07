# How a claim moves through the map (video)

A 74-second narrated explainer of the hands-off claims flow: a person turns search on, the agent ranks homes and
contacts landlords, the team follows it in the cockpit, the approver signs off in Slack, and the agent submits.
Amber marks every step where a person acts.

- The film: `public/video/claims-flow.mp4` (served by the app at `/video/claims-flow.mp4` once this is deployed).
- Everything on screen is made up. The scores come from the agent's rubric (`python3 scores.py`), the day rate and
  the Slack card wording from the agent's dry run, the comms-log lines from the agent's own wording.
- The flow it describes is built and switched off. See `docs/GO-LIVE-RUNBOOK.md`.

## Rebuild

```bash
pip install kokoro-onnx soundfile           # only to re-record the voice
python3 build.py                            # writes index.html and compositions/ from the script and word timings
npm run check                               # lint, layout, motion
npx --yes hyperframes@0.8.216 snapshot --at 7.5,21.9,29.9,41.1,49.4,55.8,63.8   # look before rendering
npm run render -- -o renders/claims-flow.mp4
```

The voice lines are in `audio/vo/script.tsv` (Kokoro `af_heart`, speed 0.9). Change a line, re-record it with
`npx hyperframes tts`, re-time it with `npx hyperframes transcribe` into `transcripts/`, then run `build.py`.
`SPEC.md` holds the look and the shot list; `REVIEW.md` says what was checked and what was not.
