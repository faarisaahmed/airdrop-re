"""The single-page web UI served by `airdrop bridge`. Plain HTML/CSS/JS, no dependencies."""

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>AirDrop Bridge</title>
<style>
:root {
  --bg: #f4f5f7; --card: #ffffff; --text: #16181d; --muted: #6b7280; --line: #e3e5ea;
  --accent: #0a7cff; --accent-text: #ffffff; --ok: #12a150; --bad: #d93a3a; --warn: #c27c0e;
  --chip: #eef1f5; --radius: 14px;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0f1115; --card: #181b21; --text: #eceef2; --muted: #9aa1ad; --line: #2a2e37;
    --accent: #3b95ff; --chip: #232731; --ok: #34c174; --bad: #f06363; --warn: #e0a33a;
  }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text);
  font: 15px/1.45 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
main { max-width: 640px; margin: 0 auto; padding: 20px 16px 48px; }
header { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 16px; }
h1 { font-size: 22px; margin: 0; letter-spacing: -0.01em; }
.sub { color: var(--muted); font-size: 13px; }
.dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: var(--ok); margin-right: 6px; }
.dot.off { background: var(--bad); }
section { background: var(--card); border: 1px solid var(--line); border-radius: var(--radius);
  padding: 16px; margin-bottom: 14px; }
h2 { font-size: 13px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); margin: 0 0 12px; font-weight: 600; }
.row { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
button { font: inherit; border: 0; border-radius: 10px; padding: 10px 16px; cursor: pointer;
  background: var(--chip); color: var(--text); font-weight: 600; }
button.primary { background: var(--accent); color: var(--accent-text); }
button.ok { background: var(--ok); color: #fff; }
button.bad { background: transparent; color: var(--bad); border: 1px solid var(--line); }
button:disabled { opacity: .45; cursor: default; }
.devices { display: flex; flex-wrap: wrap; gap: 8px; margin: 4px 0 2px; }
.device { padding: 9px 14px; border-radius: 999px; border: 1.5px solid var(--line); background: var(--chip); font-weight: 600; }
.device[aria-pressed="true"] { border-color: var(--accent); background: color-mix(in srgb, var(--accent) 14%, var(--card)); }
.empty { color: var(--muted); font-size: 14px; }
.drop { margin-top: 14px; border: 1.5px dashed var(--line); border-radius: 12px; padding: 18px; text-align: center;
  color: var(--muted); cursor: pointer; }
.drop.over { border-color: var(--accent); color: var(--accent); }
.picked { margin: 8px 0 0; padding: 0; list-style: none; font-size: 14px; }
.picked li { display: flex; justify-content: space-between; gap: 8px; padding: 4px 0; }
.picked li span:first-child { overflow-wrap: anywhere; }
input[type=url] { width: 100%; font: inherit; padding: 10px 12px; border-radius: 10px; border: 1px solid var(--line);
  background: var(--bg); color: var(--text); margin-top: 10px; }
.actions { display: flex; justify-content: flex-end; margin-top: 12px; }
.item { padding: 10px 0; border-top: 1px solid var(--line); }
.item:first-of-type { border-top: 0; padding-top: 0; }
.what { font-weight: 600; overflow-wrap: anywhere; }
.meta { color: var(--muted); font-size: 13px; }
.bar { height: 6px; border-radius: 3px; background: var(--chip); overflow: hidden; margin-top: 6px; }
.bar > div { height: 100%; background: var(--accent); width: 0; transition: width .2s; }
.status-done { color: var(--ok); } .status-failed, .status-declined, .status-expired { color: var(--bad); }
.status-asking, .status-pending { color: var(--warn); }
.prompt { display: flex; gap: 12px; align-items: center; }
.prompt img { width: 64px; height: 64px; object-fit: cover; border-radius: 10px; background: var(--chip); flex: none; }
.prompt .btns { display: flex; gap: 8px; margin-top: 8px; }
#incoming-section { border-color: var(--warn); }
a { color: var(--accent); overflow-wrap: anywhere; }
.row > a { flex: none; white-space: nowrap; font-weight: 600; }
.row > div { min-width: 0; }
.err { color: var(--bad); font-size: 14px; margin-top: 8px; }
.pickrow { text-align: right; font-size: 13px; margin-top: 6px; }
section .row h2 { margin: 0 0 12px; }
#all { font-size: 13px; font-weight: 600; margin-bottom: 12px; }
footer { color: var(--muted); font-size: 12px; text-align: center; margin-top: 24px; }
</style>
</head>
<body>
<main>
  <header>
    <div>
      <h1>AirDrop Bridge</h1>
      <div class="sub"><span id="conn" class="dot off"></span><span id="conn-text">connecting…</span></div>
    </div>
    <button id="scan">Scan</button>
  </header>

  <section id="incoming-section" hidden>
    <h2>Incoming</h2>
    <div id="incoming"></div>
  </section>

  <section>
    <h2>Send to a nearby Apple device</h2>
    <div id="devices" class="devices"></div>
    <div id="drop" class="drop" tabindex="0">Tap to choose files, or drop them here</div>
    <div class="pickrow"><a href="#" id="pick-folder">Choose a folder instead</a></div>
    <input id="file" type="file" multiple hidden>
    <input id="folder" type="file" webkitdirectory hidden>
    <ul id="picked" class="picked"></ul>
    <input id="link" type="url" placeholder="…or paste a link (https://…)" autocomplete="off">
    <div id="send-err" class="err" hidden></div>
    <div class="actions"><button id="send" class="primary" disabled>Send</button></div>
  </section>

  <section>
    <h2>Activity</h2>
    <div id="jobs"><div class="empty">Nothing sent yet.</div></div>
  </section>

  <section>
    <div class="row"><h2>Received</h2><a id="all" href="#" hidden>Download all (.zip)</a></div>
    <div id="received"><div class="empty">Nothing yet. On an iPhone, share something and pick <b id="rx-name">this bridge</b>.</div></div>
  </section>

  <footer>airdrop-re · an independent, open-source AirDrop implementation</footer>
</main>
<script>
"use strict";
const $ = (id) => document.getElementById(id);
const hashKey = new URLSearchParams(location.hash.slice(1)).get("k");
let KEY = hashKey || "";
try { if (hashKey) localStorage.setItem("bridge-key", hashKey); else KEY = localStorage.getItem("bridge-key") || ""; } catch (e) {}

let state = null, selected = null, picked = [], sending = false;

function api(path, opts = {}) {
  opts.headers = Object.assign({ "X-Key": KEY }, opts.headers || {});
  return fetch(path, opts).then(async (r) => {
    const body = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(body.error || ("HTTP " + r.status));
    return body;
  });
}

function el(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v; else if (k === "text") n.textContent = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v); else n.setAttribute(k, v);
  }
  for (const k of kids) if (k != null) n.append(k);
  return n;
}

function size(n) {
  if (n < 1024) return n + " B";
  const u = ["KB", "MB", "GB"]; let i = -1;
  do { n /= 1024; i++; } while (n >= 1024 && i < u.length - 1);
  return n.toFixed(n < 10 ? 1 : 0) + " " + u[i];
}
function ago(t) {
  const s = Math.max(0, Date.now() / 1000 - t);
  return s < 60 ? "just now" : s < 3600 ? Math.round(s / 60) + " min ago" : new Date(t * 1000).toLocaleTimeString();
}
const LABEL = { asking: "Waiting for Accept…", uploading: "Sending", done: "Delivered", declined: "Declined",
  failed: "Failed", pending: "Waiting for you", accepted: "Accepted", expired: "Timed out" };

function render() {
  if (!state) return;
  $("rx-name").textContent = state.name;
  $("scan").disabled = state.scanning;
  $("scan").textContent = state.scanning ? "Scanning…" : "Scan";

  const dv = $("devices"); dv.replaceChildren();
  if (!state.devices.some((d) => d.id === selected)) selected = state.devices.length === 1 ? state.devices[0].id : null;
  for (const d of state.devices) {
    dv.append(el("button", { class: "device", "aria-pressed": String(d.id === selected), text: d.name,
      onclick: () => { selected = d.id; render(); } }));
  }
  if (!state.devices.length) {
    dv.append(el("div", { class: "empty", text: state.scanning ? "Looking for nearby devices…" :
      "No devices found. Unlock the iPhone, set AirDrop to Everyone for 10 Minutes, then tap Scan." }));
  }

  const pending = state.incoming.filter((r) => r.status === "pending");
  $("incoming-section").hidden = !pending.length;
  const inc = $("incoming"); inc.replaceChildren();
  for (const r of pending) {
    const left = Math.max(0, Math.round(r.expires - Date.now() / 1000));
    const what = [...r.files, ...r.links].join(", ") || "something";
    inc.append(el("div", { class: "item prompt" },
      r.thumb ? el("img", { src: "/thumb/" + r.id + "?k=" + encodeURIComponent(KEY), alt: "" }) : null,
      el("div", {},
        el("div", { class: "what", text: r.sender + " wants to send " + what }),
        el("div", { class: "meta countdown", "data-expires": String(r.expires), text: left + " s left" }),
        el("div", { class: "btns" },
          el("button", { class: "ok", text: "Accept", onclick: () => answer(r.id, true) }),
          el("button", { class: "bad", text: "Decline", onclick: () => answer(r.id, false) })))));
  }

  const jobs = $("jobs"); jobs.replaceChildren();
  if (!state.jobs.length) jobs.append(el("div", { class: "empty", text: "Nothing sent yet." }));
  for (const j of [...state.jobs].reverse()) {
    const pct = j.total ? Math.min(100, 100 * j.sent / j.total) : (j.status === "done" ? 100 : 0);
    jobs.append(el("div", { class: "item" },
      el("div", { class: "what", text: j.what }),
      el("div", { class: "meta" }, "to " + j.to + " · ",
        el("span", { class: "status-" + j.status, text: LABEL[j.status] || j.status }),
        j.status === "uploading" && j.total ? " " + size(j.sent) + " of " + size(j.total) : "",
        j.detail ? " · " + j.detail : ""),
      j.status === "uploading" ? el("div", { class: "bar" }, el("div", { style: "width:" + pct + "%" })) : null));
  }

  const files = state.received.filter((r) => r.kind === "file");
  $("all").hidden = files.length < 2;
  $("all").href = "/files/all.zip?k=" + encodeURIComponent(KEY);
  const rc = $("received");
  if (state.received.length) {
    rc.replaceChildren();
    for (const r of [...state.received].reverse()) {
      const from = (r.from ? "from " + r.from + " · " : "") + ago(r.t);
      if (r.kind === "file") {
        rc.append(el("div", { class: "item row" },
          el("div", {}, el("div", { class: "what", text: r.name }), el("div", { class: "meta", text: size(r.size) + " · " + from })),
          el("a", { href: "/files/" + r.id + "?k=" + encodeURIComponent(KEY), download: r.name.split("/").pop(), text: "Download" })));
      } else {
        const safe = /^https?:\/\//i.test(r.url);
        rc.append(el("div", { class: "item" },
          safe ? el("a", { href: r.url, target: "_blank", rel: "noopener noreferrer", text: r.url }) : el("div", { text: r.url }),
          el("div", { class: "meta", text: "link · " + from })));
      }
    }
  }

  const pk = $("picked"); pk.replaceChildren();
  picked.forEach((f, i) => pk.append(el("li", {}, el("span", { text: f.rel }),
    el("span", { class: "meta" }, size(f.size) + " ", el("a", { href: "#", text: "remove",
      onclick: (e) => { e.preventDefault(); picked.splice(i, 1); render(); } })))));
  $("send").disabled = sending || !selected || (!picked.length && !$("link").value.trim());
  $("send").textContent = sending ? "Sending…" : "Send";
}

function setConn(ok, text) {
  $("conn").className = "dot" + (ok ? "" : " off");
  $("conn-text").textContent = text;
}

async function poll() {
  let since = -1;
  for (;;) {
    try {
      state = await api("/api/state?since=" + since);
      since = state.version;
      setConn(true, "connected to " + state.name);
      render();
    } catch (e) {
      setConn(false, e.message.includes("key") ? "This link is missing its key. Open the URL printed in the terminal." : "reconnecting…");
      await new Promise((r) => setTimeout(r, 2000));
    }
  }
}

function stage(file, batch, onProgress) {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open("POST", "/api/stage" + (batch ? "?batch=" + encodeURIComponent(batch) : ""));
    x.setRequestHeader("X-Key", KEY);
    x.setRequestHeader("X-Filename", encodeURIComponent(file.rel || file.name));
    x.upload.onprogress = (e) => onProgress(e.loaded);
    x.onload = () => {
      let b = {}; try { b = JSON.parse(x.responseText); } catch (e) {}
      x.status === 200 ? resolve(b.batch) : reject(new Error(b.error || "upload failed"));
    };
    x.onerror = () => reject(new Error("upload to the bridge failed"));
    x.send(file);
  });
}

async function send() {
  const err = $("send-err"); err.hidden = true;
  const link = $("link").value.trim();
  if (link && !/^https?:\/\//i.test(link)) { err.textContent = "Links must start with http:// or https://"; err.hidden = false; return; }
  sending = true; render();
  try {
    let batch = "";
    const total = picked.reduce((a, f) => a + f.size, 0); let done = 0;
    for (const f of picked) {
      batch = await stage(f, batch, (n) => { $("send").textContent = "Uploading " + Math.round(100 * (done + n) / Math.max(total, 1)) + "%"; });
      done += f.size;
    }
    await api("/api/send", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ to: selected, batch, links: link && !batch ? [link] : [] }) });
    if (link && batch) {
      await api("/api/send", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ to: selected, links: [link] }) });
    }
    picked = []; $("link").value = "";
  } catch (e) {
    err.textContent = e.message; err.hidden = false;
  } finally {
    sending = false; render();
  }
}

function answer(id, accept) {
  api("/api/answer", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id, accept }) })
    .catch((e) => alert(e.message));
}

function addFiles(list) {
  for (const f of list) { f.rel = f.webkitRelativePath || f.name; picked.push(f); }
  render();
}
$("drop").onclick = () => $("file").click();
$("drop").onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") $("file").click(); };
$("file").onchange = (e) => { addFiles(e.target.files); e.target.value = ""; };
$("folder").onchange = (e) => { addFiles(e.target.files); e.target.value = ""; };
$("pick-folder").onclick = (e) => { e.preventDefault(); $("folder").click(); };
$("drop").ondragover = (e) => { e.preventDefault(); $("drop").classList.add("over"); };
$("drop").ondragleave = () => $("drop").classList.remove("over");
$("drop").ondrop = (e) => { e.preventDefault(); $("drop").classList.remove("over"); addFiles(e.dataTransfer.files); };
$("link").oninput = render;
$("send").onclick = send;
$("scan").onclick = () => api("/api/scan", { method: "POST" }).catch(() => {});
setInterval(() => {  // countdowns, without rebuilding the page
  for (const n of document.querySelectorAll(".countdown"))
    n.textContent = Math.max(0, Math.round(Number(n.dataset.expires) - Date.now() / 1000)) + " s left";
}, 1000);
poll();
</script>
</body>
</html>
"""
