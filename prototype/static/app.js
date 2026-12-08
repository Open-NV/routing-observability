"use strict";
const byId = (id) => document.getElementById(id);
const time = (ms) => new Date(ms).toISOString().slice(11, 23);
const inputTime = (ms) => new Date(ms).toISOString().slice(0, 23);
const checkpoints = {
  baseline: "Initial baseline",
  "a-announces": "A announces",
  "both-advertise": "Both peers advertise",
  "a-withdraws": "A withdraws",
  restored: "Baseline restored",
};
const ospfProfile = "frr-ospfv2-lsdb";
const ospfCheckpoints = {
  baseline: "Initial LSDB",
  "area-zero-add": "Area 0 link added",
  "area-one-add": "Both area links present",
  "area-zero-remove": "Area 0 link removed",
  restored: "Baseline restored",
};
const ospfView = () => byId("protocol").value === ospfProfile;
let selected,
  run,
  windowRange,
  detailRange,
  replaySelection,
  page = 0,
  current = -1,
  change = 0,
  requestNumber = 0,
  historyRequest = 0,
  rangeRequest = 0,
  drillRequest = 0;

async function api(path, options) {
  const response = await fetch(path, options);
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "Request failed");
  return body;
}

function element(tag, text, style) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (style) node.className = style;
  return node;
}

function notify(text) {
  byId("notice").hidden = !text;
  byId("notice").textContent = text;
}

function showError(error) {
  notify(error.message);
}
function route(tail = "") {
  return "/api/runs/" + selected + tail;
}

const prefixExplorer = createPrefixExplorer({
  api,
  element,
  capture: () => selected,
  sequence: () => current,
  selectSequence: (sequence) => showReplay({ sequence }, false),
});

function scopedQuery(params) {
  const query = new URLSearchParams(params);
  if (ospfView()) {
    query.set("area", byId("area").value);
  } else if (byId("asn").value) {
    query.set("asn", byId("asn").value);
    query.set("as_match", byId("asMatch").value);
  }
  return query;
}

function peerLabel(partition) {
  const asn = run.peer_asns[partition];
  return partition.toUpperCase() + (asn ? " · AS" + asn : "");
}

async function listRuns(preferred) {
  const inventory = await api("/api/runs");
  const requested = inventory.runs.find((item) => item.id === preferred);
  if (requested) {
    byId("protocol").value = requested.profile;
    syncProtocolAddress();
  }
  const runs = inventory.runs.filter(
    (item) => item.profile === byId("protocol").value,
  );
  const isOSPF = ospfView();
  prefixExplorer.show(!isOSPF);
  byId("protocolDescription").textContent = isOSPF
    ? "Inspect link-state changes and observed Router-LSAs in each area."
    : "Inspect BGP changes and replay the routes the observer had received.";
  byId("openDeploy").textContent = isOSPF
    ? "＋ Deploy OSPF lab"
    : "＋ Deploy BGP agent";
  if (byId("openDeploy").hidden) {
    byId("emptyText").textContent =
      "Mount a verified recording for this protocol at /captures and restart the dashboard.";
  } else {
    byId("emptyText").textContent = isOSPF
      ? "Deploy the two-area lab to capture FRR Router-LSA snapshots."
      : "Deploy an agent to capture announcements and withdrawals from the two FRR peers.";
  }
  byId("empty").hidden = runs.length > 0;
  byId("workspace").hidden = runs.length === 0;
  byId("runs").replaceChildren(
    ...runs.map(
      (item) =>
        new Option(
          item.label +
            " · " +
            new Date(item.created_ms)
              .toISOString()
              .slice(0, 19)
              .replace("T", " "),
          item.id,
        ),
    ),
  );
  if (runs.length) {
    const id =
      runs.find((item) => item.id === (preferred || selected))?.id ||
      runs[0].id;
    byId("runs").value = id;
    await selectRun(id);
  }
}

async function selectRun(id) {
  selected = id;
  prefixExplorer.reset();
  current = -1;
  windowRange = null;
  detailRange = null;
  replaySelection = null;
  const revision = ++change;
  const capture = await api(route());
  if (revision !== change) return;
  run = capture;
  const isOSPF = ospfView();
  byId("asScope").hidden = isOSPF;
  byId("areaScope").hidden = !isOSPF;
  if (isOSPF) {
    const previous = byId("area").value;
    byId("area").replaceChildren(
      ...run.areas.map((area) => new Option(area, area)),
    );
    byId("area").value = run.areas.includes(previous) ? previous : run.areas[0];
  } else {
    const previousAS = byId("asn").value;
    byId("asn").replaceChildren(
      new Option("All ASes", ""),
      ...run.asns.map((asn) => new Option("AS" + asn, asn)),
    );
    byId("asn").value = run.asns.includes(Number(previousAS)) ? previousAS : "";
    byId("asMatch").disabled = !byId("asn").value;
  }
  for (const [id, bgp, ospf] of [
    ["timeSource", "Collector receipt time · UTC", "FRR snapshot time · UTC"],
    ["positiveLegend", "Announcements", "LSAs installed or changed"],
    ["negativeLegend", "Withdrawals", "LSAs removed"],
    ["eventSubjectHeading", "Prefix", "Router-LSA / link"],
    ["eventPeerHeading", "Peer", "Advertising router"],
    ["replayTitle", "Replayed routes", "Observed Router-LSAs"],
    ["subjectHeading", "Prefix", "Link state ID"],
    ["peerHeading", "Peer", "Advertising router"],
    ["nextHopHeading", "Next hop", "Sequence"],
    ["pathHeading", "AS path", "Links"],
  ])
    byId(id).textContent = isOSPF ? ospf : bgp;
  byId("checkpoints").replaceChildren(
    new Option("Selected time or event", ""),
    ...Object.entries(isOSPF ? ospfCheckpoints : checkpoints).map(
      ([key, label]) => new Option(label, run.checkpoints[key].sequence),
    ),
  );
  const comparison = await api(route("/comparison"));
  if (revision !== change) return;
  byId("verification").textContent = comparison.passed
    ? isOSPF
      ? "FRR LSDB and SPF verified"
      : "FRR verified"
    : "FRR comparison failed";
  byId("verification").classList.toggle("warn", !comparison.passed);
  await setRange(run.from_ms, run.to_ms, revision);
}

async function setRange(from, to, revision = change, focus) {
  const pendingReplay = requestNumber;
  const request = ++rangeRequest;
  windowRange = { from, to };
  byId("rangeStart").value = inputTime(from);
  byId("rangeEnd").value = inputTime(to);
  const chart = await api(route("/history?" + scopedQuery(windowRange)));
  if (revision !== change || request !== rangeRequest) return;
  renderChart(chart, focus?.range);
  await drill(focus?.range || windowRange, pendingReplay, focus?.selection);
}

function renderChart(data, selectedRange) {
  const max = Math.max(
    1,
    ...data.buckets.map((item) => item.upsert + item.withdraw),
  );
  byId("chart").replaceChildren(
    ...data.buckets.map((item, index) => {
      const button = element("button", "", "bucket");
      button.type = "button";
      button.dataset.bucket = index;
      button.setAttribute(
        "aria-pressed",
        String(
          item.from_ms === selectedRange?.from &&
            item.to_ms === selectedRange?.to,
        ),
      );
      button.setAttribute(
        "aria-label",
        time(item.from_ms) +
          " to " +
          time(item.to_ms) +
          " UTC, " +
          item.upsert +
          (ospfView()
            ? " LSA installs or changes, "
            : item.upsert === 1
              ? " announcement, "
              : " announcements, ") +
          item.withdraw +
          (ospfView()
            ? " LSA removals"
            : item.withdraw === 1
              ? " withdrawal"
              : " withdrawals"),
      );
      button.title = button.getAttribute("aria-label");
      for (const [kind, count] of [
        ["ann", item.upsert],
        ["wd", item.withdraw],
      ]) {
        const segment = element("span", "", kind);
        segment.style.height = (count * 95) / max + "%";
        button.append(segment);
      }
      button.addEventListener("click", () => {
        for (const item of byId("chart").children)
          item.setAttribute("aria-pressed", "false");
        button.setAttribute("aria-pressed", "true");
        drill({ from: item.from_ms, to: item.to_ms }).catch(showError);
      });
      return button;
    }),
  );
  byId("ticks").replaceChildren(
    element("span", time(data.from_ms)),
    element("span", time(data.to_ms)),
  );
}

async function drill(range, pendingReplay = requestNumber, selection) {
  detailRange = { ...range };
  page = 0;
  const revision = change;
  const request = ++drillRequest;
  await loadEvents();
  if (
    revision === change &&
    request === drillRequest &&
    pendingReplay === requestNumber
  )
    await showReplay(selection || { at: Math.min(range.to, run.to_ms) });
}

async function loadEvents() {
  const revision = change;
  const request = ++historyRequest;
  const data = await api(
    route("/history?" + scopedQuery({ ...detailRange, page })),
  );
  if (revision !== change || request !== historyRequest) return;
  byId("eventRange").textContent =
    data.total +
    (data.total === 1 ? " change · " : " changes · ") +
    time(data.from_ms) +
    " – " +
    time(data.to_ms);
  byId("events").replaceChildren(
    ...data.events.map((item) => {
      const row = element("tr");
      row.dataset.sequence = item.sequence;
      row.classList.toggle("selected", item.sequence === current);
      const moment = element("td");
      const button = element("button", time(item.at_ms), "row-select");
      button.type = "button";
      button.setAttribute(
        "aria-label",
        "Replay at event " + time(item.at_ms) + " UTC",
      );
      button.addEventListener("click", () =>
        showReplay({ sequence: item.sequence }).catch(showError),
      );
      moment.append(button);
      if (ospfView()) {
        const links = [
          ...item.added.map((link) => "+ " + link),
          ...item.removed.map((link) => "− " + link),
        ];
        row.append(
          moment,
          element("td", item.kind, "change-" + item.op),
          element("td", links.join(", ") || item.lsa.lsid),
          element("td", item.lsa.router),
        );
      } else {
        row.append(
          moment,
          element(
            "td",
            item.op === "upsert" ? "Announce" : "Withdraw",
            "change-" + item.op,
          ),
          prefixExplorer.cell(item.prefix || item.path.prefix, item.sequence),
          element("td", peerLabel(item.partition)),
        );
      }
      return row;
    }),
  );
  if (!data.events.length) {
    const row = element("tr");
    const cell = element(
      "td",
      ospfView()
        ? "No Router-LSA changes in this area and time range."
        : "No announcements or withdrawals in this range.",
    );
    cell.colSpan = 4;
    row.append(cell);
    byId("events").append(row);
  }
  byId("previous").disabled = page === 0;
  byId("next").disabled = (page + 1) * 200 >= data.total;
}

async function showReplay(query, updatePrefix = true) {
  replaySelection = query;
  const revision = change;
  const request = ++requestNumber;
  const result = await api(route("/replay?" + scopedQuery(query)));
  if (revision !== change || request !== requestNumber) return;
  current = result.sequence;
  const mark = Object.values(run.checkpoints).some(
    (item) => item.sequence === current,
  );
  byId("checkpoints").value = mark ? String(current) : "";
  const isOSPF = ospfView();
  const entries = isOSPF ? result.lsas : result.paths;
  byId("stateTime").textContent =
    time(isOSPF ? result.sampled_at_ms : result.at_ms) +
    " UTC · " +
    entries.length +
    (isOSPF ? " Router-LSAs · " : " paths · ") +
    result.manifest.state_sha256.slice(0, 12);
  byId("coverage").replaceChildren(
    element("span", "Capture coverage", "peer-coverage-label"),
    ...result.coverage.map((item) =>
      element(
        "span",
        (isOSPF
          ? "Area " + item.area
          : "Peer " + item.partition.toUpperCase()) +
          " · " +
          item.status,
        "pill" + (["complete", "sampled"].includes(item.status) ? "" : " warn"),
      ),
    ),
  );
  byId("paths").replaceChildren(
    ...entries.map((item) => {
      const columns = isOSPF
        ? [
            item.lsid,
            item.router,
            item.sequence_number,
            item.link_labels.join(", "),
          ]
        : [
            item.prefix,
            peerLabel(item.partition) + (item.stale ? " (stale)" : ""),
            item.next_hop,
            item.as_path.join(" "),
          ];
      const row = element("tr");
      row.append(
        ...columns.map((value, index) =>
          !isOSPF && index === 0
            ? prefixExplorer.cell(value, result.sequence)
            : element("td", value),
        ),
      );
      return row;
    }),
  );
  if (!entries.length) {
    const row = element("tr");
    const cell = element(
      "td",
      isOSPF
        ? "No observed Router-LSAs at this cutoff."
        : "No matching paths at this cutoff.",
    );
    cell.colSpan = 4;
    row.append(cell);
    byId("paths").append(row);
  }
  for (const row of byId("events").children)
    row.classList.toggle("selected", Number(row.dataset.sequence) === current);
  if (updatePrefix) await prefixExplorer.follow(current);
}

async function watchJob(job) {
  let active = job;
  for (let attempt = 0; attempt < 240; attempt++) {
    const label = active.config?.label || job.config?.label || "Capture";
    if (active.state === "complete") {
      notify(label + " captured and verified against FRR.");
      prefixExplorer.clearLink();
      await listRuns(active.id);
      return;
    }
    if (active.state === "failed") throw new Error(active.error);
    notify(
      label +
        (active.state === "running"
          ? " is capturing real FRR churn…"
          : " is queued for the lab…"),
    );
    await new Promise((resolve) => setTimeout(resolve, 1000));
    active = await api("/api/jobs/" + job.id);
  }
  throw new Error("The capture is still running. Reload to check progress.");
}

function showDeployProfile() {
  const isOSPF = byId("agentProfile").value === ospfProfile;
  byId("deployTitle").textContent = isOSPF
    ? "Deploy OSPF lab"
    : "Deploy BGP agent";
  byId("agentScope").textContent = isOSPF
    ? "Read-only Type 1 LSA snapshots · areas 0.0.0.0 and 0.0.0.1"
    : "Default VRF · pre-policy Adj-RIB-In · two synthetic peers";
}

for (const id of ["openDeploy", "emptyDeploy"])
  byId(id).addEventListener("click", () => {
    byId("agentProfile").value = byId("protocol").value;
    showDeployProfile();
    byId("deploy").showModal();
  });
byId("agentProfile").addEventListener("change", showDeployProfile);
function syncProtocolAddress() {
  history.replaceState(
    null,
    "",
    location.pathname + location.search + (ospfView() ? "#ospf" : ""),
  );
}
byId("protocol").value =
  location.hash === "#ospf" ? ospfProfile : "frr-bmp-ipv4";
byId("protocol").addEventListener("change", () => {
  prefixExplorer.clearLink();
  syncProtocolAddress();
  ++change;
  current = -1;
  windowRange = null;
  detailRange = null;
  replaySelection = null;
  listRuns().catch(showError);
});
byId("closeDeploy").addEventListener("click", () => byId("deploy").close());
byId("config").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.submitter;
  const error = byId("deployError");
  error.hidden = true;
  button.disabled = true;
  try {
    const values = new FormData(event.currentTarget);
    const job = await api("/api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        label: values.get("label"),
        profile: values.get("profile"),
        pace: Number(values.get("pace")),
      }),
    });
    byId("deploy").close();
    watchJob(job).catch(showError);
  } catch (failure) {
    error.textContent = failure.message;
    error.hidden = false;
  } finally {
    button.disabled = false;
  }
});
byId("runs").addEventListener("change", (event) =>
  selectRun(event.currentTarget.value)
    .then(prefixExplorer.clearLink)
    .catch(showError),
);
byId("resetRange").addEventListener("click", () =>
  setRange(run.from_ms, run.to_ms).catch(showError),
);
byId("applyRange").addEventListener("click", () => {
  const from = Date.parse(byId("rangeStart").value + "Z");
  const to = Date.parse(byId("rangeEnd").value + "Z");
  if (!Number.isFinite(from) || !Number.isFinite(to) || from > to)
    return notify("Select a valid UTC time range.");
  setRange(from, to).catch(showError);
});
byId("checkpoints").addEventListener("change", (event) => {
  if (event.currentTarget.value !== "")
    showReplay({ sequence: Number(event.currentTarget.value) }).catch(
      showError,
    );
});
function applyScopeFilter() {
  byId("asMatch").disabled = !byId("asn").value;
  if (!windowRange) return;
  const focus =
    replaySelection && detailRange
      ? { range: detailRange, selection: replaySelection }
      : undefined;
  setRange(windowRange.from, windowRange.to, ++change, focus).catch(showError);
}
byId("asn").addEventListener("change", applyScopeFilter);
byId("asMatch").addEventListener("change", applyScopeFilter);
byId("area").addEventListener("change", applyScopeFilter);
byId("previous").addEventListener("click", () => {
  page--;
  loadEvents().catch(showError);
});
byId("next").addEventListener("click", () => {
  page++;
  loadEvents().catch(showError);
});

(async () => {
  const health = await api("/api/health");
  const deployEnabled = health.deploy_enabled === true;
  byId("openDeploy").hidden = !deployEnabled;
  byId("emptyDeploy").hidden = !deployEnabled;
  byId("fixtureStatus").textContent =
    health.fixture_tests === "not-run"
      ? "Fixture tests run separately in GitHub CI. This dashboard has no local test result."
      : "Fixture test status is unavailable.";
  byId("verificationDetails").hidden = false;
  const link = new URLSearchParams(location.search);
  const linkedCapture = link.get("capture");
  if (link.has("prefix") && linkedCapture) {
    byId("protocol").value = "frr-bmp-ipv4";
    syncProtocolAddress();
  }
  await listRuns(linkedCapture);
  if (link.has("prefix") && !ospfView()) {
    if (linkedCapture && linkedCapture !== selected) {
      notify("The linked capture is unavailable on this dashboard.");
    } else {
      await prefixExplorer.search(link.get("prefix"), link.get("sequence"));
    }
  }
  const { jobs } = await api("/api/jobs");
  const active = jobs.find((job) => !job.state || job.state === "running");
  if (active) await watchJob(active);
})().catch(showError);
