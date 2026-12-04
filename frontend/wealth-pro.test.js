/* Node test for wealth-pro.js — run by CI, no browser needed.
 *
 * The invoice's UPI QR: a long payee name in Hindi (three bytes a letter,
 * then percent-encoded) made the link too long for the QR, and the invoice
 * then said "add your UPI ID" to a desk that had one. The link drawn in the
 * QR is now cut to fit by shortening the payee name (then the note), and
 * the payment address and amount stay exactly as they were.
 */

const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const sandbox = { window: {}, document: {}, navigator: {}, setTimeout, console };
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(__dirname + "/wealth-pro.js", "utf8"), sandbox);
const fitUpi = sandbox.window.AltahaWealthPro.fitUpi;
assert.strictEqual(typeof fitUpi, "function", "wealth-pro.js exposes fitUpi");

const QR_MAX = 271;   // bytes in a version-10, level-L byte-mode QR
const params = (link) => Object.fromEntries(link.slice(link.indexOf("?") + 1).split("&").map((p) => {
  const i = p.indexOf("=");
  return [p.slice(0, i), decodeURIComponent(p.slice(i + 1))];
}));

// As backend/wealth_billing.py build_upi_uri writes it: a 50-letter Hindi name.
const name = "श्री गणेश वेल्थ एडवाइज़र्स प्राइवेट लिमिटेड मुंबई शाखा कार्यालय".slice(0, 50);
const long = "upi://pay?pa=rahmanwealth@icici&pn=" + encodeURIComponent(name) +
  "&cu=INR&am=15341.00&tn=" + encodeURIComponent("Invoice RW-2026-27-001");
assert.ok(long.length > QR_MAX, "the sample link is over the QR's capacity");

const fit = fitUpi(long);
assert.ok(fit && fit.length <= QR_MAX, "the long link is cut to fit: " + fit.length);
assert.ok(fit.startsWith("upi://pay?pa=rahmanwealth@icici&pn="));
const a = params(long), b = params(fit);
assert.strictEqual(b.pa, a.pa);
assert.strictEqual(b.am, a.am);
assert.strictEqual(b.cu, "INR");
assert.strictEqual(b.tn, a.tn, "the invoice note is kept while the name alone can be cut");
assert.ok(b.pn.length >= 1 && a.pn.startsWith(b.pn), "the payee name is a prefix of the original");

// A link that already fits is left alone.
const short = "upi://pay?pa=rahmanwealth@icici&pn=Rahman%20Wealth&cu=INR&am=15341.00&tn=Invoice%20RW-2026-27-001";
assert.strictEqual(fitUpi(short), short);
assert.strictEqual(fitUpi(""), "");

// When even a one-letter name and note will not fit, nothing is drawn.
assert.strictEqual(fitUpi("upi://pay?pa=" + "x".repeat(300) + "@icici&pn=A&cu=INR"), "");

console.log("wealth-pro.test.js: all passed");
