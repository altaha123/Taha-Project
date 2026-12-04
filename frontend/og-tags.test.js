/* Node test for the link previews of the site's own pages — run by CI, no
 * browser needed.
 *
 * A link to a page with no Open Graph tags unfurls as a bare address (or as
 * whatever text a crawler scrapes first). Every page that is shared on its
 * own carries a title, a description, its address and an image, all on the
 * site's own domain, and a twitter:card so X draws it too. The home page's
 * big card is fetched through the site (vercel.json passes /og/* to the API),
 * never from the API's hosting provider.
 */

const fs = require("fs");
const path = require("path");
const assert = require("assert");

const SITE = "https://altahascreener.in";
const PAGES = ["advisors", "brief", "forum", "pro", "research-deck", "weekly",
  "glossary", "methodology", "planner", "index"];

function meta(html, attr, key) {
  const re = new RegExp("<meta " + attr + "=\"" + key.replace(/[.:]/g, "\\$&") + "\" content=\"([^\"]*)\"");
  const m = re.exec(html);
  return m ? m[1] : null;
}

for (const name of PAGES) {
  const html = fs.readFileSync(path.join(__dirname, name + ".html"), "utf8");
  for (const key of ["og:type", "og:title", "og:description", "og:image"]) {
    assert.ok(meta(html, "property", key), name + ".html has no " + key);
  }
  assert.ok(meta(html, "name", "twitter:card"), name + ".html has no twitter:card");
  const image = meta(html, "property", "og:image");
  assert.ok(image.startsWith(SITE + "/"), name + ".html shares an image from off the site: " + image);
  const tw = meta(html, "name", "twitter:image");
  if (tw) assert.ok(tw.startsWith(SITE + "/"), name + ".html gives X an image from off the site: " + tw);
  const canonical = (/<link rel="canonical" href="([^"]*)"/.exec(html) || [])[1];
  if (name !== "index") {
    assert.equal(meta(html, "property", "og:url"), canonical, name + ".html: og:url is not its canonical address");
  }
}

console.log("og tags: " + PAGES.length + " pages ok");
