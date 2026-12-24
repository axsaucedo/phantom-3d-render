// The live Khronos validator over many files in one process.
// node judge.cjs <unpacked npm package> <file with one path a line>
// Prints for each file one line of JSON: its errors as [code, place], places as e3d gives them.
const fs = require("fs"), path = require("path");
const validator = require(path.resolve(process.argv[2]));

// Some broken images make it throw outside of its promise. Then it has no answer for that file, and the rest still counts.
let broke;
process.on("uncaughtException", (e) => broke(e));

(async () => {
  for (const file of fs.readFileSync(process.argv[3], "utf8").split("\n").filter(Boolean)) {
    let errors;
    try {
      const stopped = new Promise((_, reject) => (broke = reject));
      const report = await Promise.race([stopped, validator.validateBytes(new Uint8Array(fs.readFileSync(file)), {
        uri: path.basename(file), format: path.extname(file).slice(1), maxIssues: 0, writeTimestamp: false,
        externalResourceFunction: async (u) => new Uint8Array(fs.readFileSync(path.resolve(path.dirname(file), decodeURIComponent(u)))),
      })]);
      errors = report.issues.messages.filter((m) => m.severity === 0).map((m) => [m.code, m.pointer ?? `byte ${m.offset}`]);
    } catch (e) {
      errors = [["STOPPED", String(e)]];
    }
    console.log(JSON.stringify(errors));
  }
})();
