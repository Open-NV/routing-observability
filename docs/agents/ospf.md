# Read-only OSPF link-state collection

The OSPF worker reads snapshots from a router already participating in the
routing domain. The worker's management session does not form an OSPF
adjacency. The lab runs OSPFv2 on disposable FRR routers and exercises Type 1
Router-LSAs in two areas. Discovery records describe the state sampled at
the selected cutoff, with area coverage reported separately.
[FRR OSPF information commands](https://docs.frrouting.org/en/stable-10.7/ospfd.html#showing-information)

## Configure a source manually

1. Choose an existing observation router that has the expected area in its
   LSDB. Record a stable source ID, router ID, management address, VRF,
   instance, approved area IDs and supported LSA types. Prefer the narrowest
   useful scope. Area identity includes the source and instance.
2. Choose a qualified read-only management interface. Give the collector
   a service identity limited to the required observation queries. The lab
   calls vtysh inside the FRR container. A deployed poller needs an approved
   management adapter and authorization at the device or management
   service. Store that credential outside the desired-state repository and
   refer to it by name.
3. Set the cadence and timeout as separate values. Budget the commands
   against device load and allow missed polls to show as gaps. Assign one
   active poller per target. Match the poller to the source addresses
   authorized on the management interface.
4. Validate one device and area manually before enabling scheduling. The
   following commands read the observation source and confirm its
   adjacency and computed routes.

```sh
vtysh -c 'show ip ospf database router json'
vtysh -c 'show ip ospf neighbor json'
vtysh -c 'show ip ospf route json'
```

### What to validate in the outputs

- A Router-LSA is area-scoped. Compare area, advertising router and link
  state ID together. Preserve sequence, checksum and age in the source
  evidence. Where the same router is present in multiple areas, treat its
  area LSAs as distinct.
- In the lab, verify that both adjacency directions are visible in the
  held Router-LSA snapshots. Check that the synthetic stub prefix appears
  and disappears in the expected area and matches the observer's computed
  intra-area route. SPF confirms the test route and is separate from the
  replayed LSDB.
- A refresh can change age or sequence without changing the links. The
  dashboard suppresses those refreshes from the topology changes it
  displays. A poll interval bounds what can be observed, so a change that
  happens and is reversed between polls may remain unseen. An unobserved
  area is marked uncovered.

## Disable or move a source

Stop scheduling the target and relinquish its collector ownership. Retain
the last checkpoint, and record the outage before an authorized replacement
takes over. Verify the replacement source identity, area list and reference
LSDB before showing fresh coverage. Existing routers continue their normal
OSPF operation throughout the collector change.

The lab's **Deploy OSPF lab** action configures and perturbs isolated FRR
routers to create evidence. Production read-only polling uses pre-existing
adjacencies and an approved management adapter. [Lab deployment](../deploy/lab.md) · [Production deployment](../deploy/production.md) · [Configuration workflows](../configuration.md)
