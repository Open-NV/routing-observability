# OpenNV Routing Observability

Reconstruct the BGP paths and OSPF topology visible from a particular observation point during an incident. Every answer should identify its source, cutoff and coverage, including periods when collection was interrupted.

**Project status.** The first pull request proposes an offline BGP replay foundation. The repository currently contains project governance and GitHub Spec Kit tooling. Collectors, databases, deployment manifests and a query service are future work.

- Review the [first specification](specs/001-observation-foundation/spec.md) for examples and acceptance criteria.
- Read the [architecture review and roadmap](docs/design-review.md) for the proposed system boundaries and outstanding decisions.
- Follow the [contribution workflow](CONTRIBUTING.md) for spec approval, implementation and review.
- Read the [security policy](SECURITY.md) for private reporting.

OpenNV-owned work uses [Apache License 2.0](LICENSE). Bundled GitHub Spec Kit scripts, templates, workflow and agent skills retain the [upstream MIT license](third_party/spec-kit-LICENSE).
