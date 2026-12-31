// Builds docs/WEB_GUIDE.md from js/help-content.js, so the in-app Help window and the handover guide are the same text.
// Run from this folder:   node build_guide.mjs > ../../../docs/WEB_GUIDE.md      (adjust the output path to your repo)
import { CONTROLS, EXPORTS } from "../js/help-content.js";

const out = [];
out.push("# RiverGuard web dashboard: controls and exports", "",
  "Generated from `api/web/js/help-content.js` (edit that file, then run `node api/web/tools/build_guide.mjs > docs/WEB_GUIDE.md`). The same text is shown in the dashboard's **Help** button.", "");
out.push("## Controls", "");
for (const sec of CONTROLS) {
  out.push(`### ${sec.title}`, "", "| Control | What it does |", "|---|---|");
  for (const [k, v] of sec.items) out.push(`| ${k.replace(/\|/g, "\\|")} | ${v.replace(/\|/g, "\\|")} |`);
  out.push("");
}
out.push("## Exports", "", "CSV files open in Excel. Times are UTC; add 8 hours for Sarawak time.", "");
for (const e of EXPORTS) {
  out.push(`### ${e.name}`, "", `${e.where}. ${e.note}`, "", "| Column | Meaning |", "|---|---|");
  for (const [c, m] of e.columns) out.push(`| \`${c.replace(/\|/g, "\\|")}\` | ${m.replace(/\|/g, "\\|")} |`);
  out.push("");
  if (e.howto) out.push(`**How to read it:** ${e.howto}`, "");
}
console.log(out.join("\n"));
