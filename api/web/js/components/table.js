import { h } from "./dom.js";

/**
 * columns: [{ key, label, align?, value(row) -> sortable, render?(row) -> Node|string }]
 * sort:    { key, dir: 1 | -1 }  (owned by the caller so it survives re-renders)
 */
export function dataTable({ columns, rows, sort, onSort, onRow, rowKey, selectedKey, rowClass }) {
  const col = columns.find(c => c.key === sort?.key);
  const sorted = col ? [...rows].sort((a, b) => {
    const x = col.value(a), y = col.value(b);
    if (x == null && y == null) return 0;
    if (x == null) return 1;           // empty values always last
    if (y == null) return -1;
    return (typeof x === "string" ? x.localeCompare(y) : x - y) * sort.dir;
  }) : rows;

  return h("div", { class: "table-wrap" }, h("table", { class: "data" },
    h("thead", null, h("tr", null, columns.map(c =>
      h("th", { class: (c.align || "") + (c.key === sort?.key ? " sorted" : ""), onclick: onSort ? () => onSort(c.key) : null },
        c.label, c.key === sort?.key ? (sort.dir > 0 ? " ▲" : " ▼") : "")))),
    h("tbody", null, sorted.map(r =>
      h("tr", { class: (onRow ? "clickable " : "") + (rowKey && rowKey(r) === selectedKey ? "selected " : "") + (rowClass ? rowClass(r) : ""), onclick: onRow ? ev => onRow(r, ev) : null },
        columns.map(c => h("td", { class: c.align || "" }, c.render ? c.render(r) : c.value(r) ?? "—")))))));
}
