"""Find immutable release artifacts from a successful manual build of this commit."""
import json
import os
import re
import subprocess
from urllib.parse import urlencode

WORKFLOW = ".github/workflows/release.yml"
REQUIRED = {
    "linux-release", "windows-release", "macos-release", "macos-intel-release",
    "worlded-release", "update-index-release",
}


def find_preflight(api, repo, sha):
    query = urlencode(dict(event="workflow_dispatch", branch="main", status="success",
                           head_sha=sha, per_page=20))
    runs = api(f"actions/workflows/release.yml/runs?{query}")["workflow_runs"]
    for run in runs:
        if not (run["path"] == WORKFLOW and run["event"] == "workflow_dispatch"
                and run["head_branch"] == "main" and run["head_sha"] == sha
                and run["head_repository"]["full_name"] == repo
                and run["status"] == "completed" and run["conclusion"] == "success"):
            continue
        run_id = int(run["id"])
        artifacts = api(f"actions/runs/{run_id}/artifacts?per_page=100")["artifacts"]
        selected = [a for a in artifacts if a["name"] in REQUIRED]
        if len(selected) != len(REQUIRED) or {a["name"] for a in selected} != REQUIRED:
            continue
        if all(not a["expired"] and a["size_in_bytes"] > 0
               and re.fullmatch(r"sha256:[0-9a-f]{64}", a.get("digest") or "")
               and a["workflow_run"]["id"] == run_id and a["workflow_run"]["head_sha"] == sha
               for a in selected):
            return run_id, [int(a["id"]) for a in selected]
    return None


def main():
    repo = os.environ["GITHUB_REPOSITORY"]

    def api(path):
        return json.loads(subprocess.check_output(["gh", "api", f"repos/{repo}/{path}"]))

    result = find_preflight(api, repo, os.environ["GITHUB_SHA"])
    if not result:
        print("No complete preflight for this commit. Running the full validation matrix.")
        return
    run_id, artifacts = result
    print(f"Using validated release packages from https://github.com/{repo}/actions/runs/{run_id}")
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print(f"run_id={run_id}", file=out)
        print("artifact_ids=" + ",".join(map(str, artifacts)), file=out)


if __name__ == "__main__":
    main()
