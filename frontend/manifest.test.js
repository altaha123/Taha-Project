/* Node test for frontend/manifest.webmanifest — run by CI, no browser needed.
 *
 * The manifest is what lets a phone add the site to its home screen as an
 * app. It is only any use if the main page links it, it parses, it opens
 * the site's root in its own window, and every icon it names is a real
 * file of the size it claims (a browser silently drops a mismatched one).
 */

const fs = require("fs");
const path = require("path");
const assert = require("assert");

const m = JSON.parse(fs.readFileSync(path.join(__dirname, "manifest.webmanifest"), "utf8"));
assert.ok(m.name && m.short_name, "the manifest has no name");
assert.equal(m.start_url, "/");
assert.equal(m.display, "standalone");
assert.ok(!("theme_color" in m) && !("background_color" in m),
  "a colour in the manifest is a raw value outside tokens.css");

let big = false;
for (const icon of m.icons) {
  const file = path.join(__dirname, icon.src.replace(/^\//, ""));
  assert.ok(fs.existsSync(file), "the manifest names a missing icon: " + icon.src);
  const png = fs.readFileSync(file);
  assert.equal(png.toString("ascii", 1, 4), "PNG", icon.src + " is not a PNG");
  const size = png.readUInt32BE(16) + "x" + png.readUInt32BE(20);
  assert.equal(size, icon.sizes, icon.src + " is " + size + ", not " + icon.sizes);
  if (png.readUInt32BE(16) >= 512) big = true;
}
assert.ok(big, "an installable site needs a 512px icon");

const html = fs.readFileSync(path.join(__dirname, "index.html"), "utf8");
assert.ok(/<link rel="manifest" href="manifest\.webmanifest" \/>/.test(html), "index.html does not link the manifest");

console.log("manifest: ok");
