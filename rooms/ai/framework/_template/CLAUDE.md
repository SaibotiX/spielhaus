# Workflow

> Workflow: a new workflow made from the template; replace this line with one sentence about what it does.

This file holds instructions for Claude Code when it works on this workflow. The AI room lists a folder under `tasks/` as a workflow when the folder holds `pipeline.py` and this `CLAUDE.md`; the line that starts with `> Workflow:` is the description shown in that list.

## Layout

- `pipeline.py`: the workflow. It loads the units, declares the rounds (task prompt, JSON schema, user message, code checks) and the build step, and hands them to the framework in `core/` of the work directory (`/data/work/core/unitpipe.py`, `claude_cli.py`, `pdfpages.py`).
- `core/` is copied from the AI room at every start of the room. Never change it; change `pipeline.py` instead.
- `jobs/<Group>/<Name>/`: one job per input, with `input/`, `results/`, `output/`, `logs/`, `cache/` and an optional `job.json` for per-input settings. `jobs/example/` is a small sample job that makes `--dry-run` work at once.
- `tools/`: helper scripts of this workflow, if it needs any.

## Run it

Run the pipeline from this folder in the AI room's terminal:

```sh
python3 pipeline.py --job example --dry-run run process   # print the prompts for one unit, no Claude call
python3 pipeline.py --job example --limit 3 run process   # a small first run
python3 pipeline.py --job example all                      # every round in order, then build
python3 pipeline.py --job example status                   # how far each round is, how many answers are stale
python3 pipeline.py --job example build                    # write output/ from the stored results
python3 pipeline.py --job Group/Name --new-job status      # create a job, then put its inputs into its input/
```

- Every call goes through Claude Code on the room's claude.ai login. There is no API key.
- Each answer is stored in the job's `results/` as soon as it arrives, so a stopped run continues where it stopped when it is started again.
- A workflow that reads PDFs needs the PDF helper: the user fetches it once in the room's Settings tab. In the terminal, run such a workflow with `PYTHONPATH=/data/pylib python3 pipeline.py ...`.
- The user can also start `all`, `status` and `build` for a job from the room's Workflows tab or from the hub's AI page; such a run writes its output to a file in the job's `logs/`.

## Change it

1. Replace `load_units()` with the real loader (pages of a PDF, rows of a file, files of a folder); each unit needs a stable id.
1. Write the prompts and schemas (`PRIMER`, `TASK_*`, `SCHEMA_*`) and the code checks (`check_*`) for the real task.
1. Write the build step so that `output/` holds the files the user wants.
1. Check the prompts with `--dry-run`, then run `--limit 3` and read the results before a full run.
1. Replace the `> Workflow:` line above with what this workflow does.
