"use strict";
const get = id => document.getElementById(id);
const task = get("task"), scenario = get("scenario");
for (const name of new Set(examples.map(x => x.task))) task.add(new Option(name,name));
for (const name of new Set(examples.map(x => x.case))) scenario.add(new Option(name,name));
const python = value => value === null ? "None" : typeof value === "boolean"
  ? (value ? "True" : "False") : JSON.stringify(value);
const dictionary = obj => "{\n" + Object.entries(obj).map(([k,v]) =>
  "    " + JSON.stringify(k) + ": " + python(v)).join(",\n") + "\n}";
let current;
function show() {
  current = examples.find(x => x.task === task.value && x.case === scenario.value);
  const {expected, observed, verdict, changed, unknown, unexpected} = current;
  get("verdict").textContent = verdict.toUpperCase();
  get("verdict").className = verdict;
  const issues = [...changed,...unexpected,...unknown];
  get("reason").textContent = [
    changed.length && "Changed " + changed.join(", "),
    unexpected.length && "Unexpected " + unexpected.join(", "),
    unknown.length && "Unverified " + unknown.join(", ")
  ].filter(Boolean).join(" · ") || "All required effects matched.";
  const body = document.querySelector("tbody");
  body.replaceChildren();
  for (const key of new Set([...Object.keys(expected), ...Object.keys(observed)])) {
    const row = body.insertRow();
    if (issues.includes(key)) row.className = "issue";
    for (const text of [key, expected[key], observed[key]]) {
      row.insertCell().textContent = text === undefined ? "—" : text === null ? "Unknown" : String(text);
    }
  }
  get("example").textContent = "from effectport import compare\n\nexpected = " +
    dictionary(expected) + "\nobserved = " + dictionary(observed) +
    "\nprint(compare(expected, observed).verdict)  # " + verdict;
}
function reset() { task.selectedIndex = 0; scenario.selectedIndex = 1; show(); }
task.onchange = scenario.onchange = show;
get("reset").onclick = reset;
get("export").onclick = () => {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([JSON.stringify(current,null,2)], {type:"application/json"}));
  link.download = "effectport-case.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};
reset();
