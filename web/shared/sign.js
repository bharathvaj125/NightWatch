// On-device signing of reports: ECDSA P-256 / SHA-256 through WebCrypto.
// The payload must match nightproof/ledger/originality.py canonical_payload().
const KEY = "nightproof_key_v1";

async function keypair() {
  const saved = localStorage.getItem(KEY);
  if (saved) {
    const { priv, pub } = JSON.parse(saved);
    const privateKey = await crypto.subtle.importKey("jwk", priv, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
    return { privateKey, pub };
  }
  const kp = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
  const priv = await crypto.subtle.exportKey("jwk", kp.privateKey);
  const pubFull = await crypto.subtle.exportKey("jwk", kp.publicKey);
  const pub = { kty: "EC", crv: "P-256", x: pubFull.x, y: pubFull.y };
  localStorage.setItem(KEY, JSON.stringify({ priv, pub }));
  return { privateKey: kp.privateKey, pub };
}

const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
const b64 = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf)));

export async function reporterId() {
  const { pub } = await keypair();
  const h = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(JSON.stringify({ x: pub.x, y: pub.y })));
  return hex(h).slice(0, 16);
}

export async function signReport(blob, meta) {
  const { privateKey, pub } = await keypair();
  const sha = hex(await crypto.subtle.digest("SHA-256", await blob.arrayBuffer()));
  const payload = [sha, Number(meta.lat).toFixed(6), Number(meta.lon).toFixed(6), String(Math.trunc(meta.capture_ts)), meta.kind || ""].join("|");
  const sig = await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, privateKey, new TextEncoder().encode(payload));
  return { ...meta, public_key: pub, signature: b64(sig) };
}
