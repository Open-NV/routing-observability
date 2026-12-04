# Data model

- Run identity identifies the sealed artifact. The prototype records a single connection from the isolated observer.
- A raw frame has a start and exclusive end byte position. A route observation is identified by run, connection, frame start and operation ordinal. Peer A and B have separate replay partitions.
- A checkpoint records a frame-aligned exclusive byte position. Conversion derives the inclusive partition vector by counting events through that position.
- Each FRR snapshot is the original JSON response to the observer's received-routes query for one peer at one checkpoint.
- The manifest carries run identity, scope, source and tool versions, checkpoint boundaries and SHA-256 for raw and FRR inputs. Offline conversion emits the bundle, requests and report.
