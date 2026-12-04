# Research

- Use FRR's existing BMP module. The pinned image contains `bgpd_bmp.so`. Load it in the opt-in prototype lab and enable export only on the observer. FRR emits per-peer IPv4 empty UPDATE markers at the end of the initial dump. [FRR source](https://github.com/FRRouting/frr/blob/frr-10.7.1/bgpd/bgp_bmp.c)
- Use an auditable single-client standard-library receiver for the prototype. Persist exact TCP bytes and parse BMP lengths separately. The scoped decoder supports the FRR-generated IPv4 UPDATE subset documented by BMP v3. [RFC 7854](https://www.rfc-editor.org/rfc/rfc7854.html)
- Gate each change on the first next route operation after the prior byte cutoff. Check its peer, prefix and operation against the command issued. Capture FRR snapshots only after fixing the boundary. This uses the scoped BMP stream and serialized churn commands without a shared clock.

- Reject outbound Route Monitoring observations explicitly. Their peer header can otherwise resemble the inbound view. [RFC 8671](https://www.rfc-editor.org/rfc/rfc8671.html#section-6.1)
