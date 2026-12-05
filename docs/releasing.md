# Open-source release preparation

The repository uses Apache-2.0 for OpenNV-owned work. The bundled GitHub
Spec Kit files carry their bundled MIT license. Report security findings
using the private path in [SECURITY.md](../SECURITY.md). Public examples
use synthetic lab data. [Repository license](../LICENSE) · [Spec Kit license](../third_party/spec-kit-LICENSE)

## Before publishing

1. Use a clean checkout at the candidate revision. Follow the
   [contribution workflow](../CONTRIBUTING.md) and confirm that changes have
   their applicable specification and independent reviews. Verify the
   protected GitHub check sources at the merge candidate.
2. Review the [deployment matrix](README.md#choose-a-deployment), sample
   configs, README and security reporting links. Describe the supported
   lab profiles and identify reference designs for production components.
   Tie support claims to a tested revision, environment and replay contract.
3. Validate the single-image build and walkthrough, including both bundled
   captures and read-only job behavior. Start each Compose backend profile,
   exercise BGP and OSPF in the isolated lab, verify exported evidence and
   run the parity tool for each protocol. Run the offline tests with
   networking disabled.
4. Check exported example files for real routing data, device hostnames,
   organization-specific paths and credentials. Record the component,
   dependency and base image versions, licenses and security review evidence.
   Use multi-architecture verification before advertising both platforms.
5. For distribution images, define the registry and tags, build from the
   approved revision, and publish image digests, SBOMs, provenance and
   checksums through the release pipeline. Verify a clean pull by digest
   before announcing the release. Document the support scope, compatibility,
   artifact formats and migration path in release notes.

The project has a public source repository and development prototypes. A
production release claim requires the independent
[qualification plan](deploy/production.md#rollout-and-qualification),
including real collector transport and ownership, security, restore and
site approval. Pair each release claim with the evidence that supports it.
