"""OpenNV's trusted, revision-bound GitHub check publisher."""
import base64
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.request

REPO = "Open-NV/routing-observability"
ROOT = "/repos/" + REPO
CONTROL = "opennv-publisher-control"
OWNER_ID = 42218163
SPEC_PATH = "specs/001-observation-foundation/spec.md"
SPEC_BLOB = "1faa0174c356076af43590e6024c5b8473fdaac6"
CONSTITUTION_BLOB = "c41fbecc1ed2a1ee0ec52d22c7892c19d80b82d6"
SPECIFICATIONS = {
    "001": (SPEC_PATH, SPEC_BLOB),
    "002": ("specs/002-containerlab-churn/spec.md", "cbfdca04886c8510ba0877d69a59e6d44982fc65"),
    "003": ("specs/003-passive-bmp-replay/spec.md", "776d4f0c4bcb5e42fa87342acb188473ecc63700"),
    "004": ("specs/004-observability-prototype/spec.md", "8136d254e940d19784af711308343dee568f1ca9"),
    "005": ("specs/005-deployment-documentation/spec.md", "d4056d957cf5652d74bb4c6d94680924e6306cac"),
}
SPECIFICATION_DEPENDENCIES = {
    "003": (SPECIFICATIONS["001"], SPECIFICATIONS["002"]),
    "004": (SPECIFICATIONS["001"], SPECIFICATIONS["002"], SPECIFICATIONS["003"]),
    "005": (
        SPECIFICATIONS["001"],
        SPECIFICATIONS["002"],
        SPECIFICATIONS["003"],
        SPECIFICATIONS["004"],
    ),
}
ROLES = ("open-source-hygiene", "security", "technical")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def api(path, token, data=None):
    request = urllib.request.Request("https://api.github.com" + path,
        data=None if data is None else json.dumps(data).encode(),
        headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                 "Content-Type": "application/json", "User-Agent": "OpenNV-review-publisher"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=")


def installation_token():
    now = int(time.time())
    app_id = int(os.environ["PUBLISHER_APP_ID"])
    header = b64(b'{"alg":"RS256","typ":"JWT"}')
    claims = {"iat": now - 60, "exp": now + 480, "iss": str(app_id)}
    payload = header + b"." + b64(json.dumps(claims).encode())
    with tempfile.NamedTemporaryFile() as key:
        key.write(os.environ.pop("PUBLISHER_PEM").encode())
        key.flush()
        sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", key.name],
                             input=payload, capture_output=True, check=True).stdout
    jwt = (payload + b"." + b64(sig)).decode()
    install = api(ROOT + "/installation", jwt)
    require(install["app_id"] == app_id and install["account"]["login"] == "Open-NV"
            and install["repository_selection"] == "selected", "Unexpected installation")
    token = api(f"/app/installations/{install['id']}/access_tokens", jwt, {
        "repositories": ["routing-observability"],
        "permissions": {"contents": "read", "pull_requests": "read", "checks": "write"}})["token"]
    return token


def check(name, passed, evidence, url):
    return {"name": name, "status": "completed", "conclusion": "success" if passed else "failure",
            "details_url": url, "output": {"title": name, "summary": evidence}}


def approved(review, revision, number):
    return (review.get("user", {}).get("id") == OWNER_ID
            and review.get("state") in ("APPROVED", "COMMENTED")
            and review.get("commit_id") == revision
            and (review.get("body") or "").strip() ==
                f"I approve Spec {number} and the project constitution at {revision}.")


def spec_review(read, batch):
    number = int(batch["spec_pr"])
    expected_id = batch.get("review_id")
    # Resolve the newest substantive decision by the pinned owner at this
    # revision. A dismissal or request for changes supersedes an earlier pass.
    latest = None
    page = 1
    while True:
        reviews = read(f"/pulls/{number}/reviews?per_page=100&page={page}")
        for review in reviews:
            if (review["user"]["id"] == OWNER_ID and review.get("commit_id") == batch["approved_commit"]
                    and review.get("state") != "PENDING"):
                latest = review
        if len(reviews) < 100:
            break
        page += 1
    if latest and (expected_id is None or latest["id"] == int(expected_id)):
        return latest
    return {"html_url": f"https://github.com/{REPO}/pull/{number}/files"}


def verdicts(pr, batch, review, same_files, run_url):
    base, head = pr["base"]["sha"], pr["head"]["sha"]
    require(pr["state"] == "open" and pr["base"]["ref"] == "main"
            and pr["base"]["repo"]["full_name"] == REPO, "Wrong PR target")
    context = {"repository": REPO, "pr": pr["number"], "base": base, "head": head}
    require(all(batch.get(k) == v for k, v in context.items()), "Stale review batch")
    ok = approved(review, batch["approved_commit"], batch["spec_number"]) and same_files
    results = [check("spec-approval", ok, "Spec-owner identity, decision, revision and normative blob comparison: "
                     + ("passed." if ok else "failed."), review["html_url"])]
    records = batch["reviews"]
    sessions = [r["session"] for r in records]
    require(len(records) == 3 and len(set(sessions)) == 3, "Require three independent sessions")
    for role in ROLES:
        matches = [r for r in records if r["receipt"]["role"] == role]
        require(len(matches) == 1, "Missing or duplicate role: " + role)
        item = matches[0]
        receipt = item["receipt"]
        require(all(receipt.get(k) == v for k, v in context.items()), "Stale agent receipt")
        require(receipt.get("spec_blob") == SPECIFICATIONS[batch["spec_number"]][1] and receipt.get("constitution_blob") == CONSTITUTION_BLOB,
                "Verdict concerns a different normative revision")
        require(receipt["verdict"] in ("pass", "changes-requested") and
                isinstance(receipt["evidence"], str) and receipt["evidence"].strip(), "Invalid verdict")
        require(digest(receipt) == item["digest"], "Corrupt receipt")
        results.append(check("review/" + role, receipt["verdict"] == "pass",
            receipt["evidence"] + f"\n\nSession `{item['session']}` · receipt SHA-256 `{item['digest']}`"
            + f"\n\nBase `{base}` · head `{head}`", run_url))
    return results


def digest(receipt):
    return hashlib.sha256(json.dumps(receipt, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def normative_entries(tree):
    require(tree["truncated"] is False, "Incomplete normative tree inventory")
    return {entry["path"]: (entry["mode"], entry["sha"]) for entry in tree["tree"]
            if re.fullmatch(r"specs/[^/]+/spec\.md", entry["path"]) or entry["path"] == ".specify/memory/constitution.md"}


def matches_manifest(number, trees, revision, head):
    entries = [SPECIFICATIONS[number], (".specify/memory/constitution.md", CONSTITUTION_BLOB)]
    entries.extend(SPECIFICATION_DEPENDENCIES.get(number, ()))
    return all(trees[ref].get(path) == ("100644", blob)
               for ref in (revision, head) for path, blob in entries)


def publish(token):
    read = lambda path: api(ROOT + path, token)
    require(read("/git/ref/heads/" + CONTROL)["object"]["sha"] == os.environ["GITHUB_SHA"],
            "Superseded publisher revision")
    run_url = f"https://github.com/{REPO}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
    qualification = os.environ.get("QUALIFICATION_PR", "")
    if qualification:
        pr = read(f"/pulls/{int(qualification)}")
        require(pr["state"] == "open" and pr["base"]["ref"] == "publisher-qualification-base"
                and pr["head"]["ref"] == "publisher-qualification-input"
                and pr["head"]["repo"]["full_name"] == REPO, "Wrong qualification target")
        fixture = read("/contents/publisher-qualification.txt?ref=" + pr["head"]["sha"])
        passed = base64.b64decode(fixture["content"]) == b"expected pass\n"
        results = [check("publisher/qualification", passed, "Disposable publisher fixture.", run_url)]
    else:
        batch = json.loads(os.environ["REVIEW_BATCH"])
        pr = read(f"/pulls/{int(batch['pr'])}")
        require(pr["state"] == "open" and pr["base"]["ref"] == "main", "Unexpected production target")
        try:
            revision, number = batch["approved_commit"], batch["spec_number"]
            require(re.fullmatch("[0-9a-f]{40}", revision) and number in SPECIFICATIONS,
                    "Unqualified spec or normative manifest")
            spec_path, _ = SPECIFICATIONS[number]
            require(batch["spec_path"] == spec_path, "Unexpected normative path")
            review = spec_review(read, batch)
            trees = {ref: normative_entries(read("/git/trees/" + ref + "?recursive=1"))
                     for ref in {revision, pr["head"]["sha"], pr["base"]["sha"]}}
            same_files = matches_manifest(number, trees, revision, pr["head"]["sha"])
            base_specs = trees[pr["base"]["sha"]].copy()
            head_specs = trees[pr["head"]["sha"]].copy()
            for path in (spec_path, ".specify/memory/constitution.md"):
                base_specs.pop(path, None)
                head_specs.pop(path, None)
            results = verdicts(pr, batch, review, same_files and base_specs == head_specs, run_url)
        except (KeyError, TypeError, ValueError) as error:
            reason = f"Evidence validation failed ({type(error).__name__}). Inspect the protected review batch."
            results = [check(name, False, reason, run_url)
                       for name in ("spec-approval", *("review/" + role for role in ROLES))]
    current = read(f"/pulls/{pr['number']}")
    require(current["state"] == "open" and
            all(current[k]["sha"] == pr[k]["sha"] for k in ("head", "base")), "PR moved during verification")
    for result in results:
        posted = api(ROOT + "/check-runs", token, {**result, "head_sha": pr["head"]["sha"]})
        require(posted["app"]["id"] == int(os.environ["PUBLISHER_APP_ID"]), "Unexpected check source")
        print(result["name"], result["conclusion"], posted["html_url"])
    require(all(r["conclusion"] == "success" for r in results), "At least one check failed")


if __name__ == "__main__":
    publish(installation_token())
