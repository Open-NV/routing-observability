# Research

- Use FRR's existing BMP module. The pinned image contains `bgpd_bmp.so`. Load it in the opt-in prototype lab and enable export only on the observer. FRR emits per-peer IPv4 empty UPDATE markers at the end of the initial dump. [FRR source](https://github.com/FRRouting/frr/blob/frr-10.7.1/bgpd/bgp_bmp.c)
- Use an auditable single-client standard-library receiver for the prototype. Persist exact TCP bytes and parse BMP lengths separately. The scoped decoder supports the FRR-generated IPv4 UPDATE subset documented by BMP v3. [RFC 7854](https://www.rfc-editor.org/rfc/rfc7854.html)
- Gate each change on the first next route operation after the prior byte cutoff. Check its peer, prefix and operation against the command issued. Capture FRR snapshots only after fixing the boundary. This uses the scoped BMP stream and serialized churn commands without a shared clock.

- Reject outbound Route Monitoring observations explicitly. Their peer header can otherwise resemble the inbound view. [RFC 8671](https://www.rfc-editor.org/rfc/rfc8671.html#section-6.1)

- For the gap scenario the receiver closes the second connection after one full Route Monitoring frame. This gives a deterministic interruption without relying on a sleep to beat the exporter. Compare BGP session counters across all FRR snapshots and use the final connection's per-peer End-of-RIB markers as recovery boundaries. [RFC 7854 §3.3](https://www.rfc-editor.org/rfc/rfc7854.html#section-3.3)

- The BMP lab observer accepts incoming peering TCP connections from the two advertisers. This avoids simultaneous startup opens, which can leave this FRR release emitting a placeholder OPEN in a BMP Peer Up. The decoder still requires full OPEN PDUs. [Pinned FRR exporter source](https://github.com/FRRouting/frr/blob/frr-10.7.1/bgpd/bgp_bmp.c)
