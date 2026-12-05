# OpenNV Routing Observability

Reconstruct the BGP paths and OSPF topology visible from a particular observation point during an incident. Every answer should identify its source, cutoff and coverage, including periods when collection was interrupted.

## Replay the sample incident

With Python 3.11 or newer, run the CLI from the checkout. It uses the standard library and local JSON files.

```sh
python3 -m routing_replay fixtures/incident.json fixtures/request.json
```

At this cutoff the observer still has 198.51.100.0/24 via peer B and now sees 192.0.2.0/24 via peer C. The result identifies the view, epoch and staleness of each path, coverage for each selected partition, and the digests needed to repeat the query.

Run `python3 -m unittest discover -s tests -v` for the fixture suite. To verify operation with networking disabled, run:

```sh
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
  --user 65534:65534 --tmpfs /tmp -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD:/work:ro" -w /work \
  python:3.11-alpine@sha256:7fbad8e4652eae0186429a6f26cf5b23e27e8c6fd7ac4d0cfd7a6988cdeea1e1 \
  python -m unittest discover -s tests -v
```

- Read the [deployment and operations guide](docs/README.md) for the single-container lab, optional containerlab and production reference.
- Start the [Route Observatory prototype](prototype/README.md) with PostgreSQL or ClickHouse and deploy a disposable BGP capture from the browser.
- Review the [first specification](specs/001-observation-foundation/spec.md) for examples and acceptance criteria.
- Run the [optional containerlab BGP churn lab](lab/README.md) to observe actual eBGP route announcements and withdrawals.
- Read the [architecture review and roadmap](docs/design-review.md) for the proposed system boundaries and outstanding decisions.
- Follow the [contribution workflow](CONTRIBUTING.md) for spec approval, implementation and review.
- Read the [security policy](SECURITY.md) for private reporting.

OpenNV-owned work uses [Apache License 2.0](LICENSE). Bundled GitHub Spec Kit scripts, templates, workflow and agent skills retain the [upstream MIT license](third_party/spec-kit-LICENSE).
