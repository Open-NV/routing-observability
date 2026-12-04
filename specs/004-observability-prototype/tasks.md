# Prototype tasks

- [x] T401 Build the two Compose profiles and the isolated containerlab worker.
- [x] T402 Capture observation timestamps and persist verified runs under equivalent database adapters.
- [x] T403 Deploy a typed agent configuration and inspect historical churn and route state through the dashboard.
- [x] T404 Exercise real FRR churn through each profile and run same-capture backend parity and browser checks.

## Acceptance evidence

Both Compose profiles ran their own FRR 10.7.1 containerlab captures. Each
matched the observer at 10 out of 10 peer checkpoints. Chrome exercised
configuration deployment, an activity bucket, a routing event and the
two-peer overlap checkpoint on both dashboards. A shared capture returned
identical results from both database profiles across 13 run, history, FRR
comparison and replay requests. Both stacks retained earlier captured runs
through web and lab container recreation. All 34 offline tests passed
locally and with networking disabled.
