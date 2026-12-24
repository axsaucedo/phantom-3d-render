// Runs the published validator over the test data and compares with the stored reports.
// node confirm.cjs <unpacked npm package> <validator checkout>
const fs = require("fs"), path = require("path"), { isDeepStrictEqual } = require("util");
const validator = require(path.resolve(process.argv[2]));
const root = path.resolve(process.argv[3]);

const reports = fs.readdirSync(path.join(root, "test"), { recursive: true }).filter((f) => f.endsWith(".report.json")).sort();
(async () => {
  let same = 0, codes = 0;
  const other = [];
  for (const r of reports) {
    const uri = path.posix.join("test", r.slice(0, -".report.json".length));
    const file = path.join(root, uri);
    const stored = JSON.parse(fs.readFileSync(path.join(root, "test", r)));
    let live;
    try {
      live = await validator.validateBytes(new Uint8Array(fs.readFileSync(file)), {
        uri, format: path.extname(file).slice(1), maxIssues: 0, writeTimestamp: false,
        externalResourceFunction: async (u) => new Uint8Array(fs.readFileSync(path.resolve(path.dirname(file), decodeURIComponent(u)))),
      });
    } catch (e) { other.push([uri, String(e)]); continue; }
    delete live.validatorVersion; delete stored.validatorVersion;
    live = JSON.parse(JSON.stringify(live));
    const key = (x) => x.issues.messages.map((m) => [m.code, m.severity, m.pointer, m.offset].join(" ")).sort();
    if (isDeepStrictEqual(live, stored)) same++;
    else if (isDeepStrictEqual(key(live), key(stored))) { codes++; other.push([uri, "same code, severity and place; other text"]); }
    else other.push([uri, "differs", key(live).filter((k) => !key(stored).includes(k)), key(stored).filter((k) => !key(live).includes(k))]);
  }
  console.log("validator", validator.version(), "files", reports.length, "identical", same, "same but for text", codes, "different", reports.length - same - codes);
  for (const o of other) console.log(JSON.stringify(o));
})();
