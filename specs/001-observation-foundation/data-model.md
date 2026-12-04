# Data model

A view descriptor binds a partition to tenant, domain, source, VRF, router, peer, family and stage. Each prefix has a canonical network address, next hop, ordered AS path and observed session epoch. An initial checkpoint includes a cursor, completeness, epoch and known paths. A journal event has a capture ID unique within its partition, offset, epoch and operation. Identity conflicts are errors. Equal payloads with different capture IDs represent separate observations.

Coverage is per partition. A missing offset, source loss, uncertain peer-down or replacement sync opens an incomplete interval. A completed resync closes it and clears stale paths. A definite non-graceful peer-down supplies evidence for an empty current view. A cutoff before the checkpoint has uncovered state. A prefix display filter runs after all transitions and continuity checks.

An offset gap or loss during synchronization invalidates the staged baseline. Ignore its remaining rows and end marker for replacement purposes. A new uninterrupted begin/end pair repairs current state. Live upserts and withdrawals during a valid synchronization apply to both last-known and staged state in journal order; a sync_row only updates the staged state. This format assumes the producer has reconciled baseline and live ordering before recording the bundle.
