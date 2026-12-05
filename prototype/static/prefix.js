"use strict";

function createPrefixExplorer({
  api,
  element,
  capture,
  sequence,
  selectSequence,
}) {
  const node = (id) => document.getElementById(id);
  const asn = (value) => (value == null ? "Unknown" : "AS" + value);
  const peer = (row) =>
    row.peer_ip + (row.peer_asn == null ? "" : " · " + asn(row.peer_asn));
  const observer = (row) =>
    row.observer_ip +
    (row.observer_asn == null ? "" : " · " + asn(row.observer_asn));
  const path = (row) =>
    row.as_path == null
      ? "Unknown"
      : row.as_path.map(asn).join(" → ") || "Empty path";
  const datetime = (ms) =>
    new Date(ms).toISOString().replace("T", " ").replace("Z", " UTC");
  let request = 0;
  let active = null;

  function status(text) {
    node("prefixStatus").textContent = text;
    node("prefixStatus").hidden = !text;
  }

  function reset() {
    ++request;
    active = null;
    node("prefixResults").hidden = true;
    status("");
  }

  function clearLink() {
    const url = new URL(location.href);
    for (const key of ["prefix", "capture", "sequence"])
      url.searchParams.delete(key);
    history.replaceState(null, "", url);
  }

  function address(target, index) {
    return (
      "?" +
      new URLSearchParams({
        capture: capture(),
        prefix: target,
        sequence: index,
      })
    );
  }

  function link(label, target, index) {
    const anchor = element("a", label, "prefix-link");
    anchor.href = address(target, index);
    anchor.addEventListener("click", (event) => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)
        return;
      event.preventDefault();
      search(target, index, true);
    });
    return anchor;
  }

  function cell(target, index) {
    const td = element("td");
    td.append(link(target, target, index));
    return td;
  }

  function table(id, rows, columns, empty) {
    const target = node(id);
    target.replaceChildren(
      ...rows.map((values) => {
        const row = element("tr");
        for (const value of values) {
          const td = element("td");
          if (value instanceof Node) td.append(value);
          else td.textContent = value;
          row.append(td);
        }
        return row;
      }),
    );
    if (rows.length === 0) {
      const row = element("tr");
      const td = element("td", empty);
      td.colSpan = columns;
      row.append(td);
      target.append(row);
    }
  }

  function summary(label, values) {
    const item = element("div", "", "prefix-stat");
    item.append(
      element("span", label),
      element("strong", values.length ? values.map(asn).join(", ") : "—"),
    );
    return item;
  }

  function render(result) {
    node("prefixResults").hidden = false;
    node("prefixTitle").textContent = result.target;
    node("prefixTime").textContent =
      (result.match === "covering" ? "Covering prefixes" : "Exact prefix") +
      " · " +
      datetime(result.at_ms);
    node("prefixSummary").replaceChildren(
      summary("Origin ASes at cutoff", result.origin_asns),
      summary("Directly observing ASes at cutoff", result.observing_asns),
    );
    node("prefixCoverage").replaceChildren(
      ...result.observations.map((item) => {
        const text =
          observer(item) + " via " + item.peer_ip + " · " + item.coverage;
        return element(
          "span",
          text,
          "pill" + (item.coverage === "complete" ? "" : " warn"),
        );
      }),
    );
    node("prefixPathCount").textContent =
      result.path_count > result.paths.length
        ? "Showing " +
          result.paths.length +
          " of " +
          result.path_count +
          " recorded paths."
        : "";
    table(
      "prefixPaths",
      result.paths.map((row) => [
        row.prefix + (row.stale ? " (stale)" : ""),
        observer(row),
        peer(row),
        asn(row.origin_asn),
        path(row),
        row.next_hop,
      ]),
      6,
      "No path recorded at this cutoff.",
    );
    node("prefixEventCount").textContent =
      result.event_count > result.events.length
        ? "Showing the latest " +
          result.events.length +
          " of " +
          result.event_count +
          " changes."
        : "";
    table(
      "prefixEvents",
      result.events.map((row) => [
        link(datetime(row.at_ms), result.target, row.sequence),
        row.op === "withdraw" ? "Withdraw" : "Announce",
        row.prefix,
        peer(row),
        asn(row.origin_asn),
        path(row),
      ]),
      6,
      "No matching announcements or withdrawals through this cutoff.",
    );
  }

  async function search(value, index, focus = false) {
    const target = value.trim();
    const key = capture();
    if (!key || !target)
      return status(
        "Choose a BGP capture and enter an IPv4 prefix or address.",
      );
    const token = ++request;
    node("prefixInput").value = target;
    node("prefixResults").hidden = true;
    status("Searching the selected capture…");
    const query = new URLSearchParams({ q: target });
    if (index != null) query.set("sequence", index);
    try {
      const result = await api("/api/runs/" + key + "/prefix?" + query);
      if (request !== token || capture() !== key) return;
      active = { target: result.target, sequence: result.sequence };
      status("");
      render(result);
      history.replaceState(null, "", address(result.target, result.sequence));
      if (focus) node("prefixTitle").focus();
      if (sequence() !== result.sequence) await selectSequence(result.sequence);
    } catch (error) {
      if (request === token) status(error.message);
    }
  }

  node("prefixForm").addEventListener("submit", (event) => {
    event.preventDefault();
    const cutoff = active?.sequence ?? sequence();
    search(node("prefixInput").value, cutoff >= 0 ? cutoff : null);
  });
  node("closePrefix").addEventListener("click", () => {
    reset();
    clearLink();
    node("prefixInput").focus();
  });
  return {
    search,
    cell,
    reset,
    clearLink,
    follow(index) {
      if (!active || active.sequence === index) return;
      const target = active.target;
      active = { target, sequence: index };
      return search(target, index);
    },
    show(visible) {
      if (!visible) reset();
      node("prefixExplorer").hidden = !visible;
    },
  };
}
