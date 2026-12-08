# Spec 005 tasks

The standalone proof of concept predates approval. Completed tasks identify
work adopted from that prototype and the checks used to verify it.

## Preparation

- [x] T001 Record scope and reuse decisions in `specs/005-deployment-documentation/plan.md` and `specs/005-deployment-documentation/research.md` (DEP-01 through DEP-04).

## Foundation

- [x] T002 Document the portable capture and deployment boundary in `specs/005-deployment-documentation/data-model.md` and `specs/005-deployment-documentation/contracts/deployment.md` (DEP-01).

## US1 · Single-container replay

Independent check. Build the image, replay both protocols, load an additional
verified capture from a read-only mount and verify that job creation returns 405.

- [x] T003 [US1] Implement startup validation and read-only replay in `docs/examples/standalone/server.py`, following `SavedRun.id`, `SavedRun.document` and `SavedRunCatalog.runs` in [data-model.md](data-model.md) (DEP-01).
- [x] T004 [US1] Package both synthetic captures and the license in `docs/examples/standalone/Dockerfile` (DEP-01, DEP-04).
- [x] T005 [US1] Verify the standalone HTTP and catalog behavior in `tests/test_standalone.py` and exercise the container and mount from `docs/deploy/lab.md` (DEP-01).

## US2 · Live lab on either history store

Independent check. Complete BGP and OSPF jobs on each backend and compare
captured checkpoints against FRR and the two history stores.

- [x] T006 [P] [US2] Document initialization, both churn scenarios, export, parity and shutdown in `docs/deploy/lab.md` and `docs/operations.md` (DEP-02).

## US3 · Production deployment reference

Independent check. Trace each collector from input and traffic direction to
verification and rollback in both manual and GitOps workflows.

- [x] T007 [P] [US3] Document workload boundaries, routing ownership and failover qualification in `docs/deploy/production.md`, `docs/agents/bgp.md` and `docs/agents/ospf.md` (DEP-03).
- [x] T008 [US3] Document manual and GitOps delivery in `docs/configuration.md` with review inputs in `docs/examples/production/` (DEP-03).

## Project entry points and integration

- [x] T009 Verify the index, release and security paths in `docs/README.md`, `docs/releasing.md` and `SECURITY.md`. Add the value pitch, quickstart and synthetic screenshots to `README.md` and `docs/screenshots/` (DEP-04).
- [ ] T010 Attach exact-revision evidence from `specs/005-deployment-documentation/quickstart.md` to the PR and verify all four trusted checks after the dependency lands (DEP-01 through DEP-04).

## Dependencies and delivery order

Complete the decisions and shared interface first. US1 is the minimum runnable
example. The US2 and US3 documentation can progress in parallel once the
boundaries are recorded. Verify the public links after the guides are in place.
The final GitHub checks apply to the candidate against the main branch.
