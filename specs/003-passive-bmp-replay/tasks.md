# Tasks · Passive BMP replay prototype

## Capture

- [x] T001 [US1] Start the passive receiver and FRR exporter inside the existing isolated lab in `lab/bmp_lab.py` and `lab/bmp_collect.py`. BMP-01, BMP-02.
- [x] T002 [US1] Record phase boundaries and original FRR outputs in `lab/bmp_lab.py`. BMP-04.

## Replay and comparison

- [x] T003 [US2] Decode and convert the scoped BMP journal in `routing_replay/bmp.py`. BMP-02, BMP-03, BMP-06.
- [x] T004 [US2] Verify and compare artifacts offline in `routing_replay/bmp_artifact.py`. BMP-05, BMP-07.
- [x] T005 [US2] Test malformed evidence and failed comparison in `tests/test_bmp.py` and perform live and network-disabled acceptance runs. SC-01, SC-02, SC-04.

## Gap qualification

- [ ] T006 [US3] Capture interrupted and replacement connections, preserve stale coverage and test recovery against FRR. BMP-06, SC-03.

## Prototype evidence

- SC-01 passed twice. Both fresh Docker Desktop Linux arm64 containerlab runs matched ten out of ten independent FRR peer/checkpoint references.
- SC-02 passed. After teardown, two conversions of the second saved stream inside a network-disabled container produced byte-identical bundle, requests and comparison report. The existing replay CLI returned the churn prefix via A and B at the overlap checkpoint.
- SC-04 passed. Unit tests reject altered raw bytes and missing or incorrect boundaries. An intact reference with one changed next hop reports both values and fails comparison.
- SC-03 is open under T006. The prototype rejects an interrupted observation instead of producing a passing comparison. Multi-connection evidence, a replayable stale interval and replacement-baseline qualification are follow-up work.
