# Offline replay contract v1

Run `python3 -m routing_replay BUNDLE REQUEST`. Read two UTF-8 JSON objects. Success writes one JSON result to stdout. Input failures write a typed JSON error to stderr, exit 2 and produce no partial stdout. Unsupported schema, family or option is distinguished from invalid evidence, unknown scope and unresolved cursor.

The envelope contains `sha256` and `payload`. Calculate the checksum over the UTF-8 payload encoded as compact JSON with sorted keys, unescaped Unicode and no nonfinite numbers. The payload carries schema version 1, a generation, source and decoder versions, partition inventory and events. Each partition has an ID, view, inclusive end and baseline. Capture IDs and offsets are unique per partition after deduplicating retries. Committed offsets run from baseline offset plus one through end. Offset and epoch are nonnegative integers. Epoch increases on a new synchronization. Supported operations are upsert, withdraw, loss, sync_begin, sync_row, sync_end and peer_down. See fixtures/ for complete valid wire examples.

A BGP request selects tenant and optional view fields, generation, an exact cutoff vector for the selected partition set, and an optional IPv4 prefix. Requests for OSPFv2 supply an area and return uncovered. Missing inventory scopes produce an explicit scope error. State digests cover the complete selected BGP state and coverage before display filtering. The manifest identifies the input checksum, reducer and data versions and selected cursors. Input digests can differ across distinct serializations of the journal array. The logical state digest is invariant under equivalent cross-partition interleavings.

## Record fields

| Record | Fields |
| --- | --- |
| Payload | schema, generation, source_version, decoder_version, partitions, events |
| Partition | id, view, end, baseline |
| View | tenant, domain, source, vrf, router, peer, family, stage |
| Baseline | offset, epoch, complete, paths |
| Path | prefix, next_hop, as_path (ordered list of ASNs) |
| Event | partition, offset, capture, epoch, op; optional observed_at in integer microseconds |
| Operation payload | upsert and sync_row carry path; withdraw carries prefix; peer_down carries restart, one of none, unknown or graceful. Other operations have no payload fields. |

The file limit is 8 MiB per document. Supply canonical dotted IPv4 addresses and canonical IPv4 networks including prefix length. An empty AS path is valid. Partition IDs are unique within a bundle; capture IDs are partition-local. A retry at a later offset advances the cursor but has no second effect. Raw mutation counts distinguish subsequent equal observations with fresh capture IDs. Gaps have inclusive endpoints and open intervals have a null end.

The request carries tenant, generation and cutoff. Optional view filters use exact field values. Use an empty vector and ospf_area to query uncovered OSPFv2 coverage for an inventoried tenant. For BGP, the vector must include exactly the selected partitions, even if prefix filtering would hide all of their paths.
