"""Deterministic scoped reconstruction. All cursors are inclusive."""
from .format import VIEW_KEYS, address, digest, fields, label, number, require, unpack


class ViewState:
    def __init__(self, baseline):
        self.epoch = baseline["epoch"]
        self.paths = {p["prefix"]: (p, self.epoch) for p in baseline["paths"]}
        self.staged = None
        self.sync_interrupted = False
        self.intervals = []
        self.missing = []
        if not baseline["complete"]:
            self.uncertain(baseline["offset"], "partial_baseline")

    @property
    def stale(self):
        return bool(self.intervals and self.intervals[-1]["end"] is None)

    def uncertain(self, offset, reason):
        if not self.stale:
            self.intervals.append({"start": offset, "end": None, "reason": reason})

    def interrupt(self, offset, reason):
        self.uncertain(offset, reason)
        self.staged = None
        self.sync_interrupted = True

    def gap(self, first, last):
        self.interrupt(first, "missing_offsets")
        self.missing.append([first, last])

    def complete(self, offset):
        if self.stale:
            self.intervals[-1]["end"] = offset - 1
        self.staged = None
        self.sync_interrupted = False

    def apply(self, event):
        op, epoch, offset = event["op"], event["epoch"], event["offset"]
        if op == "sync_begin":
            require(epoch >= self.epoch, "Superseded session epoch")
            self.epoch = epoch
            self.uncertain(offset, "synchronizing")
            self.staged = {}
            self.sync_interrupted = False
            return
        if self.sync_interrupted and epoch > self.epoch:
            # Capture loss can hide a session transition. Preserve uncertainty
            # until a complete replacement baseline supplies positive evidence.
            self.epoch = epoch
        require(epoch == self.epoch, "Event lacks a matching session epoch")
        if op == "loss":
            self.interrupt(offset, "capture_loss")
        elif op == "peer_down":
            if event["restart"] == "none":
                self.paths.clear()
                self.complete(offset)
            else:
                self.interrupt(offset, "peer_restart_uncertain")
        elif op == "sync_end":
            require(self.staged is not None or self.sync_interrupted, "Unmatched sync_end")
            if self.staged is not None:
                self.paths = self.staged
                self.complete(offset)
        elif op == "withdraw":
            self.paths.pop(event["prefix"], None)
            if self.staged is not None:
                self.staged.pop(event["prefix"], None)
        else:
            path = event["path"]
            if op == "upsert":
                self.paths[path["prefix"]] = (path, epoch)
            else:
                require(self.staged is not None or self.sync_interrupted, "Unmatched sync_row")
            if self.staged is not None:
                self.staged[path["prefix"]] = (path, epoch)


def reduce_view(part, journal, cutoff):
    pid, baseline = part["id"], part["baseline"]
    scope = {"partition": pid, "view": part["view"]}
    cursor = baseline["offset"]
    if cutoff < cursor:
        return [], {**scope, "status": "uncovered", "reason": "before_baseline",
                    "intervals": [], "missing_offsets": [], "observations": 0}
    state = ViewState(baseline)
    seen, observations = {}, 0
    for offset, event in sorted(journal.items()):
        if offset > cutoff:
            break
        capture = event["capture"]
        content = {k: v for k, v in event.items() if k != "offset"}
        duplicate = capture in seen
        require(not duplicate or seen[capture] == content, "Conflicting capture identity")
        seen[capture] = content
        if offset <= baseline["offset"]:
            continue
        if offset > cursor + 1:
            state.gap(cursor + 1, offset - 1)
        cursor = offset
        if not duplicate:
            state.apply(event)
            observations += 1
    if cursor < cutoff:
        state.gap(cursor + 1, cutoff)
    paths = [{**scope, **path, "epoch": epoch, "stale": state.stale}
             for _, (path, epoch) in sorted(state.paths.items())]
    return paths, {**scope, "status": "incomplete" if state.stale else "complete",
                   "intervals": state.intervals, "missing_offsets": state.missing,
                   "epoch": state.epoch, "observations": observations}


def replay(doc, request):
    payload, inventory, journals = unpack(doc)
    fields(request, ("tenant", "generation", "cutoff"), ("view", "prefix", "ospf_area"))
    label(request["tenant"])
    require(request["generation"] == payload["generation"], "Unknown journal generation", "unresolved_cursor")
    selector = request.get("view", {})
    fields(selector, (), VIEW_KEYS[1:])
    for value in selector.values():
        label(value)
    for key, value in (("family", "ipv4-unicast"), ("stage", "pre-policy-adj-rib-in")):
        require(key not in selector or selector[key] == value, "Unsupported view", "unsupported")
    selected = {pid: part for pid, part in inventory.items()
                if part["view"]["tenant"] == request["tenant"]
                and all(part["view"][k] == v for k, v in selector.items())}
    require(selected, "Unknown observation scope", "unknown_scope")
    cutoffs = request["cutoff"]
    require(isinstance(cutoffs, dict), "Invalid cutoff vector", "unresolved_cursor")
    if "prefix" in request:
        address(request["prefix"], network=True)
    paths, coverage = [], []
    if "ospf_area" in request:
        address(request["ospf_area"])
        require(not cutoffs and "prefix" not in request and not selector, "Unsupported OSPF query", "unsupported")
        coverage.append({"area": request["ospf_area"], "status": "uncovered", "reason": "no_ospf_source"})
    else:
        require(set(cutoffs) == set(selected), "Cutoff must name each selected partition", "unresolved_cursor")
        for pid in sorted(selected):
            cutoff = cutoffs[pid]
            number(cutoff)
            require(cutoff <= selected[pid]["end"], "Cutoff beyond journal end", "unresolved_cursor")
            rows, status = reduce_view(selected[pid], journals[pid], cutoff)
            paths.extend(rows)
            coverage.append(status)
    scope = {k: v for k, v in request.items() if k not in ("cutoff", "generation", "prefix")}
    manifest = {"scope": scope, "filters": {k: request[k] for k in ("prefix",) if k in request}, "generation": payload["generation"], "cutoff": cutoffs,
                "bundle_sha256": doc["sha256"], "source_version": payload["source_version"],
                "decoder_version": payload["decoder_version"], "reducer_version": "1",
                "state_sha256": digest({"paths": paths, "coverage": coverage})}
    visible = [p for p in paths if "prefix" not in request or p["prefix"] == request["prefix"]]
    return {"paths": visible, "coverage": coverage, "manifest": manifest}
