// Prüft die gebaute Demo ohne Browser: Pyodide in Node laden, Backend starten, Kernabläufe aufrufen.
//   node demo/smoke-test.mjs _site
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const site = path.resolve(process.argv[2] || "_site");
const { loadPyodide } = await import(pathToFileURL(path.join(site, "pyodide", "pyodide.mjs")).href);
const py = await loadPyodide({ indexURL: path.join(site, "pyodide") + "/" });
const zip = fs.readFileSync(path.join(site, "demo", "bundle.zip"));
py.unpackArchive(zip.buffer.slice(zip.byteOffset, zip.byteOffset + zip.byteLength), "zip", { extractDir: "/home/pyodide/bundle" });
py.runPython("import sys; sys.path[:0] = ['/home/pyodide/bundle/site-packages', '/home/pyodide/bundle/app']");
const be = py.pyimport("demo_boot");

const H = { "content-type": "application/json", "x-requested-with": "urlaubsplaner" };
function call(method, url, body) {
  const r = be.handle(method, url, JSON.stringify(body ? H : {}), body ? new TextEncoder().encode(JSON.stringify(body)) : new Uint8Array(0));
  const [status, , data] = r.toJs();
  r.destroy();
  return { status, json: () => JSON.parse(new TextDecoder().decode(data)) };
}
function expect(cond, msg) {
  if (!cond) { console.error("FEHLER: " + msg); process.exit(1); }
  console.log("OK   " + msg);
}

const boot = call("GET", "/api/bootstrap").json();
expect(boot.me.role === "teamleiter" && boot.users.length === 6, "Teamleitung angemeldet, Demo-Team vorhanden");
const types = Object.fromEntries(boot.types.map((t) => [t.name, t.id]));
const r = call("POST", "/api/entries", { user_id: boot.users[1].id, type_id: types["Schulung"], start_date: "2030-02-04", end_date: "2030-02-05" });
expect(r.status === 200, "Eintrag anlegen");
expect(call("GET", "/api/stats?year=2030").json().show_vacation === true, "Teamleitung sieht Urlaubszahlen");
be.set_role("mitarbeiter");
expect(call("GET", "/api/stats?year=2030").json().show_vacation === false, "Mitarbeiter sieht keine Urlaubszahlen");
expect(call("GET", "/api/users").status === 403, "Mitarbeiter hat keinen Zugriff auf die Benutzerverwaltung");
be.set_role("admin");
expect(call("GET", "/api/audit").json().items.some((i) => i.action === "entry_create"), "Protokoll enthält den Eintrag");
console.log("Demo-Smoke-Test bestanden.");
