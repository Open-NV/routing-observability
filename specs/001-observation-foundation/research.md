# Design decisions

Select one stable BGP view per journal partition. A peer reset stays ordered with that peer's route mutations. An explicit cursor vector removes any dependency on clock synchronization. The format reserves a contiguous integer offset range for each partition and declares its durable upper bound; a missing offset within that range is evidence of a gap.

Stage replacement baseline rows separately. Replace last-known state only on a matching completed synchronization. Retain gap intervals in historical output. Use canonical JSON with integer and string protocol fields so object key order and equivalent cross-partition interleavings cannot change state digests. SHA-256 detects bundle corruption; source authentication is outside this offline format.
