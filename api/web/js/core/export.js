// Client-side downloads. The API only speaks JSON; the browser builds CSV from it.
function cell(v) {
  if (v == null) return "";
  const s = typeof v === "object" ? JSON.stringify(v) : String(v);
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

export function toCsv(rows, columns) {
  const cols = columns || [...new Set(rows.flatMap(r => Object.keys(r)))];
  const lines = [cols.map(c => cell(typeof c === "string" ? c : c.label)).join(",")];
  for (const r of rows) lines.push(cols.map(c => cell(typeof c === "string" ? r[c] : c.value(r))).join(","));
  return lines.join("\r\n");
}

export function download(filename, text, mime = "text/csv") {
  const url = URL.createObjectURL(new Blob(["\ufeff" + text], { type: mime + ";charset=utf-8" }));   // BOM so Excel reads UTF-8
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export const downloadCsv = (name, rows, columns) => download(name, toCsv(rows, columns));
export const downloadJson = (name, data) => download(name, JSON.stringify(data, null, 2), "application/json");
export const stamp = () => new Date().toISOString().slice(0, 16).replace(/[-:T]/g, "");
