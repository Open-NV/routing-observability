# Spec 005 validation quickstart

Use Docker and the [lab guide](../../docs/deploy/lab.md) from the repository root.

1. **DEP-01.** Build and run the standalone image with the documented read-only
   settings. Open both bundled recordings. Confirm that `GET /api/health`
   reports `replay-files` with deployment disabled, and that a lab job
   submission returns HTTP 405. Restart with a distinct verified portable
   capture mounted at `/captures` and check that it appears in the capture list.
2. **DEP-02.** On an isolated lab host, exercise both Compose profiles. Run the
   BGP and OSPF lab jobs on each and check their comparisons against FRR.
   Export a saved run and use [the parity procedure](../../docs/operations.md)
   to compare responses for the same evidence on both backends. Stop the profiles.
3. **DEP-03.** Review the [production](../../docs/deploy/production.md) and
   [configuration](../../docs/configuration.md) guides. Check their manual and
   GitOps steps, internal BMP Service, deployment-specific egress, and
   qualification before production deployment.
4. **DEP-04.** Follow the links from the [documentation index](../../docs/README.md)
   to the release and security reporting guidance. Confirm that the standalone
   image includes `/opt/app/LICENSE` and the public screenshots use the bundled
   synthetic recordings.

Run the [offline suite](../../README.md#replay-the-sample-incident-from-the-cli)
for the file-backed adapter and replay regressions.
