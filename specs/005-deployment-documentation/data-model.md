# Spec 005 data model

The standalone example uses the portable run model already validated in
[`prototype/model.py`](../../prototype/model.py). The adapter holds validated
documents in an in-memory lookup. Metadata and protocol-specific replay come
from the existing model and replay APIs.

| Field | Standalone rule |
| --- | --- |
| `SavedRun.id` | Use the validated deployment ID in `job.id` as the key. Identical duplicate documents share one entry. Conflicting documents with the same key fail startup. |
| `SavedRun.document` | Validate the complete portable run before serving it, including its declared BGP or OSPF profile and its verification evidence. |
| `SavedRunCatalog.runs` | Load up to the existing `MAX_RUNS` limit across bundled and mounted recordings. Reject an oversized catalog at startup. |

The production desired state is described in the
[configuration guide](../../docs/configuration.md). Its site examples
illustrate stable sources, reviewed revisions and credential references.
They describe a proposed interface for future production workloads.
