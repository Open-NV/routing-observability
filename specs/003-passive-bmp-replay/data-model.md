# Data model

- Run identity identifies the sealed artifact. A healthy artifact records one connection. A gap artifact records three ordered connections and two receiver-confirmed closures from the isolated observer.
- A raw frame has a start and exclusive end byte position. A route observation is identified by run, connection, frame start and operation ordinal. Peer A and B have separate replay partitions.
- A checkpoint records the byte position seen immediately before the churn command and the frame-aligned exclusive end of its witness. Conversion derives the inclusive partition vector by counting events through that position.
- Each FRR snapshot is the original JSON response to the observer's received-routes query for one peer at one checkpoint.
- The manifest carries run identity, scope, source and tool versions, checkpoint boundaries and SHA-256 for raw and FRR inputs. Offline conversion emits the bundle, requests and report.
