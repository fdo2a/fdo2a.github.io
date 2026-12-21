"""Send a scheduled Japan daily request to the private Actions worker."""

from base64 import b64decode
from hashlib import sha256
from io import BytesIO
import re
import subprocess
import time
from zipfile import BadZipFile, ZipFile

from scripts.japan import native_handoff as H
from scripts.prepub import submit

REPO = submit.RUNNER_REPO
WORKFLOW = "jp-native.yml"
BRANCH = "drafts"
RESULT_JOB = "Deliver approved editions"
RESULT_STEP = re.compile(r"Store approved ZIP ([0-9a-f]{64})")
# One serialized worker may be running when a new request arrives. Poll immediately.
QUEUE_BUDGET = 42 * 60
ATTEMPT_LIMIT = QUEUE_BUDGET + (42 + 5 + 2) * 60  # approval, delivery, transitions
RESULT_LIMIT = 1_000_000  # GitHub Contents returns Base64 for files up to 1 MB.
ARTIFACT_LIMIT = 5_000_000


class Pending(Exception):
    """The private run has not finished within this poll window."""


def api(path, *, method="GET", data=None):
    result, why = submit._api(method, path, subprocess.run, body=data)
    if result is None:
        raise submit.SubmitError(f"Private Japan worker: {path}: {why}")
    return result


def workflow_blob(ref):
    return api(f"contents/.github/workflows/{WORKFLOW}?ref={ref}")["sha"]


def stage_request(run_dir, request, trial_bundle=None):
    run_id = request["schedule_run_id"]
    files = {f"jp-native/{run_id}/request.json": run_dir / "native-request.json"}
    if trial_bundle:
        files[f"jp-native/{run_id}/site.bundle"] = trial_bundle
    return submit.upload(files, BRANCH, f"Japan native request {run_id}")


def dispatch(request, request_commit, trial_base=None):
    expected_workflow = workflow_blob("main")
    inputs = {"run_id": request["schedule_run_id"], "request_sha": request_commit,
              "site_sha": request["script_commit"], "data_sha": request["input_commit"]}
    if trial_base:
        inputs["trial_base_sha"] = trial_base
    api(f"actions/workflows/{WORKFLOW}/dispatches", method="POST", data={
        "ref": "main", "inputs": inputs})
    return expected_workflow


def unpack_result(data, out):
    if len(data) > ARTIFACT_LIMIT:
        raise submit.SubmitError("Private result archive exceeded its size limit")
    try:
        with ZipFile(BytesIO(data)) as archive:
            if sorted(archive.namelist()) != sorted(H.ARTIFACTS):
                raise submit.SubmitError("Private worker result contains unexpected files")
            if any(item.file_size > ARTIFACT_LIMIT for item in archive.infolist()):
                raise submit.SubmitError("Private result file exceeded its size limit")
            files = {name: archive.read(name) for name in H.ARTIFACTS}
    except BadZipFile as exc:
        raise submit.SubmitError("Private worker result is not a valid archive") from exc
    out.mkdir(mode=0o700)
    for name, data in files.items():
        (out / name).write_bytes(data)


def read_result(worker_id, attempt):
    if type(worker_id) is not int or type(attempt) is not int or worker_id < 1 or attempt < 1:
        raise submit.SubmitError("Invalid private worker run or attempt")
    jobs = api(f"actions/runs/{worker_id}/attempts/{attempt}/jobs")["jobs"]
    steps = [step for job in jobs if job["name"] == RESULT_JOB and job["conclusion"] == "success"
             for step in job["steps"] if step["conclusion"] == "success"]
    digests = [match[1] for step in steps if (match := RESULT_STEP.fullmatch(step["name"]))]
    if len(digests) != 1:
        raise submit.SubmitError("The private workflow did not record a unique approved ZIP digest")

    ref = f"jp-native-result-{worker_id}-{attempt}"
    # Contents is served by GitHub. The Actions artifact endpoint redirects to blob storage.
    result = api(f"contents/result.zip?ref={ref}")
    size = result.get("size")
    content = result.get("content")
    if (result.get("type") != "file" or result.get("encoding") != "base64"
            or type(size) is not int or not 0 < size <= RESULT_LIMIT or not isinstance(content, str)):
        raise submit.SubmitError("Private GitHub returned invalid approved ZIP metadata")
    try:
        data = b64decode("".join(content.splitlines()), validate=True)
    except ValueError as exc:
        raise submit.SubmitError("Private GitHub returned invalid approved ZIP bytes") from exc
    if len(data) != size or sha256(data).hexdigest() != digests[0]:
        raise submit.SubmitError("The private approved ZIP does not match the workflow digest")
    return data


def wait(run_id, workflow, out, renew, *, seconds=ATTEMPT_LIMIT):
    end = time.monotonic() + seconds
    interval = time.monotonic() + 8 * 60
    worker_id = None
    while time.monotonic() < end:
        if worker_id is None:
            runs = api(f"actions/workflows/{WORKFLOW}/runs?event=workflow_dispatch&per_page=30")
            hits = [run for run in runs["workflow_runs"]
                    if run["display_title"] == f"Japan native {run_id}" and run["head_branch"] == "main"]
            if len(hits) > 1:
                raise submit.SubmitError("More than one private Japan run has the same request ID")
            if hits:
                worker_id = hits[0]["id"]
        if worker_id is not None:
            worker = api(f"actions/runs/{worker_id}")
            if worker["status"] == "completed":
                if worker["conclusion"] != "success":
                    raise submit.SubmitError(f"Private Japan worker {worker_id}: {worker['conclusion']}")
                if not re.fullmatch(r"[0-9a-f]{40}", worker["head_sha"]) or workflow_blob(worker["head_sha"]) != workflow:
                    raise submit.SubmitError("Private Japan worker ran an unrecognized workflow version")
                attempt = worker["run_attempt"]
                data = read_result(worker_id, attempt)
                latest = api(f"actions/runs/{worker_id}")
                if (latest["status"], latest["conclusion"], latest["head_sha"], latest["run_attempt"]) == (
                        "completed", "success", worker["head_sha"], attempt):
                    unpack_result(data, out)
                    return worker_id
        if time.monotonic() >= interval:
            renew()
            interval = time.monotonic() + 8 * 60
        time.sleep(max(0, min(15, end - time.monotonic())))
    raise Pending
