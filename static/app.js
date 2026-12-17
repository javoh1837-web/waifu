const $ = (sel) => document.querySelector(sel);
const log = $("#log");
const input = $("#input");
const sendBtn = $("#sendBtn");

let characters = [];
let current = null;

async function api(url, options) {
  const res = await fetch(url, options);
  if (!res.ok) throw new Error(`Request failed (${res.status})`);
  return res.status === 204 ? null : res.json();
}

function formatTime(iso) {
  return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function addMessage(sender, text, iso) {
  const li = document.createElement("li");
  li.className = `msg ${sender}`;
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.textContent = text; // textContent keeps user input from being parsed as HTML
  li.append(bubble);
  if (iso) {
    const time = document.createElement("time");
    time.dateTime = iso;
    time.textContent = formatTime(iso);
    li.append(time);
  }
  log.append(li);
  log.scrollTop = log.scrollHeight;
  return li;
}

function showTyping() {
  const li = document.createElement("li");
  li.className = "msg bot typing";
  li.innerHTML = '<div class="bubble"><i></i><i></i><i></i></div>';
  log.append(li);
  log.scrollTop = log.scrollHeight;
  return li;
}

function renderRoster() {
  const roster = $("#roster");
  roster.replaceChildren();
  for (const c of characters) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "char";
    btn.style.setProperty("--c", c.color);
    btn.setAttribute("aria-current", String(current && current.id === c.id));
    btn.innerHTML = '<span class="glyph"></span><span><span class="name"></span><span class="tag"></span></span>';
    btn.querySelector(".glyph").textContent = c.glyph;
    btn.querySelector(".name").textContent = c.name;
    btn.querySelector(".tag").textContent = c.tagline;
    btn.addEventListener("click", () => selectCharacter(c.id));
    roster.append(btn);
  }
}

async function selectCharacter(id) {
  current = characters.find((c) => c.id === id);
  document.documentElement.style.setProperty("--accent", current.color);
  $("#headGlyph").textContent = current.glyph;
  $("#headName").textContent = current.name;
  $("#headTag").textContent = current.tagline;
  try { localStorage.setItem("kotoba:last", id); } catch (_) { /* storage can be blocked */ }
  renderRoster();

  log.replaceChildren();
  const history = await api(`/api/history/${id}`);
  for (const m of history) addMessage(m.sender, m.text, m.created_at);
  input.focus();
}

$("#composer").addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = input.value.trim();
  if (!text || !current) return;

  const charId = current.id;
  input.value = "";
  sendBtn.disabled = true;
  addMessage("user", text, new Date().toISOString());
  const typing = showTyping();

  try {
    const [reply] = await Promise.all([
      api(`/api/chat/${charId}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text }),
      }),
      new Promise((r) => setTimeout(r, 500 + Math.random() * 700)), // a short, natural pause
    ]);
    typing.remove();
    if (current.id === charId) addMessage("bot", reply.text, reply.created_at);
  } catch (err) {
    typing.remove();
    addMessage("bot", "Connection lost. Check that the server is running and try again.");
  } finally {
    sendBtn.disabled = false;
    input.focus();
  }
});

$("#clearBtn").addEventListener("click", async () => {
  if (!current || !confirm(`Delete your chat history with ${current.name}?`)) return;
  await api(`/api/history/${current.id}`, { method: "DELETE" });
  selectCharacter(current.id);
});

(async function init() {
  characters = await api("/api/characters");
  let last = null;
  try { last = localStorage.getItem("kotoba:last"); } catch (_) {}
  const start = characters.find((c) => c.id === last) || characters[0];
  if (start) selectCharacter(start.id);
})();
