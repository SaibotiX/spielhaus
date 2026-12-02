# rooms/ai/app/workflows/views.py — the HTML of the Workflows tab: the list
# of workflows and their jobs, "New workflow", and one job's page (its
# inputs, the run buttons with what each does, the run's progress lines and
# the outputs to download). Words for a non-programmer: every button says
# what it does.

from core import pages
from core.pages import Safe, join, render

COMMAND_WORDS = {"all": "Run everything", "status": "Show progress",
                 "build": "Build the outputs again"}
STATE_WORDS = {"running": "Running", "finished": "Finished", "failed":
               "Ended with an error", "stopped": "Stopped"}


def size_text(size):
    size = int(size or 0)
    if size >= 1000000:
        return "%.1f MB" % (size / 1000000)
    if size >= 1000:
        return "%d KB" % (size // 1000)
    return "%d bytes" % size


def job_href(workflow, job):
    return pages.url("/ai/workflows/job", wf=workflow, job=job)


def run_box(run, here=None):
    """The current or last run, with Stop while it runs."""
    if run.get("state") in (None, "idle"):
        return render('<p class="ai-note" id="aiRunState">No run yet since the '
                      'AI room started.</p>\n')
    words = "%s: %s on %s, %s" % (STATE_WORDS.get(run["state"], run["state"]),
                                  COMMAND_WORDS.get(run.get("command"), run.get("command")),
                                  run.get("job", ""), run.get("workflow", ""))
    parts = [render('<p class="ai-run" id="aiRunState" data-state="{s}">{w}</p>\n',
                    s=run["state"], w=words)]
    if here is None or (run.get("workflow"), run.get("job")) != here:
        parts.append(render('<p><a class="ai-link" href="{h}">Open that job</a></p>\n',
                            h=job_href(run.get("workflow", ""), run.get("job", ""))))
    if run["state"] == "running":
        parts.append(render(
            '<form class="ai-small" method="post" action="/ai/workflows/stop">\n'
            '<button type="submit" class="ai-button">Stop the run</button>\n'
            '</form>\n'))
    return join(parts)


_NEW_WORKFLOW = """<section class="ai-card">
<h2 class="ai-heading">New workflow</h2>
<p>A workflow does one thing for every piece of an input, one Claude call per piece
(for example "for each page of a PDF, write a short summary"). Tell Claude Code in the
Terminal what you want; it builds the workflow from the framework's template in the
work folder and it then shows up here.</p>
<p><a class="ai-button ai-primary" href="/ai/">Open the Terminal</a></p>
</section>
"""

_NEW_JOB = """<form class="ai-form ai-newjob" method="post" action="/ai/workflows/jobs">
<input type="hidden" name="wf" value="{wf}">
<label for="{id}">New job (Group/Name, for example Reports/2026-Q1)</label>
<input id="{id}" name="job" required maxlength="129" pattern="[A-Za-z0-9_][A-Za-z0-9._-]*/[A-Za-z0-9_][A-Za-z0-9._-]*">
<button type="submit" class="ai-button">Create the job</button>
</form>
"""


def workflow_item(index, workflow):
    jobs = join(render('<li><a class="ai-link" href="{h}">{j}</a></li>',
                       h=job_href(workflow["id"], job), j=job)
                for job in workflow["jobs"])
    return render('<li class="ai-card">\n<h3 class="ai-wf">{name}</h3>\n'
                  '<p class="ai-note">{desc}</p>\n{jobs}{form}</li>\n',
                  name=workflow["id"],
                  desc=workflow["description"] or "(no description yet)",
                  jobs=render('<ul class="ai-jobs">{j}</ul>\n', j=jobs)
                  if workflow["jobs"] else render('<p class="ai-note">No jobs yet.</p>\n'),
                  form=render(_NEW_JOB, wf=workflow["id"], id="aiNewJob%d" % index))


def list_page(workflows, run, said=""):
    items = join(workflow_item(i, w) for i, w in enumerate(workflows))
    body = join([
        render('<h2 class="ai-heading">The run</h2>\n'), run_box(run),
        render('<h2 class="ai-heading">Workflows</h2>\n'),
        render('<ul class="ai-workflows">\n{i}</ul>\n', i=items) if workflows
        else render('<p class="ai-note">No workflow yet.</p>\n'),
        render(_NEW_WORKFLOW)])
    return pages.layout("Workflows · The AI room", body, current="workflows",
                        said=said, scripts=("workflows/workflows.js",))


_RUN_BUTTONS = (
    ("all", "Asks Claude about every piece that has no answer yet, then builds the outputs. "
            "This can take long; you may close the page."),
    ("status", "Counts what is done so far. No Claude calls."),
    ("build", "Writes the outputs again from the answers already stored. No Claude calls."),
)


def file_list(files, workflow, job, empty):
    if not files:
        return render('<p class="ai-note">{e}</p>\n', e=empty)
    items = join(render('<li><a class="ai-link" href="{h}">{p}</a> <span class="ai-note">{s}</span></li>',
                        h=pages.url("/ai/workflows/download", wf=workflow, job=job,
                                    path=item["path"]),
                        p=item["path"].split("/", 1)[1], s=size_text(item["size"]))
                 for item in files)
    return render('<ul class="ai-files">{i}</ul>\n', i=items)


def job_page(workflow, job, inputs, outputs, run, tail, said=""):
    buttons = join(render(
        '<form class="ai-runform" method="post" action="/ai/workflows/run">\n'
        '<input type="hidden" name="wf" value="{wf}">\n'
        '<input type="hidden" name="job" value="{job}">\n'
        '<input type="hidden" name="command" value="{c}">\n'
        '<button type="submit" class="ai-button ai-primary">{label}</button>\n'
        '<p class="ai-note">{what}</p>\n</form>\n',
        wf=workflow, job=job, c=command, label=COMMAND_WORDS[command], what=what)
        for command, what in _RUN_BUTTONS)
    mine = (run.get("workflow"), run.get("job")) == (workflow, job)
    body = join([
        render('<p><a class="ai-link" href="/ai/workflows">All workflows</a></p>\n'
               '<h2 class="ai-heading">{wf} · {job}</h2>\n', wf=workflow, job=job),
        render('<h3 class="ai-sub">Inputs</h3>\n'),
        file_list(inputs, workflow, job, "No input yet: upload the files this job works on."),
        render('<form id="aiUpload" class="ai-form" data-wf="{wf}" data-job="{job}">\n'
               '<label for="aiFiles">Add input files</label>\n'
               '<input id="aiFiles" type="file" multiple>\n'
               '<button type="submit" class="ai-button">Upload the chosen files</button>\n'
               '<p id="aiUploadState" class="ai-note" role="status"></p>\n</form>\n',
               wf=workflow, job=job),
        render('<h3 class="ai-sub">Run</h3>\n'), buttons,
        run_box(run, here=(workflow, job)),
        render('<p class="ai-note">A run keeps going when you close the page. It stops '
               'when the AI room restarts; starting it again continues where it stopped, '
               'because every answer is stored as it comes.</p>\n'),
        render('<pre id="aiRunLog" class="ai-log" data-mine="{m}">{t}</pre>\n',
               m="1" if mine else "0", t=tail if mine else ""),
        render('<h3 class="ai-sub">Outputs</h3>\n'),
        file_list(outputs, workflow, job, "No outputs yet."),
    ])
    return pages.layout("%s · Workflows" % job, Safe(body), current="workflows",
                        said=said, scripts=("workflows/workflows.js",))
