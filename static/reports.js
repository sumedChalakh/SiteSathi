// SiteSaathi Stage 5 frontend: Saved DPR list, detail view, PDF link, and WhatsApp plain-text copy.

const VERIFICATION_FALLBACK = "Supervisor-reported. Not independently verified.";

const container = document.getElementById("reportsContainer");
const pageSubtitle = document.getElementById("pageSubtitle");
const banner = document.getElementById("reportsBanner");
const bannerText = document.getElementById("reportsBannerText");

function showError(message) {
  bannerText.textContent = message;
  banner.classList.add("is-error");
  banner.hidden = false;
}

function formatNumber(val) {
  if (val === null || val === undefined) {
    return "Not stated";
  }
  return String(val);
}

function formatText(val) {
  if (val === null || val === undefined || String(val).trim() === "") {
    return "Not stated";
  }
  return String(val).trim();
}

function getWorkLines(report) {
  if (!Array.isArray(report.work_done) || report.work_done.length === 0) {
    return ["Not stated"];
  }
  return report.work_done.map((w) => {
    const loc = formatText(w.location);
    const qty =
      w.quantity === null || w.quantity === undefined
        ? "Not stated"
        : `${formatNumber(w.quantity)} ${formatText(w.unit)}`;
    return `${formatText(w.activity)} — Location: ${loc}, Quantity: ${qty}`;
  });
}

function getManpowerLines(report) {
  if (report.manpower_status === "none") {
    return ["None reported"];
  }
  if (
    report.manpower_status === "not_asked" ||
    report.manpower_status === "not_available" ||
    !Array.isArray(report.manpower) ||
    report.manpower.length === 0
  ) {
    return ["Not stated"];
  }
  return report.manpower.map((m) => `${formatText(m.trade)}: ${formatNumber(m.count)}`);
}

function getMaterialLines(report) {
  if (report.materials_status === "none") {
    return ["None reported"];
  }
  if (
    report.materials_status === "not_asked" ||
    report.materials_status === "not_available" ||
    !Array.isArray(report.materials) ||
    report.materials.length === 0
  ) {
    return ["Not stated"];
  }
  return report.materials.map(
    (m) =>
      `${formatText(m.name)}: ${formatNumber(m.quantity)} ${formatText(m.unit)} (${formatText(
        m.movement
      )})`
  );
}

function getBlockerLines(report) {
  if (!Array.isArray(report.blockers)) {
    return ["Not stated"];
  }
  const cleaned = report.blockers.map((b) => String(b).trim()).filter(Boolean);
  return cleaned.length > 0 ? cleaned : ["Not stated"];
}

function buildConciseSummary(record) {
  const report = record.report;
  const work = getWorkLines(report)[0];
  const manpower = getManpowerLines(report).join(", ");
  const materials = getMaterialLines(report)[0];
  return `Work: ${work} | Manpower: ${manpower} | Materials: ${materials}`;
}

function buildWhatsAppText(record) {
  const report = record.report;
  const note = record.verification_note || VERIFICATION_FALLBACK;
  const lines = [
    `SiteSaathi Daily Progress Report (Report #${record.id})`,
    `Date: ${record.report_date}`,
    `Site: ${formatText(record.site_name || report.site_name)}`,
    "",
    "Work Done:",
    ...getWorkLines(report).map((line) => `- ${line}`),
    "",
    "Manpower:",
    ...getManpowerLines(report).map((line) => `- ${line}`),
    "",
    "Materials:",
    ...getMaterialLines(report).map((line) => `- ${line}`),
    "",
    "Blockers:",
    ...getBlockerLines(report).map((line) => `- ${line}`),
    "",
    `Supervisor Confirmed: ${report.supervisor_confirmed ? "Yes" : "No"}`,
    note,
  ];
  return lines.join("\n");
}

async function copyTextToClipboard(text) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const area = document.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "");
  area.style.position = "absolute";
  area.style.left = "-9999px";
  document.body.appendChild(area);
  area.select();
  document.execCommand("copy");
  document.body.removeChild(area);
}

function makeListValue(lines) {
  if (lines.length === 1 && (lines[0] === "Not stated" || lines[0] === "None reported")) {
    const span = document.createElement("span");
    if (lines[0] === "Not stated") {
      span.className = "value-muted";
    }
    span.textContent = lines[0];
    return span;
  }
  const ul = document.createElement("ul");
  ul.className = "report-detail-list";
  for (const line of lines) {
    const li = document.createElement("li");
    li.textContent = line;
    ul.appendChild(li);
  }
  return ul;
}

function makeDetailRow(labelText, valueNodeOrText) {
  const row = document.createElement("div");
  row.className = "review-row";
  const dt = document.createElement("dt");
  dt.textContent = labelText;
  const dd = document.createElement("dd");
  if (typeof valueNodeOrText === "string") {
    if (valueNodeOrText === "Not stated") {
      const span = document.createElement("span");
      span.className = "value-muted";
      span.textContent = valueNodeOrText;
      dd.appendChild(span);
    } else {
      dd.textContent = valueNodeOrText;
    }
  } else {
    dd.appendChild(valueNodeOrText);
  }
  row.append(dt, dd);
  return row;
}

function renderReportsList(records) {
  pageSubtitle.textContent = "Saved Daily Progress Reports (newest first)";
  container.textContent = "";

  if (!records || records.length === 0) {
    const card = document.createElement("section");
    card.className = "review-card";
    const msg = document.createElement("p");
    msg.textContent = "No saved reports yet. Start a new voice DPR to create one.";
    const note = document.createElement("p");
    note.className = "verification-footer";
    note.textContent = VERIFICATION_FALLBACK;
    card.append(msg, note);
    container.appendChild(card);
    return;
  }

  const list = document.createElement("div");
  list.className = "reports-list";

  for (const record of records) {
    const card = document.createElement("article");
    card.className = "report-list-card";

    const top = document.createElement("div");
    top.className = "report-list-top";
    const title = document.createElement("h2");
    title.className = "report-list-title";
    title.textContent = `Report #${record.id} — ${record.report_date}`;
    const site = document.createElement("span");
    site.className = "review-meta";
    site.textContent = `Site: ${formatText(record.site_name || record.report?.site_name)}`;
    top.append(title, site);

    const summary = document.createElement("p");
    summary.textContent = buildConciseSummary(record);

    const actions = document.createElement("div");
    actions.className = "report-actions-row";

    const detailLink = document.createElement("a");
    detailLink.href = `/reports/${record.id}`;
    detailLink.className = "btn-action btn-primary-action";
    detailLink.textContent = "View Details";

    const pdfLink = document.createElement("a");
    pdfLink.href = `/api/reports/${record.id}/pdf`;
    pdfLink.className = "btn-action btn-outline-action";
    pdfLink.textContent = "Download PDF";

    actions.append(detailLink, pdfLink);

    const footer = document.createElement("p");
    footer.className = "verification-footer";
    footer.textContent = record.verification_note || VERIFICATION_FALLBACK;

    card.append(top, summary, actions, footer);
    list.appendChild(card);
  }

  container.appendChild(list);
}

function renderReportDetail(record) {
  const report = record.report;
  pageSubtitle.textContent = `Report #${record.id} (${record.report_date})`;
  container.textContent = "";

  const card = document.createElement("section");
  card.className = "review-card";

  const header = document.createElement("div");
  header.className = "review-header";
  const h2 = document.createElement("h2");
  h2.textContent = `Daily Progress Report #${record.id}`;
  const status = document.createElement("span");
  status.className = "state-badge state-saved";
  status.textContent = report.supervisor_confirmed ? "Confirmed" : "Draft";
  header.append(h2, status);

  const dl = document.createElement("dl");
  dl.className = "review-grid";
  dl.append(
    makeDetailRow("Date", record.report_date),
    makeDetailRow("Site Name", formatText(record.site_name || report.site_name)),
    makeDetailRow("Work Done", makeListValue(getWorkLines(report))),
    makeDetailRow("Manpower", makeListValue(getManpowerLines(report))),
    makeDetailRow("Materials", makeListValue(getMaterialLines(report))),
    makeDetailRow("Blockers", makeListValue(getBlockerLines(report))),
    makeDetailRow("Confirmed", report.supervisor_confirmed ? "Yes" : "No")
  );

  const actions = document.createElement("div");
  actions.className = "report-actions-row";

  const pdfLink = document.createElement("a");
  pdfLink.href = `/api/reports/${record.id}/pdf`;
  pdfLink.className = "btn-action btn-primary-action";
  pdfLink.textContent = "Download PDF";

  const copyBtn = document.createElement("button");
  copyBtn.type = "button";
  copyBtn.id = "copyWhatsappBtn";
  copyBtn.className = "btn-action btn-outline-action";
  copyBtn.textContent = "Copy as WhatsApp text";

  const allLink = document.createElement("a");
  allLink.href = "/reports";
  allLink.className = "btn-action btn-outline-action";
  allLink.textContent = "All Reports";

  const feedback = document.createElement("span");
  feedback.className = "copy-feedback";
  feedback.hidden = true;

  copyBtn.addEventListener("click", async () => {
    const whatsappText = buildWhatsAppText(record);
    try {
      await copyTextToClipboard(whatsappText);
      feedback.textContent = "Copied WhatsApp text!";
      feedback.hidden = false;
    } catch {
      showError("Could not copy automatically. Please copy from report details.");
    }
  });

  actions.append(pdfLink, copyBtn, allLink);

  const footer = document.createElement("p");
  footer.className = "verification-footer";
  footer.textContent = record.verification_note || VERIFICATION_FALLBACK;

  card.append(header, dl, actions, feedback, footer);
  container.appendChild(card);
}

async function initReportsPage() {
  const match = window.location.pathname.match(/^\/reports\/(\d+)\/?$/);
  try {
    if (match) {
      const reportId = match[1];
      const res = await fetch(`/api/reports/${encodeURIComponent(reportId)}`);
      if (!res.ok) {
        throw new Error(res.status === 404 ? `Report #${reportId} not found.` : `HTTP ${res.status}`);
      }
      const record = await res.json();
      renderReportDetail(record);
    } else {
      const res = await fetch("/api/reports");
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const records = await res.json();
      renderReportsList(records);
    }
  } catch (err) {
    container.textContent = "";
    showError(err?.message || "Could not load reports.");
    const back = document.createElement("a");
    back.href = "/reports";
    back.className = "btn-action btn-outline-action";
    back.textContent = "Back to All Reports";
    container.appendChild(back);
  }
}

initReportsPage();
