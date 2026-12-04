# Implementation plan

Run a standard library Python UI/API container with separate PostgreSQL and ClickHouse adapters. Keep one bounded immutable capture per storage record and use the Spec 001 reducer at recorded collector-time cutoffs. Persist original evidence in the lab volume. A privileged worker runs containerlab inside Docker-in-Docker with networking disabled at its outer boundary. It consumes typed job files and publishes results atomically. Registry transfer happens at image build. The dashboard calls same-origin endpoints and exposes no arbitrary configuration or command input.

## Constitution check

Track the prototype and evidence on a draft branch under the owner's end-to-end prototype request. Keep approved Specs 001 through 003 unchanged. Retain the existing independent reviewers and protected merge policy.
