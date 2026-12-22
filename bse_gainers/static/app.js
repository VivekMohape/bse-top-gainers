"use strict";

const POLL_MS = 10_000;
const TEXT_COLUMNS = new Set(["company_name", "security_code"]);

const element = (id) => document.getElementById(id);
const price = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const clock = new Intl.DateTimeFormat("en-IN", { timeStyle: "medium", timeZone: "Asia/Kolkata" });

let data = JSON.parse(element("initial-data").textContent);
let sort = { key: "percent_change", ascending: false };

function visibleRows() {
  const query = element("filter").value.trim().toLowerCase();
  const matches = data.gainers.filter((g) =>
    [g.security_code, g.symbol, g.company_name].some((v) => v.toLowerCase().includes(query)));
  const compare = TEXT_COLUMNS.has(sort.key)
    ? (a, b) => a[sort.key].localeCompare(b[sort.key])
    : (a, b) => Number(a[sort.key]) - Number(b[sort.key]);
  return matches.sort((a, b) => (sort.ascending ? compare(a, b) : compare(b, a)));
}

function cell(text, className) {
  const td = document.createElement("td");
  td.textContent = text;
  if (className) td.className = className;
  return td;
}

function renderRow(gainer, largest) {
  const row = document.createElement("tr");
  const company = cell(gainer.company_name);
  if (gainer.company_name !== gainer.symbol) {
    const symbol = document.createElement("span");
    symbol.className = "symbol";
    symbol.textContent = gainer.symbol;
    company.append(symbol);
  }
  const gain = cell(`+${price.format(gainer.percent_change)}`, "number gain");
  gain.style.setProperty("--share", `${(100 * gainer.percent_change) / largest}%`);
  row.append(
    cell(gainer.security_code),
    company,
    cell(price.format(gainer.ltp), "number"),
    cell(gainer.change === null ? "" : `+${price.format(gainer.change)}`, "number"),
    gain,
  );
  return row;
}

function statusText() {
  if (!data.scraped_at) return data.error ? "No data yet." : "Opening the BSE page. The first load takes a few seconds.";
  const parts = [];
  if (data.as_on) parts.push(`Prices as on ${data.as_on} IST.`);
  parts.push(`Last read at ${clock.format(new Date(data.scraped_at))}.`);
  if (!data.market_open) parts.push("The market is outside regular hours.");
  return parts.join(" ");
}

function emptyText() {
  if (data.gainers.length) return "No company matches that search.";
  if (data.scraped_at) return "BSE lists no gainers at the moment.";
  return "Prices will appear here once the table is read.";
}

function render() {
  const rows = visibleRows();
  const largest = Math.max(...data.gainers.map((g) => Number(g.percent_change)), 1);
  element("rows").replaceChildren(...rows.map((g) => renderRow(g, largest)));
  element("status").textContent = statusText();
  element("refresh").disabled = data.refreshing;

  const error = element("error");
  error.hidden = !data.error;
  error.textContent = data.error && data.gainers.length
    ? `The latest refresh failed, so these are the last prices read. ${data.error}`
    : data.error ?? "";

  const empty = element("empty");
  empty.hidden = rows.length > 0;
  empty.textContent = emptyText();
}

async function poll() {
  try {
    const response = await fetch("/api/gainers");
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    data = await response.json();
  } catch {
    data = { ...data, error: "This page cannot reach its server. Check that the application is running." };
  }
  render();
}

for (const button of document.querySelectorAll("thead button")) {
  button.addEventListener("click", () => {
    const { key } = button.dataset;
    sort = { key, ascending: sort.key === key ? !sort.ascending : TEXT_COLUMNS.has(key) };
    for (const th of document.querySelectorAll("th")) th.setAttribute("aria-sort", "none");
    button.parentElement.setAttribute("aria-sort", sort.ascending ? "ascending" : "descending");
    render();
  });
}

element("filter").addEventListener("input", render);
element("refresh").addEventListener("click", async () => {
  element("refresh").disabled = true;
  await fetch("/api/refresh", { method: "POST" }).catch(() => {});
  setTimeout(poll, 1500);
});

render();
if (!data.scraped_at) setTimeout(poll, 2000);
setInterval(poll, POLL_MS);
