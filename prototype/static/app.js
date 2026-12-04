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
let selected,
  run,
  windowRange,
  detailRange,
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

async function listRuns(preferred) {
  const { runs } = await api("/api/runs");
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
    byId("runs").value = preferred || selected || runs[0].id;
    await selectRun(byId("runs").value || runs[0].id);
  }
}

async function selectRun(id) {
  selected = id;
  const revision = ++change;
  const capture = await api(route());
  if (revision !== change) return;
  run = capture;
  byId("checkpoints").replaceChildren(
    new Option("Selected time or event", ""),
    ...Object.entries(checkpoints).map(
      ([key, label]) => new Option(label, run.checkpoints[key].sequence),
    ),
  );
  const comparison = await api(route("/comparison"));
  if (revision !== change) return;
  byId("verification").textContent = comparison.passed
    ? "FRR verified"
    : "FRR comparison failed";
  byId("verification").classList.toggle("warn", !comparison.passed);
  await setRange(run.from_ms, run.to_ms, revision);
}

async function setRange(from, to, revision = change) {
  const pendingReplay = requestNumber;
  const request = ++rangeRequest;
  windowRange = { from, to };
  byId("rangeStart").value = inputTime(from);
  byId("rangeEnd").value = inputTime(to);
  const chart = await api(
    route("/history?" + new URLSearchParams(windowRange)),
  );
  if (revision !== change || request !== rangeRequest) return;
  renderChart(chart);
  await drill(windowRange, pendingReplay);
}

function renderChart(data) {
  const max = Math.max(
    1,
    ...data.buckets.map((item) => item.upsert + item.withdraw),
  );
  byId("chart").replaceChildren(
    ...data.buckets.map((item, index) => {
      const button = element("button", "", "bucket");
      button.type = "button";
      button.dataset.bucket = index;
      button.setAttribute("aria-pressed", "false");
      button.setAttribute(
        "aria-label",
        time(item.from_ms) +
          " to " +
          time(item.to_ms) +
          " UTC, " +
          item.upsert +
          (item.upsert === 1 ? " announcement, " : " announcements, ") +
          item.withdraw +
          (item.withdraw === 1 ? " withdrawal" : " withdrawals"),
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

async function drill(range, pendingReplay = requestNumber) {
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
    await showReplay({ at: Math.min(range.to, run.to_ms) });
}

async function loadEvents() {
  const revision = change;
  const request = ++historyRequest;
  const data = await api(
    route("/history?" + new URLSearchParams({ ...detailRange, page })),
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
      row.append(
        moment,
        element(
          "td",
          item.op === "upsert" ? "Announce" : "Withdraw",
          "change-" + item.op,
        ),
        element("td", item.prefix || item.path.prefix),
        element("td", item.partition.toUpperCase()),
      );
      return row;
    }),
  );
  if (!data.events.length) {
    const row = element("tr");
    const cell = element(
      "td",
      "No announcements or withdrawals in this range.",
    );
    cell.colSpan = 4;
    row.append(cell);
    byId("events").append(row);
  }
  byId("previous").disabled = page === 0;
  byId("next").disabled = (page + 1) * 200 >= data.total;
}

async function showReplay(query) {
  const revision = change;
  const request = ++requestNumber;
  const result = await api(route("/replay?" + new URLSearchParams(query)));
  if (revision !== change || request !== requestNumber) return;
  current = result.sequence;
  const mark = Object.values(run.checkpoints).some(
    (item) => item.sequence === current,
  );
  byId("checkpoints").value = mark ? String(current) : "";
  byId("stateTime").textContent =
    time(result.at_ms) +
    " UTC · " +
    result.paths.length +
    " paths · " +
    result.manifest.state_sha256.slice(0, 12);
  byId("coverage").replaceChildren(
    ...result.coverage.map((item) =>
      element(
        "span",
        "Peer " + item.partition.toUpperCase() + " · " + item.status,
        "pill" + (item.status === "complete" ? "" : " warn"),
      ),
    ),
  );
  byId("paths").replaceChildren(
    ...result.paths.map((item) => {
      const row = element("tr");
      row.append(
        element("td", item.prefix),
        element(
          "td",
          item.partition.toUpperCase() + (item.stale ? " (stale)" : ""),
        ),
        element("td", item.next_hop),
        element("td", item.as_path.join(" ")),
      );
      return row;
    }),
  );
  for (const row of byId("events").children)
    row.classList.toggle("selected", Number(row.dataset.sequence) === current);
}

async function watchJob(job) {
  let active = job;
  for (let attempt = 0; attempt < 240; attempt++) {
    const label = active.config?.label || job.config?.label || "Capture";
    if (active.state === "complete") {
      notify(label + " captured and verified against FRR.");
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

for (const id of ["openDeploy", "emptyDeploy"])
  byId(id).addEventListener("click", () => byId("deploy").showModal());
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
  selectRun(event.currentTarget.value).catch(showError),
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
  byId("backend").textContent =
    health.backend === "postgres" ? "PostgreSQL" : "ClickHouse";
  byId("fixtures").textContent =
    health.fixture_tests === "not-run"
      ? "Fixture tests · not run here"
      : "Fixture test status unavailable";
  await listRuns();
  const { jobs } = await api("/api/jobs");
  const active = jobs.find((job) => !job.state || job.state === "running");
  if (active) await watchJob(active);
})().catch(showError);
