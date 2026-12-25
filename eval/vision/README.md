# Vision evaluation

Measures how often liveness and face match are wrong, per lighting condition (SDD 16.4). The thresholds in `apps/api/app/providers/vision.yaml` stay "uncalibrated" until this has been run.

**Status:** not run. It needs your camera, your consent, and about 15 minutes.

## Take the captures

Use only your own face, or people who gave permission. Put the files in `eval/vision/local/`. Git ignores that folder. Delete it when you are done.

```text
local/
├── reference.jpg          # optional: the photo on your specimen card, for face match
├── live/                  # you, in front of the camera
│   ├── bright/01.jpg
│   └── dim/02/1.jpg 2.jpg # a folder is one capture with several frames
├── printed/               # a printed photo of you, held up to the camera
│   └── bright/01.jpg
└── replay/                # a photo or video of you on a phone screen
    └── bright/01.jpg
```

Condition names are free text, for example `bright`, `dim` or `backlit`. Aim for at least 20 captures per folder. Fewer say very little.

## Run it

```sh
cd apps/api
uv run --extra vision python ../../eval/vision/evaluate.py ../../eval/vision/local --out ../../eval/vision/REPORT.md
```

The first run downloads about 300 MB of model weights. InsightFace's weights are for non-commercial research only.

## Read the result

| Column | Meaning |
|---|---|
| False accepts | A print or a screen was called "likely live" |
| False rejects | A live person was called "likely spoof" |
| Sent to review | No clear answer, so the officer decides |
| Unusable | No face, several faces, blur or poor light. The applicant would retry |
| Face match: wrong refusals | Your live face didn't match `reference.jpg` |

It does not measure whether another person's face would wrongly match yours. That needs other people's permission.

To calibrate, change `vision.yaml`, run again on **new** captures, and only then set `calibrated: true`.

## Check live document reading

```sh
cd apps/api
uv run python ../../eval/vision/read_documents.py
```

Sends three synthetic documents to Groq and compares every value. It needs `GROQ_API_KEY` and makes three paid requests. Status: not run.
