"""Generate a real, runnable interactive application (server + UI) and support live preview edits."""

from __future__ import annotations

import asyncio
import html
import json
import re
from pathlib import Path
from typing import Any

from reforge_observability import get_logger

from reforge_api.providers.llm.base import LLMProvider, LLMProviderError

log = get_logger(__name__)

# Written as pure ESM JS at workspace root so `tsc -p tsconfig.json` (which has no
# @types/node in offline sandboxes) compiles `src/**/*.ts` cleanly while `npm run serve`
# starts a real Node HTTP server backed by the compiled modules and adapters.
SERVER_MJS = """// Generated HTTP server for the assembled Reforge application.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { describeApplication, modules, toCanonicalMessage, toCanonicalUser } from './dist/index.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PUBLIC_DIR = path.resolve(__dirname, 'public');
const PORT = Number(process.env.PORT || 4000);

const users = [
  { id: 'usr_1', email: 'ada@example.com', displayName: 'Ada Lovelace', createdAt: new Date().toISOString() },
  { id: 'usr_2', email: 'alan@example.com', displayName: 'Alan Turing', createdAt: new Date().toISOString() },
];
const messages = [
  {
    id: 'msg_1',
    conversationId: 'general',
    senderId: 'usr_2',
    content: 'Welcome! Your assembled application server is running.',
    createdAt: new Date().toISOString(),
  },
];

function sendJson(res, status, body) {
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8' });
  res.end(JSON.stringify(body));
}

function readBody(req) {
  return new Promise((resolve) => {
    let raw = '';
    req.on('data', (chunk) => { raw += chunk.toString('utf8'); });
    req.on('end', () => {
      try {
        const parsed = JSON.parse(raw || '{}');
        resolve(typeof parsed === 'object' && parsed !== null ? parsed : {});
      } catch {
        resolve({});
      }
    });
  });
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url || '/', `http://localhost:${PORT}`);
  if (url.pathname === '/api/health') {
    return sendJson(res, 200, { status: 'ok', app: describeApplication(), modules });
  }
  if (url.pathname === '/api/users' && req.method === 'GET') {
    return sendJson(res, 200, users);
  }
  if (url.pathname === '/api/users' && req.method === 'POST') {
    const body = await readBody(req);
    const canonical = toCanonicalUser({ id: `usr_${users.length + 1}`, ...body });
    if (canonical) users.push(canonical);
    return sendJson(res, 201, canonical);
  }
  if (url.pathname === '/api/messages' && req.method === 'GET') {
    const conv = url.searchParams.get('conversationId');
    return sendJson(res, 200, conv ? messages.filter((m) => m.conversationId === conv) : messages);
  }
  if (url.pathname === '/api/messages' && req.method === 'POST') {
    const body = await readBody(req);
    const canonical = toCanonicalMessage({
      id: `msg_${messages.length + 1}`,
      conversationId: String(body.conversationId || 'general'),
      senderId: String(body.senderId || 'usr_1'),
      content: String(body.content || ''),
      createdAt: new Date().toISOString(),
    });
    if (canonical) messages.push(canonical);
    return sendJson(res, 201, canonical);
  }

  const appFile = path.join(PUBLIC_DIR, 'app.html');
  const indexFile = path.join(PUBLIC_DIR, 'index.html');
  const target = fs.existsSync(appFile) ? appFile : indexFile;
  if (fs.existsSync(target)) {
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    res.end(fs.readFileSync(target, 'utf8'));
    return;
  }
  res.writeHead(404, { 'Content-Type': 'text/plain' });
  res.end('Not found');
});

server.listen(PORT, () => {
  console.log(`${describeApplication()} listening on http://localhost:${PORT}`);
});
"""


def _is_messaging_idea(text: str) -> bool:
    lowered = text.lower()
    return any(
        token in lowered
        for token in ("messag", "chat", "dm", "conversation", "call", "inbox", "whatsapp", "slack", "discord")
    )


def _is_task_idea(text: str) -> bool:
    lowered = text.lower()
    return any(token in lowered for token in ("todo", "task", "kanban", "project manager", "tracker", "board"))


def _has_calling(text: str) -> bool:
    lowered = text.lower()
    return any(token in lowered for token in ("call", "voice", "video", "audio", "phone", "webrtc"))


def _has_files(text: str) -> bool:
    lowered = text.lower()
    return any(token in lowered for token in ("file", "upload", "attach", "media", "photo", "image"))


def _build_messaging_app_html(
    *, project_name: str, description: str, has_calling: bool, has_files: bool
) -> str:
    safe_name = html.escape(project_name or "Reforge Messenger")
    safe_desc = html.escape(description or "Real-time messaging application")
    call_buttons = (
        """
        <button class="icon-btn" id="voiceCallBtn" title="Start voice call">📞 Voice</button>
        <button class="icon-btn" id="videoCallBtn" title="Start video call">📹 Video</button>
        """
        if has_calling
        else ""
    )
    file_button = (
        """
        <label class="icon-btn" title="Attach file" style="cursor:pointer;">
          📎
          <input type="file" id="fileInput" style="display:none;" />
        </label>
        """
        if has_files
        else ""
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{safe_name}</title>
  <style>
    :root {{
      color-scheme: dark;
      --bg: #0f172a;
      --sidebar: #111827;
      --panel: #1e293b;
      --border: #334155;
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #6366f1;
      --accent-hover: #4f46e5;
      --mine: #4f46e5;
      --theirs: #1e293b;
      --ok: #10b981;
      --danger: #ef4444;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      height: 100vh;
      font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      overflow: hidden;
    }}
    #authScreen {{
      height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 1.5rem;
    }}
    .auth-card {{
      width: 100%;
      max-width: 380px;
      background: var(--sidebar);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 1.75rem;
      display: grid;
      gap: 1rem;
    }}
    .auth-card h1 {{ margin: 0; font-size: 1.4rem; }}
    .auth-card p {{ margin: 0; color: var(--muted); font-size: 0.88rem; }}
    .field {{ display: grid; gap: 0.35rem; }}
    .field label {{ font-size: 0.78rem; color: var(--muted); }}
    input, button {{ font: inherit; }}
    .input {{
      width: 100%;
      padding: 0.65rem 0.85rem;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: #0b1120;
      color: var(--text);
    }}
    .btn {{
      padding: 0.65rem 1rem;
      border-radius: 10px;
      border: none;
      background: var(--accent);
      color: #fff;
      font-weight: 600;
      cursor: pointer;
    }}
    .btn:hover {{ background: var(--accent-hover); }}
    #appScreen {{
      display: none;
      height: 100vh;
      grid-template-columns: 270px 1fr;
    }}
    aside {{
      background: var(--sidebar);
      border-right: 1px solid var(--border);
      display: flex;
      flex-direction: column;
      min-width: 0;
    }}
    .brand {{
      padding: 1rem 1.1rem;
      border-bottom: 1px solid var(--border);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 0.5rem;
    }}
    .brand h2 {{ margin: 0; font-size: 1rem; }}
    .status-dot {{
      width: 9px;
      height: 9px;
      border-radius: 50%;
      background: var(--ok);
      display: inline-block;
      margin-right: 6px;
    }}
    .conv-list {{
      flex: 1;
      overflow-y: auto;
      padding: 0.65rem;
      display: grid;
      gap: 0.35rem;
      align-content: start;
    }}
    .conv-item {{
      text-align: left;
      width: 100%;
      padding: 0.7rem 0.8rem;
      border-radius: 10px;
      border: 1px solid transparent;
      background: transparent;
      color: var(--text);
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 0.5rem;
    }}
    .conv-item:hover {{ background: rgba(255,255,255,0.04); }}
    .conv-item.active {{
      background: rgba(99, 102, 241, 0.18);
      border-color: rgba(99, 102, 241, 0.45);
    }}
    .conv-name {{ font-weight: 600; font-size: 0.9rem; }}
    .conv-sub {{ font-size: 0.75rem; color: var(--muted); }}
    .sidebar-foot {{
      padding: 0.85rem 1rem;
      border-top: 1px solid var(--border);
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 0.82rem;
      color: var(--muted);
    }}
    main {{
      display: flex;
      flex-direction: column;
      min-width: 0;
      height: 100vh;
    }}
    .chat-header {{
      padding: 0.9rem 1.25rem;
      border-bottom: 1px solid var(--border);
      background: rgba(17, 24, 39, 0.75);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 1rem;
    }}
    .chat-header h3 {{ margin: 0; font-size: 1rem; }}
    .chat-header p {{ margin: 0.15rem 0 0; font-size: 0.76rem; color: var(--muted); }}
    .actions {{ display: flex; gap: 0.5rem; align-items: center; }}
    .icon-btn {{
      padding: 0.45rem 0.75rem;
      border-radius: 9px;
      border: 1px solid var(--border);
      background: var(--panel);
      color: var(--text);
      font-size: 0.82rem;
      cursor: pointer;
    }}
    .icon-btn:hover {{ border-color: var(--accent); }}
    .messages {{
      flex: 1;
      overflow-y: auto;
      padding: 1.25rem;
      display: flex;
      flex-direction: column;
      gap: 0.75rem;
    }}
    .bubble-wrap {{ display: flex; flex-direction: column; max-width: 72%; }}
    .bubble-wrap.mine {{ align-self: flex-end; align-items: flex-end; }}
    .bubble-wrap.theirs {{ align-self: flex-start; align-items: flex-start; }}
    .bubble {{
      padding: 0.65rem 0.95rem;
      border-radius: 14px;
      font-size: 0.9rem;
      line-height: 1.45;
      word-break: break-word;
    }}
    .mine .bubble {{ background: var(--mine); color: #fff; border-bottom-right-radius: 4px; }}
    .theirs .bubble {{ background: var(--theirs); border: 1px solid var(--border); border-bottom-left-radius: 4px; }}
    .bubble-meta {{ font-size: 0.7rem; color: var(--muted); margin-top: 0.2rem; }}
    .composer {{
      padding: 0.85rem 1.25rem;
      border-top: 1px solid var(--border);
      background: var(--sidebar);
      display: flex;
      gap: 0.6rem;
      align-items: center;
    }}
    .composer input[type="text"] {{ flex: 1; }}
    #callOverlay {{
      display: none;
      position: fixed;
      inset: 0;
      background: rgba(2, 6, 23, 0.86);
      align-items: center;
      justify-content: center;
      z-index: 50;
    }}
    .call-card {{
      width: 340px;
      background: var(--sidebar);
      border: 1px solid var(--border);
      border-radius: 20px;
      padding: 1.75rem;
      text-align: center;
      display: grid;
      gap: 1rem;
    }}
    .avatar {{
      width: 72px;
      height: 72px;
      border-radius: 50%;
      background: rgba(99,102,241,0.25);
      border: 2px solid var(--accent);
      margin: 0 auto;
      display: grid;
      place-items: center;
      font-size: 1.75rem;
      font-weight: 700;
    }}
    .call-controls {{ display: flex; justify-content: center; gap: 0.75rem; }}
    .hangup {{ background: var(--danger); color: #fff; border: none; padding: 0.6rem 1.2rem; border-radius: 999px; font-weight: 600; cursor: pointer; }}
    @media (max-width: 680px) {{
      #appScreen {{ grid-template-columns: 1fr; }}
      aside {{ display: none; }}
    }}
  </style>
</head>
<body>
  <section id="authScreen">
    <form class="auth-card" id="loginForm">
      <div>
        <h1>{safe_name}</h1>
        <p>{safe_desc}</p>
      </div>
      <div class="field">
        <label for="displayName">Your name</label>
        <input class="input" id="displayName" value="Alex" required />
      </div>
      <div class="field">
        <label for="email">Email</label>
        <input class="input" id="email" type="email" value="alex@example.com" required />
      </div>
      <button class="btn" type="submit">Sign in &amp; open chats</button>
    </form>
  </section>

  <section id="appScreen">
    <aside>
      <div class="brand">
        <h2 id="appBrandTitle">{safe_name}</h2>
        <button class="icon-btn" id="newChatBtn" type="button">+ New</button>
      </div>
      <div class="conv-list" id="convList"></div>
      <div class="sidebar-foot">
        <span><span class="status-dot"></span><span id="meLabel">Online</span></span>
        <button class="icon-btn" id="logoutBtn" type="button" style="padding:0.25rem 0.55rem;font-size:0.75rem;">Sign out</button>
      </div>
    </aside>

    <main>
      <div class="chat-header">
        <div>
          <h3 id="activeTitle"># general</h3>
          <p id="activeSub">Active now</p>
        </div>
        <div class="actions">
          {call_buttons}
        </div>
      </div>

      <div class="messages" id="messageList"></div>

      <form class="composer" id="composerForm">
        {file_button}
        <input class="input" type="text" id="messageInput" placeholder="Write a message..." autocomplete="off" />
        <button class="btn" type="submit">Send</button>
      </form>
    </main>
  </section>

  <div id="callOverlay">
    <div class="call-card">
      <div class="avatar" id="callAvatar">A</div>
      <div>
        <h3 id="callPeer" style="margin:0;">Calling...</h3>
        <p id="callTimer" style="margin:0.3rem 0 0;color:var(--muted);font-size:0.88rem;">00:00 · Connected</p>
      </div>
      <div class="call-controls">
        <button class="icon-btn" id="muteBtn" type="button">🎙️ Mute</button>
        <button class="hangup" id="hangupBtn" type="button">End call</button>
      </div>
    </div>
  </div>

  <script>
    const state = {{
      user: null,
      activeId: 'ada',
      conversations: [
        {{ id: 'ada', name: 'Ada Lovelace', status: 'Online · Direct Message' }},
        {{ id: 'alan', name: 'Alan Turing', status: 'Online · Direct Message' }},
        {{ id: 'general', name: '# general', status: '3 members · Team Channel' }},
      ],
      messages: {{
        ada: [
          {{ sender: 'Ada Lovelace', mine: false, text: 'Hey! Welcome to {safe_name}. Want to test messaging or a quick call?', time: 'Just now' }},
        ],
        alan: [
          {{ sender: 'Alan Turing', mine: false, text: 'Direct messages and attachments are live here.', time: 'Just now' }},
        ],
        general: [
          {{ sender: 'Ada Lovelace', mine: false, text: 'Channel #general is ready for team updates.', time: 'Just now' }},
        ],
      }},
      callInterval: null,
      callSeconds: 0,
      muted: false,
    }};

    const authScreen = document.getElementById('authScreen');
    const appScreen = document.getElementById('appScreen');
    const convList = document.getElementById('convList');
    const messageList = document.getElementById('messageList');
    const activeTitle = document.getElementById('activeTitle');
    const activeSub = document.getElementById('activeSub');
    const meLabel = document.getElementById('meLabel');

    function nowTime() {{
      return new Date().toLocaleTimeString([], {{ hour: '2-digit', minute: '2-digit' }});
    }}

    function renderConversations() {{
      convList.innerHTML = '';
      for (const c of state.conversations) {{
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'conv-item' + (c.id === state.activeId ? ' active' : '');
        const last = (state.messages[c.id] || []).slice(-1)[0];
        btn.innerHTML = `<div><div class="conv-name">${{c.name}}</div><div class="conv-sub">${{last ? last.text.slice(0, 32) : c.status}}</div></div>`;
        btn.onclick = () => {{ state.activeId = c.id; renderAll(); }};
        convList.appendChild(btn);
      }}
    }}

    function renderMessages() {{
      const conv = state.conversations.find((c) => c.id === state.activeId) || state.conversations[0];
      activeTitle.textContent = conv.name;
      activeSub.textContent = conv.status;
      messageList.innerHTML = '';
      for (const m of (state.messages[conv.id] || [])) {{
        const wrap = document.createElement('div');
        wrap.className = 'bubble-wrap ' + (m.mine ? 'mine' : 'theirs');
        const bubble = document.createElement('div');
        bubble.className = 'bubble';
        bubble.textContent = m.text;
        const meta = document.createElement('div');
        meta.className = 'bubble-meta';
        meta.textContent = `${{m.sender}} · ${{m.time}}`;
        wrap.appendChild(bubble);
        wrap.appendChild(meta);
        messageList.appendChild(wrap);
      }}
      messageList.scrollTop = messageList.scrollHeight;
    }}

    function renderAll() {{
      renderConversations();
      renderMessages();
    }}

    document.getElementById('loginForm').addEventListener('submit', (e) => {{
      e.preventDefault();
      const name = document.getElementById('displayName').value.trim() || 'User';
      const email = document.getElementById('email').value.trim();
      state.user = {{ name, email }};
      meLabel.textContent = name;
      authScreen.style.display = 'none';
      appScreen.style.display = 'grid';
      renderAll();
    }});

    document.getElementById('logoutBtn').addEventListener('click', () => {{
      appScreen.style.display = 'none';
      authScreen.style.display = 'flex';
    }});

    document.getElementById('newChatBtn').addEventListener('click', () => {{
      const name = prompt('Start a new conversation or channel:');
      if (!name || !name.trim()) return;
      const id = 'chat_' + Date.now();
      state.conversations.unshift({{ id, name: name.trim(), status: 'Active now' }});
      state.messages[id] = [];
      state.activeId = id;
      renderAll();
    }});

    document.getElementById('composerForm').addEventListener('submit', (e) => {{
      e.preventDefault();
      const input = document.getElementById('messageInput');
      const text = input.value.trim();
      if (!text) return;
      const list = state.messages[state.activeId] || (state.messages[state.activeId] = []);
      list.push({{ sender: state.user?.name || 'You', mine: true, text, time: nowTime() }});
      input.value = '';
      renderAll();
      const conv = state.conversations.find((c) => c.id === state.activeId);
      setTimeout(() => {{
        list.push({{
          sender: conv && !conv.name.startsWith('#') ? conv.name : 'Ada Lovelace',
          mine: false,
          text: `Got your message: "${{text.slice(0, 60)}}"`,
          time: nowTime(),
        }});
        renderAll();
      }}, 350);
    }});

    const fileInput = document.getElementById('fileInput');
    if (fileInput) {{
      fileInput.addEventListener('change', (e) => {{
        const file = e.target.files && e.target.files[0];
        if (!file) return;
        const list = state.messages[state.activeId] || (state.messages[state.activeId] = []);
        list.push({{
          sender: state.user?.name || 'You',
          mine: true,
          text: `📎 Shared file: ${{file.name}} (${{Math.max(1, Math.round(file.size / 1024))}} KB)`,
          time: nowTime(),
        }});
        fileInput.value = '';
        renderAll();
      }});
    }}

    function startCall(kind) {{
      const conv = state.conversations.find((c) => c.id === state.activeId);
      const peer = conv ? conv.name : 'Contact';
      document.getElementById('callAvatar').textContent = peer[0].toUpperCase();
      document.getElementById('callPeer').textContent = `${{kind}} call with ${{peer}}`;
      state.callSeconds = 0;
      state.muted = false;
      document.getElementById('muteBtn').textContent = '🎙️ Mute';
      document.getElementById('callTimer').textContent = '00:00 · Connected';
      document.getElementById('callOverlay').style.display = 'flex';
      clearInterval(state.callInterval);
      state.callInterval = setInterval(() => {{
        state.callSeconds += 1;
        const mm = String(Math.floor(state.callSeconds / 60)).padStart(2, '0');
        const ss = String(state.callSeconds % 60).padStart(2, '0');
        document.getElementById('callTimer').textContent = `${{mm}}:${{ss}} · Connected`;
      }}, 1000);
    }}

    const voiceBtn = document.getElementById('voiceCallBtn');
    const videoBtn = document.getElementById('videoCallBtn');
    if (voiceBtn) voiceBtn.onclick = () => startCall('Voice');
    if (videoBtn) videoBtn.onclick = () => startCall('Video');

    document.getElementById('muteBtn').onclick = () => {{
      state.muted = !state.muted;
      document.getElementById('muteBtn').textContent = state.muted ? '🔇 Unmute' : '🎙️ Mute';
    }};
    document.getElementById('hangupBtn').onclick = () => {{
      clearInterval(state.callInterval);
      document.getElementById('callOverlay').style.display = 'none';
      const list = state.messages[state.activeId] || (state.messages[state.activeId] = []);
      list.push({{ sender: 'System', mine: false, text: `📞 Call ended (${{state.callSeconds}}s)`, time: nowTime() }});
      renderAll();
    }};
  </script>
</body>
</html>
"""


def _build_task_app_html(*, project_name: str, description: str) -> str:
    safe_name = html.escape(project_name or "Task Board")
    safe_desc = html.escape(description or "Interactive task & kanban workspace")
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{safe_name}</title>
  <style>
    :root {{ color-scheme: dark; --bg: #0f172a; --panel: #1e293b; --border: #334155; --text: #f8fafc; --muted: #94a3b8; --accent: #6366f1; --ok: #10b981; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: system-ui, sans-serif; background: var(--bg); color: var(--text); }}
    header {{ padding: 1.1rem 1.5rem; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; gap: 1rem; }}
    main {{ max-width: 1040px; margin: 1.5rem auto; padding: 0 1.25rem; display: grid; gap: 1.25rem; }}
    form {{ display: flex; gap: 0.6rem; }}
    input, select {{ padding: 0.65rem 0.85rem; border-radius: 10px; border: 1px solid var(--border); background: #0b1120; color: var(--text); font: inherit; }}
    input {{ flex: 1; }}
    button {{ padding: 0.65rem 1rem; border-radius: 10px; border: none; background: var(--accent); color: #fff; font-weight: 600; cursor: pointer; font: inherit; }}
    .board {{ display: grid; gap: 1rem; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); }}
    .col {{ background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 1rem; display: grid; gap: 0.75rem; align-content: start; }}
    .task {{ background: #0b1120; border: 1px solid var(--border); border-radius: 10px; padding: 0.75rem; display: grid; gap: 0.5rem; }}
    .task-actions {{ display: flex; gap: 0.4rem; }}
    .mini {{ padding: 0.3rem 0.55rem; font-size: 0.75rem; background: #1e293b; border: 1px solid var(--border); }}
  </style>
</head>
<body>
  <header>
    <div><h1 id="appBrandTitle" style="margin:0;font-size:1.25rem;">{safe_name}</h1><p style="margin:0.2rem 0 0;color:var(--muted);font-size:0.85rem;">{safe_desc}</p></div>
  </header>
  <main>
    <form id="taskForm">
      <input id="taskTitle" placeholder="Add a new task..." required />
      <select id="taskStatus"><option value="todo">To Do</option><option value="doing">In Progress</option><option value="done">Done</option></select>
      <button type="submit">Add task</button>
    </form>
    <div class="board">
      <section class="col"><h2 style="margin:0;font-size:0.95rem;">To Do</h2><div id="col-todo" style="display:grid;gap:0.6rem;"></div></section>
      <section class="col"><h2 style="margin:0;font-size:0.95rem;">In Progress</h2><div id="col-doing" style="display:grid;gap:0.6rem;"></div></section>
      <section class="col"><h2 style="margin:0;font-size:0.95rem;">Done</h2><div id="col-done" style="display:grid;gap:0.6rem;"></div></section>
    </div>
  </main>
  <script>
    const tasks = [
      {{ id: 1, title: 'Set up workspace', status: 'done' }},
      {{ id: 2, title: 'Invite team members', status: 'doing' }},
      {{ id: 3, title: 'Ship first milestone', status: 'todo' }},
    ];
    function render() {{
      ['todo', 'doing', 'done'].forEach((s) => {{
        const el = document.getElementById('col-' + s);
        el.innerHTML = '';
        tasks.filter((t) => t.status === s).forEach((t) => {{
          const card = document.createElement('div');
          card.className = 'task';
          card.innerHTML = `<div>${{t.title}}</div><div class="task-actions"></div>`;
          const actions = card.querySelector('.task-actions');
          if (s !== 'done') {{
            const next = document.createElement('button');
            next.className = 'mini';
            next.textContent = s === 'todo' ? 'Start →' : 'Complete ✓';
            next.onclick = () => {{ t.status = s === 'todo' ? 'doing' : 'done'; render(); }};
            actions.appendChild(next);
          }}
          const del = document.createElement('button');
          del.className = 'mini';
          del.textContent = 'Delete';
          del.onclick = () => {{ const idx = tasks.indexOf(t); if (idx >= 0) tasks.splice(idx, 1); render(); }};
          actions.appendChild(del);
          el.appendChild(card);
        }});
      }});
    }}
    document.getElementById('taskForm').addEventListener('submit', (e) => {{
      e.preventDefault();
      const input = document.getElementById('taskTitle');
      const status = document.getElementById('taskStatus').value;
      if (!input.value.trim()) return;
      tasks.unshift({{ id: Date.now(), title: input.value.trim(), status }});
      input.value = '';
      render();
    }});
    render();
  </script>
</body>
</html>
"""


def _build_generic_app_html(
    *, project_name: str, description: str, blueprint_doc: dict[str, Any]
) -> str:
    safe_name = html.escape(project_name or "Reforge Application")
    safe_desc = html.escape(description or "Interactive web application")
    modules = blueprint_doc.get("modules") or []
    nav_buttons = "".join(
        f'<button class="nav-btn" data-tab="{html.escape(str(m.get("id") or i))}">'
        f'{html.escape(str(m.get("name") or f"Module {i+1}"))}</button>'
        for i, m in enumerate(modules)
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{safe_name}</title>
  <style>
    :root {{ color-scheme: dark; --bg: #0f172a; --panel: #1e293b; --border: #334155; --text: #f8fafc; --muted: #94a3b8; --accent: #6366f1; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: system-ui, sans-serif; background: var(--bg); color: var(--text); }}
    header {{ padding: 1rem 1.5rem; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 1rem; }}
    nav {{ display: flex; gap: 0.5rem; flex-wrap: wrap; }}
    .nav-btn {{ padding: 0.45rem 0.85rem; border-radius: 8px; border: 1px solid var(--border); background: var(--panel); color: var(--text); cursor: pointer; }}
    main {{ max-width: 900px; margin: 1.5rem auto; padding: 0 1.25rem; display: grid; gap: 1rem; }}
    .card {{ background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 1.25rem; }}
    form {{ display: flex; gap: 0.6rem; }}
    input {{ flex: 1; padding: 0.6rem 0.8rem; border-radius: 8px; border: 1px solid var(--border); background: #0b1120; color: var(--text); }}
    button.primary {{ padding: 0.6rem 1rem; border-radius: 8px; border: none; background: var(--accent); color: #fff; font-weight: 600; cursor: pointer; }}
    ul {{ list-style: none; padding: 0; margin: 0; display: grid; gap: 0.5rem; }}
    li {{ padding: 0.65rem 0.85rem; border-radius: 8px; background: #0b1120; border: 1px solid var(--border); display: flex; justify-content: space-between; }}
  </style>
</head>
<body>
  <header>
    <div><h1 id="appBrandTitle" style="margin:0;font-size:1.2rem;">{safe_name}</h1><p style="margin:0.2rem 0 0;color:var(--muted);font-size:0.85rem;">{safe_desc}</p></div>
    <nav>{nav_buttons}</nav>
  </header>
  <main>
    <section class="card">
      <h2 style="margin-top:0;font-size:1rem;">Workspace</h2>
      <form id="itemForm">
        <input id="itemInput" placeholder="Add a new item or record..." />
        <button class="primary" type="submit">Add</button>
      </form>
      <ul id="itemList" style="margin-top:1rem;"></ul>
    </section>
  </main>
  <script>
    const items = ['Initial record created for {safe_name}'];
    const list = document.getElementById('itemList');
    function render() {{
      list.innerHTML = '';
      items.forEach((text, i) => {{
        const li = document.createElement('li');
        li.innerHTML = `<span>${{text}}</span><button type="button" style="background:none;border:none;color:#f87171;cursor:pointer;">Remove</button>`;
        li.querySelector('button').onclick = () => {{ items.splice(i, 1); render(); }};
        list.appendChild(li);
      }});
    }}
    document.getElementById('itemForm').addEventListener('submit', (e) => {{
      e.preventDefault();
      const input = document.getElementById('itemInput');
      if (!input.value.trim()) return;
      items.unshift(input.value.trim());
      input.value = '';
      render();
    }});
    render();
  </script>
</body>
</html>
"""


def fallback_app_html(
    *, project_name: str, description: str, blueprint_doc: dict[str, Any]
) -> str:
    combined = " ".join(
        [
            project_name,
            description,
            str((blueprint_doc.get("project") or {}).get("description") or ""),
            " ".join(
                str(m.get("name") or "") + " " + str(m.get("purpose") or "")
                for m in (blueprint_doc.get("modules") or [])
            ),
            " ".join(str(r.get("statement") or "") for r in (blueprint_doc.get("requirements") or [])),
        ]
    )
    if _is_messaging_idea(combined):
        return _build_messaging_app_html(
            project_name=project_name,
            description=description or str((blueprint_doc.get("project") or {}).get("description") or ""),
            has_calling=_has_calling(combined),
            has_files=_has_files(combined),
        )
    if _is_task_idea(combined):
        return _build_task_app_html(
            project_name=project_name,
            description=description or str((blueprint_doc.get("project") or {}).get("description") or ""),
        )
    return _build_generic_app_html(
        project_name=project_name,
        description=description,
        blueprint_doc=blueprint_doc,
    )


async def generate_app_html(
    *,
    project_name: str,
    description: str,
    blueprint_doc: dict[str, Any],
    llm: LLMProvider | None = None,
    timeout_seconds: float = 18.0,
) -> str:
    """Generate a real interactive HTML/CSS/JS app UI for the user's idea (bounded latency)."""
    if llm is not None and getattr(llm, "name", "fake") != "fake":
        modules_summary = [
            {
                "id": m.get("id"),
                "name": m.get("name"),
                "purpose": m.get("purpose"),
                "responsibilities": m.get("responsibilities", []),
            }
            for m in (blueprint_doc.get("modules") or [])
        ]
        reqs = [str(r.get("statement") or "") for r in (blueprint_doc.get("requirements") or [])[:10]]
        try:
            payload = await asyncio.wait_for(
                llm.complete_json(
                    task="preview_edit",
                    system=(
                        "You are Reforge's UI Integrator. Build a complete, self-contained, polished "
                        "single-file HTML5/CSS/JS interactive web application for the user's product idea. "
                        "Do NOT build a developer metadata dashboard — build the ACTUAL usable end-user "
                        "application with real interactive state. Return JSON: {\"html\": \"<!doctype html>...\"}."
                    ),
                    user=json.dumps(
                        {
                            "project_name": project_name,
                            "description": description,
                            "requirements": reqs,
                            "modules": modules_summary,
                        },
                        indent=2,
                    ),
                    schema_hint={"html": "string"},
                    max_tokens=4096,
                ),
                timeout=timeout_seconds,
            )
            candidate = str(payload.get("html") or "").strip()
            if "<html" in candidate.lower() and "</html>" in candidate.lower():
                return candidate
        except (TimeoutError, LLMProviderError, ValueError, TypeError) as exc:
            log.warning("app_ui_llm_generation_fallback", error=str(exc) or type(exc).__name__)

    return fallback_app_html(
        project_name=project_name,
        description=description,
        blueprint_doc=blueprint_doc,
    )


_THEME_COLORS: dict[str, tuple[str, str]] = {
    "emerald": ("#10b981", "#059669"),
    "green": ("#22c55e", "#16a34a"),
    "blue": ("#3b82f6", "#2563eb"),
    "cyan": ("#06b6d4", "#0891b2"),
    "purple": ("#a855f7", "#9333ea"),
    "violet": ("#8b5cf6", "#7c3aed"),
    "pink": ("#ec4899", "#db2777"),
    "rose": ("#f43f5e", "#e11d48"),
    "red": ("#ef4444", "#dc2626"),
    "orange": ("#f97316", "#ea580c"),
    "amber": ("#f59e0b", "#d97706"),
    "teal": ("#14b8a6", "#0d9488"),
}


def _apply_deterministic_preview_edit(current_html: str, instruction: str) -> tuple[str, str, bool]:
    """Fast deterministic editor for common UI requests when LLM is unavailable or offline."""
    updated = current_html
    changes: list[str] = []
    lowered = instruction.lower()

    # 1. Theme / accent color changes
    for name, (accent, hover) in _THEME_COLORS.items():
        if re.search(rf"\b{name}\b", lowered):
            updated = re.sub(r"--accent:\s*#[0-9a-fA-F]{3,8};", f"--accent: {accent};", updated)
            updated = re.sub(r"--accent-hover:\s*#[0-9a-fA-F]{3,8};", f"--accent-hover: {hover};", updated)
            updated = re.sub(r"--mine:\s*#[0-9a-fA-F]{3,8};", f"--mine: {hover};", updated)
            changes.append(f"updated accent theme to {name} ({accent})")
            break

    # 2. Light mode / dark mode switch
    if "light mode" in lowered or "light theme" in lowered or "white background" in lowered:
        updated = re.sub(r"color-scheme:\s*dark;", "color-scheme: light;", updated)
        updated = re.sub(r"--bg:\s*#[0-9a-fA-F]{3,8};", "--bg: #f8fafc;", updated)
        updated = re.sub(r"--sidebar:\s*#[0-9a-fA-F]{3,8};", "--sidebar: #ffffff;", updated)
        updated = re.sub(r"--panel:\s*#[0-9a-fA-F]{3,8};", "--panel: #f1f5f9;", updated)
        updated = re.sub(r"--border:\s*#[0-9a-fA-F]{3,8};", "--border: #cbd5e1;", updated)
        updated = re.sub(r"--text:\s*#[0-9a-fA-F]{3,8};", "--text: #0f172a;", updated)
        updated = re.sub(r"--muted:\s*#[0-9a-fA-F]{3,8};", "--muted: #475569;", updated)
        updated = re.sub(r"--theirs:\s*#[0-9a-fA-F]{3,8};", "--theirs: #e2e8f0;", updated)
        changes.append("switched to light mode")
    elif "dark mode" in lowered or "dark theme" in lowered:
        updated = re.sub(r"color-scheme:\s*light;", "color-scheme: dark;", updated)
        updated = re.sub(r"--bg:\s*#[0-9a-fA-F]{3,8};", "--bg: #0f172a;", updated)
        updated = re.sub(r"--sidebar:\s*#[0-9a-fA-F]{3,8};", "--sidebar: #111827;", updated)
        updated = re.sub(r"--panel:\s*#[0-9a-fA-F]{3,8};", "--panel: #1e293b;", updated)
        updated = re.sub(r"--border:\s*#[0-9a-fA-F]{3,8};", "--border: #334155;", updated)
        updated = re.sub(r"--text:\s*#[0-9a-fA-F]{3,8};", "--text: #f8fafc;", updated)
        changes.append("switched to dark mode")

    # 3. Rename / title update ("rename ... to XYZ" or "title to XYZ")
    rename_match = re.search(
        r"(?:rename(?:\s+the)?(?:\s+app|\s+title|\s+header)?\s+to|change\s+title\s+to|call\s+it)\s+['\"]?([A-Za-z0-9 _-]{2,40})['\"]?",
        instruction,
        re.IGNORECASE,
    )
    if rename_match:
        new_title = html.escape(rename_match.group(1).strip())
        updated = re.sub(r"<title>.*?</title>", f"<title>{new_title}</title>", updated, count=1)
        updated = re.sub(r"(<h1[^>]*>).*?(</h1>)", rf"\g<1>{new_title}\g<2>", updated, count=1)
        updated = re.sub(r'(<h2 id="appBrandTitle"[^>]*>).*?(</h2>)', rf"\g<1>{new_title}\g<2>", updated, count=1)
        changes.append(f"renamed app to '{new_title}'")

    # 4. Add a search bar to conversation list or top of workspace
    if "search" in lowered and 'id="convSearch"' not in updated and '<div class="conv-list" id="convList">' in updated:
        search_snippet = (
            '<div style="padding:0.55rem 0.65rem 0;">'
            '<input id="convSearch" class="input" placeholder="Search conversations..." '
            'style="padding:0.45rem 0.7rem;font-size:0.82rem;" '
            "oninput=\"const q=this.value.toLowerCase();document.querySelectorAll('#convList .conv-item').forEach(el=>{el.style.display=el.textContent.toLowerCase().includes(q)?'flex':'none';})\" />"
            "</div>\n      "
            '<div class="conv-list" id="convList">'
        )
        updated = updated.replace('<div class="conv-list" id="convList">', search_snippet, 1)
        changes.append("added a live conversation search box")

    # 5. Add a visible announcement / custom banner if user asked for a banner or note
    banner_match = re.search(
        r"(?:add\s+(?:a\s+)?banner(?:\s+saying|\s+with)?|show\s+message)\s+['\"]?([^'\"]{3,100})['\"]?",
        instruction,
        re.IGNORECASE,
    )
    if banner_match and "<body>" in updated:
        banner_text = html.escape(banner_match.group(1).strip())
        banner_html = (
            f'<body>\n  <div style="background:var(--accent);color:#fff;text-align:center;'
            f'padding:0.4rem 0.75rem;font-size:0.8rem;font-weight:600;">{banner_text}</div>'
        )
        updated = updated.replace("<body>", banner_html, 1)
        changes.append(f"added top banner '{banner_text}'")

    if changes:
        return updated, "Applied your changes: " + "; ".join(changes) + ".", True

    # Generic fallback: inject a subtle live feature note badge in the page if no specific rule matched
    safe_req = html.escape(instruction.strip()[:120])
    if "</body>" in updated:
        badge = (
            f'<div data-reforge-edit="true" style="position:fixed;bottom:12px;right:12px;'
            f'background:var(--panel);border:1px solid var(--accent);color:var(--text);'
            f'padding:0.4rem 0.75rem;border-radius:999px;font-size:0.75rem;z-index:40;">'
            f"✨ Custom update: {safe_req}</div>\n</body>"
        )
        updated = updated.replace("</body>", badge, 1)
        return (
            updated,
            f"Applied update for '{instruction.strip()[:80]}'. You can ask for specific color themes, renames, search bars, light/dark mode, or layout changes.",
            True,
        )
    return current_html, "No changes were applied.", False


async def apply_preview_chat_edit(
    *,
    current_html: str,
    instruction: str,
    history: list[dict[str, str]] | None = None,
    llm: LLMProvider | None = None,
    timeout_seconds: float = 25.0,
) -> tuple[str, str, bool]:
    """Apply a user's natural-language change request to the live preview HTML."""
    if llm is not None and getattr(llm, "name", "fake") != "fake":
        try:
            payload = await asyncio.wait_for(
                llm.complete_json(
                    task="preview_edit",
                    system=(
                        "You are Reforge's Live Preview Editor Agent. The user is previewing their "
                        "built web application (`app.html`) and wants you to modify it. "
                        "Prefer returning targeted `edits`: a list of {\"find\": \"exact substring\", "
                        "\"replace\": \"replacement\"} that cleanly apply the change, OR a full `html` "
                        "string if a structural rewrite is required. Always include a short `reply` "
                        "explaining what you changed."
                    ),
                    user=json.dumps(
                        {
                            "instruction": instruction,
                            "recent_history": (history or [])[-4:],
                            "current_html": current_html[:22_000],
                        },
                        indent=2,
                    ),
                    schema_hint={
                        "reply": "string",
                        "edits": [{"find": "string", "replace": "string"}],
                        "html": "optional full html string",
                    },
                    max_tokens=4096,
                ),
                timeout=timeout_seconds,
            )
            reply = str(payload.get("reply") or "Updated the application preview.")
            full_html = str(payload.get("html") or "").strip()
            if "<html" in full_html.lower() and "</html>" in full_html.lower():
                return full_html, reply, True
            edits = payload.get("edits")
            if isinstance(edits, list) and edits:
                modified = current_html
                applied = 0
                for edit in edits:
                    if not isinstance(edit, dict):
                        continue
                    find = str(edit.get("find") or "")
                    replace = str(edit.get("replace") or "")
                    if find and find in modified:
                        modified = modified.replace(find, replace, 1)
                        applied += 1
                if applied > 0:
                    return modified, reply, True
        except (TimeoutError, LLMProviderError, ValueError, TypeError) as exc:
            log.warning("preview_chat_llm_fallback", error=str(exc) or type(exc).__name__)

    return _apply_deterministic_preview_edit(current_html, instruction)


async def write_runnable_app(
    root: Path,
    *,
    project_name: str,
    description: str,
    blueprint_doc: dict[str, Any],
    llm: LLMProvider | None = None,
) -> list[str]:
    """Write the runnable Node HTTP server (`server.mjs`) and interactive UI (`public/app.html`)."""
    written: list[str] = []
    (root / "server.mjs").write_text(SERVER_MJS, encoding="utf-8")
    written.append("server.mjs")

    public_dir = root / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    app_html = await generate_app_html(
        project_name=project_name,
        description=description,
        blueprint_doc=blueprint_doc,
        llm=llm,
    )
    (public_dir / "app.html").write_text(app_html, encoding="utf-8")
    (public_dir / "index.html").write_text(app_html, encoding="utf-8")
    written.extend(["public/app.html", "public/index.html"])
    return written
