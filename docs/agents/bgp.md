# BGP via passive BMP

The router exports route-monitoring records over TCP to a passive BMP
receiver. The lab qualifies FRR 10.7.1 with IPv4 unicast pre-policy
Adj-RIB-In in the default VRF, using two synthetic peers. This profile
retains inbound paths before routing policy, including multiple peers that
advertise the same prefix. [BMP specification](../../specs/003-passive-bmp-replay/spec.md) · [RFC 7854](https://www.rfc-editor.org/rfc/rfc7854.html)

## Configure manually

Apply the following in the isolated lab or through the approved router
configuration process on a qualified site. Keep the receiver ready and
reachable before enabling a target.

1. Allocate a stable source ID. Record router ID, management and BMP source
   addresses, expected observer ASN, routing domain, VRF, address family,
   table stage and permitted peers. Use the source ID across receiver pod
   changes.
2. Configure the private receiver TCP endpoint and an ingress allowlist for
   the approved exporters. The lab uses TCP `11019`. For production,
   provision the receiver identity, source bindings and durable journal
   credentials through the approved platform configuration.
3. FRR requires the BMP module to be loaded by bgpd. In an approved FRR
   configuration, include `-M bmp` in the existing bgpd options. A daemon
   restart can affect routing sessions. Coordinate module activation with
   the router owner and its maintenance process.
4. Attach a BMP target to the correct BGP instance. The address below is a
   documentation example. Replace the ASN, target name and address with
   site inventory values. Keep the router's existing neighbor and export
   policies in place.

```text
router bgp 64512
 bmp targets opennv
  bmp connect 198.51.100.20 port 11019 min-retry 5000 max-retry 30000
  bmp monitor ipv4 unicast pre-policy
 exit
exit
```

The lab deploys this configuration inside the disposable observer, with a
shorter retry window to keep runs bounded. FRR documents the supported
monitoring families, module startup and Add-Path limitations. Qualify any
additional stage, family, VRF or exporter before treating it as covered.
[FRR 10.7.1 BMP configuration](https://github.com/FRRouting/frr/blob/frr-10.7.1/doc/user/bmp.rst) · [Lab exporter setup](../../lab/bmp_lab.py)

## Verify, disconnect and roll back

On the FRR observer, inspect the target and the independently retained peer
routes. Enable received-route visibility through the router's approved
configuration where required. The second command is an example for the
lab peer.

```sh
vtysh -c 'show bmp'
vtysh -c 'show bgp ipv4 unicast neighbors 10.77.1.2 received-routes json'
```

Verify receiver identity, received Peer Up and per-peer End-of-RIB, and compare
announcements, withdrawals and overlapping peer paths to FRR at the same
cutoff. A receiver restart opens a new transport epoch. Historical
coverage remains incomplete across the loss interval. Verify that the BGP
peer session stayed up during a BMP-only interruption if that is the
scenario under test. [Live gap and replay runbook](../../lab/README.md)

Remove only the named BMP target as the collection rollback. Verify it is
absent in `show bmp` and confirm that BGP neighbor state and export policy
remain as approved.

```text
router bgp 64512
 no bmp targets opennv
exit
```

For a deployment that forms an actual BGP peering, qualify session ownership
and independent export and import rejection first. The passive BMP profile
uses the router's existing BGP sessions as the observation source.
[Production deployment](../deploy/production.md) · [Configuration workflows](../configuration.md)
