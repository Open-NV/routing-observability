# OpenNV review publisher

This control branch implements the approved project constitution's specification and three-agent merge gates. It runs independently of candidate branches and executes no candidate code. The GitHub App can write checks and read the routing-observability repository. Its private key is an environment secret restricted to this protected branch. Only the trusted coordinator may change that environment or merge control changes. Keep its intake machine and Codex session store isolated from untrusted checkouts and execution. Repository administrators are part of the trust boundary.

The publisher recognizes Specs 001 (offline replay), 002 (isolated churn
lab), 003 (passive BMP capture and replay), 004 (observability prototype)
and 005 (deployment documentation).
Each has a pinned Git blob and shares the pinned constitution. Spec 003
also pins Specs 001 and 002 at the approved revision and candidate head.
Spec 004 pins Specs 001 through 003. Spec 005 pins Specs 001 through 004.
Every publication requires the human decision for the selected
spec. A dependency needs its own registration and owner decision before
the publisher can process it as a target. A new or amended specification
requires a reviewed change to its normative file manifest. The control
program is licensed under [Apache-2.0](LICENSE).

## Submit a review batch

Use the protected version of intake.py on the trusted coordinator. Supply the three independent reviewer session IDs and their common parent. Each reviewer's final output must be a JSON object with repository, pr, base, head, spec_blob, constitution_blob, role, verdict and evidence. Intake reads completed role-specific sessions directly and records the canonical SHA-256 digest of each receipt.

Prepare a JSON request with repository, pr, base, head, spec_pr, review_id, approved_commit, spec_number and spec_path. For the current owner, the GitHub decision text is “I approve Spec 001 and the project constitution at COMMIT.” Substitute the appropriate number and full SHA. The publisher checks the immutable account ID, review state, review commit and current blobs. Verification uses the latest submitted owner review at the selected revision. A later owner review, including a comment, must contain the approval statement to retain approval. An explicit review_id must match that current review. A null review_id automatically selects it. While it is absent the spec check fails and the three agent checks report their independent outcomes. Re-run publication when the review arrives.

Run the following from a trusted checkout of the control revision. Supply actual session IDs and a completed workflow run at the current control tip. Submit batches serially and verify check source, commit and conclusion before enabling merge. The GitHub environment is an administrator-only queue with capacity for one batch.

```sh
set -e
batch=$(mktemp)
python3 intake.py request.json "$parent" "$hygiene" "$security" "$technical" > "$batch"
gh variable set OPENNV_REVIEW_BATCH -R Open-NV/routing-observability --env opennv-review-publisher < "$batch"
rm "$batch"
gh run rerun "$run_id" -R Open-NV/routing-observability
```

The workflow runs on protected control-branch updates and can be rerun after intake. It rechecks the control tip, candidate base/head, three separate sessions, evidence digests and the human decision. Any changes to normative spec text require human approval. Disable any queued auto-merge before replacing evidence or revoking approval. Re-run publication if an approval is withdrawn or a finding changes. Compare check URLs to the current successful run before merging. An unavailable publisher cannot revoke already-posted checks. The coordinator must handle unavailable runs and publisher outages as pending. Reviews on new candidate commits require new evidence.

## Qualification and operation

The optional environment variable OPENNV_QUALIFICATION_PR selects a disposable PR from publisher-qualification-input into publisher-qualification-base. That mode publishes only publisher/qualification. A text fixture containing the line “expected pass” succeeds and other contents fail. Remove the variable after qualification.

Manage installation and rotate signing keys through the Open-NV organization. Bind production branch protection to the installed App ID for all four checks. Verify branch restrictions and environment deployment policies after repository visibility changes. Control-branch changes go through a PR, independent review and tests. Serialize publication and final merge decisions during bootstrap.
