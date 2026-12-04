# Lab command contract

`python3 lab/run.py ACTION` accepts up, check, exercise, stage-a, restore or down. Commands target only the named disposable Compose project and its three inner routers. A successful checkpoint writes one JSON line with the peer views. Failure returns nonzero with a diagnostic. Up and down also report runtime lifecycle progress.
