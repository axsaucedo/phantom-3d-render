// The Khronos validator over many files in one process: node validate.cjs PACKAGE < list of files > one JSON line each.
const fs = require("fs"), path = require("path");
const validator = require(path.resolve(process.argv[2]));
(async () => {
  for (const file of fs.readFileSync(0, "utf8").split("\n").filter(Boolean)) {
    const report = await validator.validateBytes(new Uint8Array(fs.readFileSync(file)), {
      uri: path.basename(file), format: path.extname(file).slice(1), maxIssues: 0, writeTimestamp: false,
      externalResourceFunction: async (u) => new Uint8Array(fs.readFileSync(path.resolve(path.dirname(file), decodeURIComponent(u)))),
    }).catch((e) => ({ failed: String(e) }));
    console.log(JSON.stringify({ file, failed: report.failed, issues: report.issues && report.issues.messages }));
  }
})();
