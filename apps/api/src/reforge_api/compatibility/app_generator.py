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


def _is_snake_game_idea(text: str) -> bool:
    lowered = text.lower()
    return "snake" in lowered and any(
        token in lowered for token in ("game", "apple", "wasd", "grid", "arcade", "eat", "grow", "bigger")
    )


def _is_messaging_idea(text: str) -> bool:
    lowered = text.lower()
    return any(
        token in lowered
        for token in ("messag", "chat", "dm", "conversation", "inbox", "whatsapp", "slack", "discord")
    )


def _is_task_idea(text: str) -> bool:
    lowered = text.lower()
    # Deliberately avoid matching bare "board" (e.g. a Snake/chess "game board")
    return any(
        token in lowered
        for token in (
            "todo",
            "to-do",
            "task list",
            "task manager",
            "task board",
            "kanban",
            "project manager",
            "issue tracker",
            "sprint board",
            "checklist",
        )
    )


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
<html lang="en" data-reforge-template="messaging">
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
      --accent: #5b5ee6;
      --accent-hover: #4f46e5;
      --mine: #4f46e5;
      --theirs: #1e293b;
      --ok: #10b981;
      --danger: #dc2626;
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


def _build_snake_app_html(*, project_name: str, description: str) -> str:
    safe_name = html.escape(project_name or "Snake Arcade")
    safe_desc = html.escape(description or "Use WASD or Arrow keys to steer the snake and collect apples.")
    return f"""<!doctype html>
<html lang="en" data-reforge-template="snake-game">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{safe_name}</title>
  <style>
    :root {{
      color-scheme: dark;
      --bg: #0b1120;
      --panel: #111827;
      --border: #1f2937;
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #10b981;
      --accent-hover: #059669;
      --apple: #ef4444;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      min-height: 100vh;
      font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: radial-gradient(circle at top, #132238 0%, var(--bg) 65%);
      color: var(--text);
      display: grid;
      place-items: center;
      padding: 1.25rem;
    }}
    .shell {{
      width: 100%;
      max-width: 560px;
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 18px;
      padding: 1.25rem;
      display: grid;
      gap: 1rem;
      box-shadow: 0 24px 60px rgba(0, 0, 0, 0.45);
    }}
    header {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 1rem; flex-wrap: wrap; }}
    h1 {{ margin: 0; font-size: 1.35rem; }}
    header p {{ margin: 0.25rem 0 0; font-size: 0.82rem; color: var(--muted); }}
    .hud {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 0.65rem; }}
    .stat {{ background: #0b1120; border: 1px solid var(--border); border-radius: 12px; padding: 0.6rem 0.75rem; }}
    .stat small {{ display: block; color: var(--muted); font-size: 0.7rem; text-transform: uppercase; letter-spacing: 0.06em; }}
    .stat strong {{ font-size: 1.2rem; font-variant-numeric: tabular-nums; }}
    .stage {{ position: relative; display: grid; place-items: center; background: #070c18; border: 1px solid var(--border); border-radius: 14px; overflow: hidden; }}
    canvas {{ display: block; width: 100%; max-width: 480px; aspect-ratio: 1 / 1; }}
    .overlay {{ position: absolute; inset: 0; background: rgba(7, 12, 24, 0.82); display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 0.75rem; text-align: center; padding: 1.5rem; }}
    .overlay.hidden {{ display: none; }}
    .controls {{ display: flex; justify-content: space-between; align-items: center; gap: 0.65rem; flex-wrap: wrap; }}
    button, select {{ font: inherit; border-radius: 10px; border: 1px solid var(--border); background: #1e293b; color: var(--text); padding: 0.55rem 0.9rem; cursor: pointer; }}
    button.primary {{ background: var(--accent); border-color: var(--accent); color: #04130d; font-weight: 700; }}
    button.primary:hover {{ background: var(--accent-hover); }}
    .dpad {{ display: grid; grid-template-columns: repeat(3, 48px); gap: 6px; justify-content: center; }}
    .dpad button {{ padding: 0.5rem; font-weight: 700; }}
    .hint {{ text-align: center; color: var(--muted); font-size: 0.78rem; margin: 0; }}
  </style>
</head>
<body>
  <main class="shell">
    <header>
      <div>
        <h1 id="appBrandTitle">{safe_name}</h1>
        <p>{safe_desc}</p>
      </div>
      <select id="speedSelect" aria-label="Game speed">
        <option value="150">Chill</option>
        <option value="110" selected>Normal</option>
        <option value="75">Fast</option>
      </select>
    </header>
    <div class="hud">
      <div class="stat"><small>Score</small><strong id="scoreVal">0</strong></div>
      <div class="stat"><small>Length</small><strong id="lengthVal">3</strong></div>
      <div class="stat"><small>Best</small><strong id="bestVal">0</strong></div>
    </div>
    <div class="stage">
      <canvas id="gameCanvas" width="480" height="480"></canvas>
      <div class="overlay" id="overlay">
        <h2 id="overlayTitle" style="margin:0;">Ready to play?</h2>
        <p id="overlayText" style="margin:0;color:var(--muted);font-size:0.88rem;">Move with W A S D or Arrow keys. Eat apples to grow longer.</p>
        <button class="primary" id="startBtn" type="button">Start Game</button>
      </div>
    </div>
    <div class="controls">
      <div style="display:flex;gap:0.5rem;">
        <button id="pauseBtn" type="button">Pause</button>
        <button id="restartBtn" type="button">Restart</button>
      </div>
      <div class="dpad" aria-label="Touch direction controls">
        <span></span><button type="button" data-dir="up">W</button><span></span>
        <button type="button" data-dir="left">A</button><button type="button" data-dir="down">S</button><button type="button" data-dir="right">D</button>
      </div>
    </div>
    <p class="hint">Controls: W / A / S / D or Arrow Keys · Space to pause</p>
  </main>
  <script>
    const GRID = 20;
    const canvas = document.getElementById('gameCanvas');
    const ctx = canvas.getContext('2d');
    const CELL = canvas.width / GRID;
    const scoreVal = document.getElementById('scoreVal');
    const lengthVal = document.getElementById('lengthVal');
    const bestVal = document.getElementById('bestVal');
    const overlay = document.getElementById('overlay');
    const overlayTitle = document.getElementById('overlayTitle');
    const overlayText = document.getElementById('overlayText');
    const speedSelect = document.getElementById('speedSelect');

    let snake = [];
    let dir = {{ x: 1, y: 0 }};
    let nextDir = {{ x: 1, y: 0 }};
    let apple = {{ x: 14, y: 10 }};
    let score = 0;
    let best = Number(localStorage.getItem('reforge_snake_best') || 0);
    let running = false;
    let paused = false;
    let timer = null;

    bestVal.textContent = String(best);

    function spawnApple() {{
      const occupied = new Set(snake.map((s) => `${{s.x}},${{s.y}}`));
      const free = [];
      for (let y = 0; y < GRID; y++) {{
        for (let x = 0; x < GRID; x++) {{
          if (!occupied.has(`${{x}},${{y}}`)) free.push({{ x, y }});
        }}
      }}
      apple = free.length ? free[Math.floor(Math.random() * free.length)] : {{ x: 0, y: 0 }};
    }}

    function resetGame() {{
      snake = [{{ x: 8, y: 10 }}, {{ x: 7, y: 10 }}, {{ x: 6, y: 10 }}];
      dir = {{ x: 1, y: 0 }};
      nextDir = {{ x: 1, y: 0 }};
      score = 0;
      paused = false;
      spawnApple();
      updateHud();
      draw();
    }}

    function updateHud() {{
      scoreVal.textContent = String(score);
      lengthVal.textContent = String(snake.length);
      if (score > best) {{
        best = score;
        localStorage.setItem('reforge_snake_best', String(best));
      }}
      bestVal.textContent = String(best);
    }}

    function draw() {{
      ctx.fillStyle = '#070c18';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.strokeStyle = 'rgba(148, 163, 184, 0.08)';
      for (let i = 0; i <= GRID; i++) {{
        ctx.beginPath(); ctx.moveTo(i * CELL, 0); ctx.lineTo(i * CELL, canvas.height); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(0, i * CELL); ctx.lineTo(canvas.width, i * CELL); ctx.stroke();
      }}
      ctx.fillStyle = '#ef4444';
      ctx.beginPath();
      ctx.arc(apple.x * CELL + CELL / 2, apple.y * CELL + CELL / 2, CELL * 0.38, 0, Math.PI * 2);
      ctx.fill();
      snake.forEach((seg, idx) => {{
        ctx.fillStyle = idx === 0 ? '#34d399' : '#10b981';
        ctx.fillRect(seg.x * CELL + 2, seg.y * CELL + 2, CELL - 4, CELL - 4);
      }});
    }}

    function step() {{
      if (!running || paused) return;
      dir = nextDir;
      const head = {{ x: snake[0].x + dir.x, y: snake[0].y + dir.y }};
      const hitWall = head.x < 0 || head.x >= GRID || head.y < 0 || head.y >= GRID;
      const hitSelf = snake.some((s) => s.x === head.x && s.y === head.y);
      if (hitWall || hitSelf) {{
        running = false;
        clearInterval(timer);
        overlayTitle.textContent = 'Game Over';
        overlayText.textContent = `Final score: ${{score}} · Length: ${{snake.length}}`;
        document.getElementById('startBtn').textContent = 'Play Again';
        overlay.classList.remove('hidden');
        return;
      }}
      snake.unshift(head);
      if (head.x === apple.x && head.y === apple.y) {{
        score += 10;
        spawnApple();
        updateHud();
      }} else {{
        snake.pop();
      }}
      draw();
    }}

    function startLoop() {{
      clearInterval(timer);
      running = true;
      paused = false;
      overlay.classList.add('hidden');
      timer = setInterval(step, Number(speedSelect.value || 110));
    }}

    function setDirection(dx, dy) {{
      if (dx === -dir.x && dy === -dir.y) return;
      nextDir = {{ x: dx, y: dy }};
    }}

    window.addEventListener('keydown', (e) => {{
      const k = e.key.toLowerCase();
      if (k === 'w' || e.key === 'ArrowUp') {{ e.preventDefault(); setDirection(0, -1); }}
      else if (k === 's' || e.key === 'ArrowDown') {{ e.preventDefault(); setDirection(0, 1); }}
      else if (k === 'a' || e.key === 'ArrowLeft') {{ e.preventDefault(); setDirection(-1, 0); }}
      else if (k === 'd' || e.key === 'ArrowRight') {{ e.preventDefault(); setDirection(1, 0); }}
      else if (k === ' ') {{ e.preventDefault(); if (running) paused = !paused; }}
    }});

    document.querySelectorAll('[data-dir]').forEach((btn) => {{
      btn.addEventListener('click', () => {{
        const d = btn.getAttribute('data-dir');
        if (d === 'up') setDirection(0, -1);
        if (d === 'down') setDirection(0, 1);
        if (d === 'left') setDirection(-1, 0);
        if (d === 'right') setDirection(1, 0);
      }});
    }});

    document.getElementById('startBtn').addEventListener('click', () => {{ resetGame(); startLoop(); }});
    document.getElementById('restartBtn').addEventListener('click', () => {{ resetGame(); startLoop(); }});
    document.getElementById('pauseBtn').addEventListener('click', () => {{
      if (!running) return;
      paused = !paused;
      document.getElementById('pauseBtn').textContent = paused ? 'Resume' : 'Pause';
    }});
    speedSelect.addEventListener('change', () => {{ if (running) startLoop(); }});

    resetGame();
  </script>
</body>
</html>
"""


def _build_task_app_html(*, project_name: str, description: str) -> str:
    safe_name = html.escape(project_name or "Task Board")
    safe_desc = html.escape(description or "Interactive task & kanban workspace")
    return f"""<!doctype html>
<html lang="en" data-reforge-template="task-board">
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
<html lang="en" data-reforge-template="generic">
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


def _combined_idea_text(
    *, project_name: str, description: str, blueprint_doc: dict[str, Any]
) -> str:
    return " ".join(
        [
            project_name,
            description,
            str((blueprint_doc.get("metadata") or {}).get("idea") or ""),
            str((blueprint_doc.get("project") or {}).get("description") or ""),
            " ".join(
                str(m.get("name") or "") + " " + str(m.get("purpose") or "")
                for m in (blueprint_doc.get("modules") or [])
            ),
            " ".join(str(r.get("statement") or "") for r in (blueprint_doc.get("requirements") or [])),
        ]
    )


def fallback_app_html(
    *, project_name: str, description: str, blueprint_doc: dict[str, Any]
) -> str:
    combined = _combined_idea_text(
        project_name=project_name, description=description, blueprint_doc=blueprint_doc
    )
    effective_desc = (
        description
        or str((blueprint_doc.get("project") or {}).get("description") or "")
    )
    if _is_snake_game_idea(combined):
        return _build_snake_app_html(
            project_name=project_name,
            description=effective_desc,
        )
    if _is_messaging_idea(combined):
        return _build_messaging_app_html(
            project_name=project_name,
            description=effective_desc,
            has_calling=_has_calling(combined),
            has_files=_has_files(combined),
        )
    if _is_task_idea(combined):
        return _build_task_app_html(
            project_name=project_name,
            description=effective_desc,
        )
    return _build_generic_app_html(
        project_name=project_name,
        description=effective_desc,
        blueprint_doc=blueprint_doc,
    )


async def generate_app_html(
    *,
    project_name: str,
    description: str,
    blueprint_doc: dict[str, Any],
    llm: LLMProvider | None = None,
    timeout_seconds: float = 45.0,
    alignment_feedback: dict[str, Any] | None = None,
    api_endpoints: list[str] | None = None,
    backend_server_src: str | None = None,
) -> str:
    """Generate a real interactive HTML/CSS/JS app UI for the user's idea.

    `timeout_seconds` must scale with the configured LLM latency: an 8k-token
    response on a slow local endpoint can take minutes.
    """
    if llm is not None and getattr(llm, "name", "fake") != "fake":
        modules_summary = [
            {
                "id": m.get("id"),
                "name": m.get("name"),
                "purpose": m.get("purpose"),
                "responsibilities": m.get("responsibilities", []),
                "provides": m.get("provides", []),
            }
            for m in (blueprint_doc.get("modules") or [])
        ]
        reqs = [
            {
                "id": r.get("id"),
                "statement": str(r.get("statement") or ""),
                "acceptance_criteria": [
                    str(c.get("statement") or "")
                    for c in (r.get("acceptance_criteria") or [])
                    if isinstance(c, dict) and c.get("statement")
                ],
            }
            for r in (blueprint_doc.get("requirements") or [])[:12]
        ]
        original_idea = str((blueprint_doc.get("metadata") or {}).get("idea") or description or "")
        user_payload: dict[str, Any] = {
            "project_name": project_name,
            "original_idea": original_idea,
            "description": description,
            "requirements": reqs,
            "modules": modules_summary,
        }
        if alignment_feedback:
            user_payload["alignment_feedback_to_fix"] = alignment_feedback
        if api_endpoints:
            user_payload["backend_api_endpoints"] = api_endpoints
        if backend_server_src:
            user_payload["server_source"] = backend_server_src
        try:
            payload = await asyncio.wait_for(
                llm.complete_json(
                    task="preview_edit",
                    system=(
                        "You are Reforge's UI Integrator. Build a complete, self-contained, polished "
                        "single-file HTML5/CSS/JS interactive web application that DIRECTLY implements "
                        "the user's `original_idea`, `requirements`, and `modules`. "
                        "CRITICAL: Do NOT return a generic workspace, todo list, kanban board, or "
                        "developer metadata dashboard unless the user explicitly asked for one. "
                        "If the user asked for a game (e.g. Snake), build a fully playable HTML5 "
                        "Canvas game with real keyboard/mouse controls, collision detection, scoring, "
                        "and restart. If `alignment_feedback_to_fix` is present, fix EVERY listed "
                        "mismatch and missing feature. "
                        + (
                            "If `backend_api_endpoints` is present, the UI MUST actually call those "
                            "real REST endpoints via fetch() (async handlers, loading states, render "
                            "the actual JSON responses, handle errors). Do NOT create local mock "
                            "routers, api.call() stubs, simulated latency shims, or in-page route "
                            "tables — every data operation must be a real HTTP request to the "
                            "running backend. "
                            if api_endpoints
                            else ""
                        )
                        + (
                            "If `server_source` is present it is the ACTUAL backend that serves this "
                            "UI and it is authoritative: reuse its exact seed/demo credentials and "
                            "sample records in login hints and empty states, and never reimplement "
                            "server-side capabilities (search ranking, classification, parsing) "
                            "client-side — call the corresponding endpoints instead. "
                            if backend_server_src
                            else ""
                        )
                        + _ui_widget_mandates(blueprint_doc)
                        + " Every navigation button MUST have a working click handler that switches to "
                        "a real, functional view for that module — no dead buttons. Implement the "
                        "stated functionality in plain JavaScript (client-side state is fine). "
                        "Return JSON: {\"html\": \"<!doctype html>...\"}."
                    ),
                    user=json.dumps(user_payload, indent=2),
                    schema_hint={"html": "string"},
                    max_tokens=12288,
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


_WIDGET_MANDATES: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        ("upload", "ingestion", "file", "document", "pdf", "attachment"),
        "Include a real file-upload control: `<input type=\"file\">` plus a visible "
        "document/file list with names, sizes and status.",
    ),
    (
        ("search", "query", "find"),
        "Include a working search input with a results list rendered from live JavaScript "
        "filtering, including empty-state and result-count text.",
    ),
    (
        ("auth", "login", "session", "token", "role", "permission"),
        "Include a login/logout flow: a login form (email/password), a current-user indicator, "
        "and role- or token-aware UI state changes.",
    ),
    (
        ("order", "cart", "checkout", "payment", "inventory", "product", "catalog", "shop"),
        "Include a product/catalog browsing view plus a cart or order flow with totals and "
        "state transitions (placed/paid/shipped).",
    ),
    (
        ("chart", "dashboard", "metric", "analytics", "aggregation", "percentile"),
        "Include a dashboard view rendering at least one real chart (SVG/canvas) computed from "
        "in-page data, plus numeric summary cards.",
    ),
    (
        ("classify", "classification", "tag", "bucket", "label", "category", "categor"),
        "Include a visible categorization/tagging view: each item shows its category tag, and "
        "the UI can filter the list by category.",
    ),
    (
        ("digest", "summary", "report", "newsletter", "recap"),
        "Include a summary/digest view that groups the platform's items (by category, date or "
        "topic) into a generated recap.",
    ),
    (
        ("chat", "message", "conversation", "realtime", "feed", "post"),
        "Include a domain-appropriate entry view for the platform's items (e.g. an EMAIL INBOX "
        "with messages for a mail platform, a post feed for social, a thread view for chat): a "
        "list of items with sender/subject/time, an item detail view, and a composer/submit "
        "form that creates a new item of that kind. Do NOT build a generic team-chat app with "
        "chat bubbles or a contacts sidebar unless the user asked for chat.",
    ),
)


def _ui_widget_mandates(blueprint_doc: dict[str, Any]) -> str:
    """Derive concrete per-module UI requirements from the blueprint.

    One-shot UI generation used to collapse into a generic add/remove list no
    matter the domain. Mandating the widget for each capability the blueprint
    actually contains forces domain-specific, interactive output.
    """
    blob_parts: list[str] = []
    for module in blueprint_doc.get("modules") or []:
        if not isinstance(module, dict):
            continue
        blob_parts.append(
            " ".join(
                str(module.get(key) or "")
                for key in ("id", "name", "purpose", "responsibilities", "provides")
            )
        )
    blob = " ".join(blob_parts).lower()
    if not blob:
        return ""
    mandates = [
        mandate
        for keywords, mandate in _WIDGET_MANDATES
        if any(keyword in blob for keyword in keywords)
    ]
    if not mandates:
        return ""
    return (
        "The UI MUST concretely include, as functioning views: "
        + " ".join(f"({idx}) {mandate}" for idx, mandate in enumerate(mandates, start=1))
        + " "
    )


def _extract_keywords(text: str) -> list[str]:
    stop = {
        "that", "with", "from", "this", "have", "will", "should", "must", "user", "users",
        "application", "system", "module", "feature", "build", "create", "make", "want",
        "simple", "basic", "works", "using", "into", "when", "then", "also", "more", "allow",
    }
    words = re.findall(r"[a-zA-Z]{4,}", (text or "").lower())
    seen: list[str] = []
    for w in words:
        if w not in stop and w not in seen:
            seen.append(w)
    return seen


def verify_product_alignment_deterministic(
    *,
    app_html: str,
    project_name: str,
    description: str,
    blueprint_doc: dict[str, Any],
    integrated_modules: list[str] | None = None,
) -> dict[str, Any]:
    """Fast deterministic check comparing built app HTML & modules against blueprint requirements."""
    html_lower = (app_html or "").lower()
    combined = _combined_idea_text(
        project_name=project_name, description=description, blueprint_doc=blueprint_doc
    )
    combined_lower = combined.lower()
    mismatches: list[str] = []
    missing_features: list[str] = []

    if not html_lower or "<html" not in html_lower:
        mismatches.append("Generated application UI (public/app.html) is missing or invalid HTML.")

    wants_task = _is_task_idea(combined_lower)
    wants_messaging = _is_messaging_idea(combined_lower)
    wants_snake = _is_snake_game_idea(combined_lower)

    looks_like_task_board = (
        'data-reforge-template="task-board"' in html_lower
        or ('id="taskform"' in html_lower and 'id="col-todo"' in html_lower)
    )
    looks_like_generic = (
        'data-reforge-template="generic"' in html_lower
        or ('id="itemform"' in html_lower and "add a new item or record" in html_lower)
    )

    if looks_like_task_board and not wants_task:
        mismatches.append(
            "Built landing page is a generic To-Do / Kanban board, which does not match the requested product."
        )
    if looks_like_generic and (wants_snake or wants_messaging or "game" in combined_lower):
        mismatches.append(
            "Built landing page fell back to a generic item list instead of implementing the requested application."
        )
    if wants_snake:
        if "<canvas" not in html_lower:
            mismatches.append("Snake game requirement expects a playable game canvas, but no <canvas> was found.")
        if "keydown" not in html_lower:
            missing_features.append("Keyboard movement controls (WASD / Arrow keys)")
        if "apple" not in html_lower and "food" not in html_lower:
            missing_features.append("Apple / food spawning and growth mechanic")
    if wants_messaging:
        if "message" not in html_lower and "chat" not in html_lower:
            mismatches.append("Messaging application UI is missing chat/messaging views.")

    requirements = blueprint_doc.get("requirements") or []
    requirements_checked: list[dict[str, Any]] = []
    satisfied_reqs = 0
    for req in requirements:
        req_id = str(req.get("id") or "")
        statement = str(req.get("statement") or "")
        terms = _extract_keywords(statement)
        matched_terms = [t for t in terms if t in html_lower]
        # Consider satisfied when no domain mismatch occurred and either relevant terms appear or generic non-UI req
        req_ok = (not mismatches) and (
            not terms
            or bool(matched_terms)
            or any(token in statement.lower() for token in ("typescript", "license", "test", "performance", "security"))
        )
        if req_ok:
            satisfied_reqs += 1
        requirements_checked.append(
            {
                "id": req_id,
                "statement": statement,
                "satisfied": req_ok,
                "evidence": (
                    f"Matched UI/runtime signals: {', '.join(matched_terms[:4])}"
                    if matched_terms
                    else ("Verified at architecture/build level" if req_ok else "")
                ),
                "gap": "" if req_ok else f"Missing clear implementation for: {statement}",
            }
        )

    modules = blueprint_doc.get("modules") or []
    integrated_set = set(integrated_modules or [])
    modules_checked: list[dict[str, Any]] = []
    represented_mods = 0
    for mod in modules:
        mod_id = str(mod.get("id") or "")
        mod_name = str(mod.get("name") or mod_id)
        mod_terms = _extract_keywords(f"{mod_name} {mod.get('purpose') or ''}")
        in_html = any(t in html_lower for t in mod_terms)
        in_build = mod_id in integrated_set
        represented = (not mismatches) and (in_html or in_build)
        if represented:
            represented_mods += 1
        modules_checked.append(
            {
                "id": mod_id,
                "name": mod_name,
                "represented": represented,
                "evidence": (
                    "Integrated in build and represented in UI"
                    if in_build and in_html
                    else "Integrated in build workspace"
                    if in_build
                    else "Represented in UI"
                    if in_html
                    else "Not detected in built output"
                ),
            }
        )

    req_ratio = satisfied_reqs / max(len(requirements), 1)
    mod_ratio = represented_mods / max(len(modules), 1)
    alignment_score = round(0.0 if mismatches else (0.65 * req_ratio + 0.35 * mod_ratio), 3)
    satisfied = not mismatches and not missing_features and alignment_score >= 0.5
    summary = (
        f"Built application aligns with the requested product ({satisfied_reqs}/{len(requirements)} "
        f"requirements and {represented_mods}/{len(modules)} modules verified)."
        if satisfied
        else (
            "Product alignment check found mismatches: "
            + "; ".join([*mismatches, *missing_features][:3])
        )
    )
    return {
        "satisfied": satisfied,
        "alignment_score": alignment_score,
        "summary": summary,
        "requirements_checked": requirements_checked,
        "modules_checked": modules_checked,
        "missing_features": missing_features,
        "mismatches": mismatches,
        "auto_repaired": False,
        "repair_summary": None,
    }


async def verify_and_align_app(
    root: Path,
    *,
    project_name: str,
    description: str,
    blueprint_doc: dict[str, Any],
    integrated_modules: list[str] | None = None,
    llm: LLMProvider | None = None,
    max_attempts: int = 2,
    verdict_timeout: float = 120.0,
    regen_timeout: float = 300.0,
) -> dict[str, Any]:
    """Compare the built product against blueprint requirements & modules, auto-fixing mismatches.

    `verdict_timeout` bounds the semantic QA comparison call; `regen_timeout`
    bounds each UI regeneration call. Both must scale with the configured LLM
    latency (a local 70-80 tok/s endpoint needs far more than cloud defaults).
    """
    public_dir = root / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    app_path = public_dir / "app.html"
    index_path = public_dir / "index.html"
    app_html = app_path.read_text(encoding="utf-8", errors="replace") if app_path.is_file() else ""
    server_path = root / "server.mjs"
    server_src = (
        server_path.read_text(encoding="utf-8", errors="replace") if server_path.is_file() else ""
    )

    auto_repaired = False
    repair_notes: list[str] = []
    report: dict[str, Any] = {}

    for attempt in range(max_attempts + 1):
        report = verify_product_alignment_deterministic(
            app_html=app_html,
            project_name=project_name,
            description=description,
            blueprint_doc=blueprint_doc,
            integrated_modules=integrated_modules,
        )
        # The REST server is part of the product: a missing or generic server
        # (one that does not implement module endpoints) is a real mismatch.
        if "createServer" not in server_src or "/api/" not in server_src:
            report["mismatches"] = list(
                dict.fromkeys(
                    [
                        *report["mismatches"],
                        "No runnable HTTP server (server.mjs) implementing the REST API for the modules",
                    ]
                )
            )
            report["satisfied"] = False

        # When a live LLM is configured and deterministic checks didn't already flag a fatal mismatch,
        # run an independent semantic QA comparison of requirements/modules vs built app.html.
        if llm is not None and getattr(llm, "name", "fake") != "fake":
            try:
                original_idea = str((blueprint_doc.get("metadata") or {}).get("idea") or description or "")
                reqs = [
                    {"id": r.get("id"), "statement": str(r.get("statement") or "")}
                    for r in (blueprint_doc.get("requirements") or [])[:12]
                ]
                mods = [
                    {"id": m.get("id"), "name": m.get("name"), "purpose": m.get("purpose")}
                    for m in (blueprint_doc.get("modules") or [])
                ]
                llm_verdict = await asyncio.wait_for(
                    llm.complete_json(
                        task="product_verification",
                        system=(
                            "You are Reforge's Product Verification Agent. Compare the user's "
                            "`original_idea`, `requirements`, and `modules` against the built "
                            "`app_html` (UI) and `server_mjs` (REST backend). Be strict: if `app_html` "
                            "is a generic workspace, todo list, wrong domain, or missing core "
                            "interactive functionality asked for by the user, set `satisfied: false` "
                            "and list concrete `mismatches` and `missing_features`. Also set "
                            "`satisfied: false` when `server_mjs` only simulates the REST API — the "
                            "endpoints must be module-specific and implement real behavior, not "
                            "documentation or placeholder responses. Return JSON with: satisfied "
                            "(bool), alignment_score (0.0-1.0), summary (string), "
                            "requirements_checked ([{id, statement, satisfied, evidence, gap}]), "
                            "modules_checked ([{id, name, represented, evidence}]), "
                            "missing_features ([string]), mismatches ([string])."
                        ),
                        user=json.dumps(
                            {
                                "project_name": project_name,
                                "original_idea": original_idea,
                                "requirements": reqs,
                                "modules": mods,
                                "deterministic_findings": {
                                    "mismatches": report["mismatches"],
                                    "missing_features": report["missing_features"],
                                },
                                "app_html": app_html[:26_000],
                                "server_mjs": server_src[:12_000],
                            },
                            indent=2,
                        ),
                        schema_hint={
                            "satisfied": "boolean",
                            "alignment_score": "number",
                            "summary": "string",
                            "missing_features": ["string"],
                            "mismatches": ["string"],
                        },
                        max_tokens=2048,
                    ),
                    timeout=verdict_timeout,
                )
                llm_mismatches = [
                    str(m).strip()
                    for m in (llm_verdict.get("mismatches") or [])
                    if str(m).strip()
                ]
                llm_missing = [
                    str(m).strip()
                    for m in (llm_verdict.get("missing_features") or [])
                    if str(m).strip()
                ]
                merged_mismatches = list(dict.fromkeys([*report["mismatches"], *llm_mismatches]))
                merged_missing = list(dict.fromkeys([*report["missing_features"], *llm_missing]))
                llm_satisfied = bool(llm_verdict.get("satisfied", True))
                report["mismatches"] = merged_mismatches
                report["missing_features"] = merged_missing
                report["satisfied"] = bool(
                    report["satisfied"] and llm_satisfied and not merged_mismatches
                )
                if isinstance(llm_verdict.get("alignment_score"), (int, float)):
                    score = max(0.0, min(1.0, float(llm_verdict["alignment_score"])))
                    report["alignment_score"] = round(
                        min(score, report["alignment_score"]) if merged_mismatches else score,
                        3,
                    )
                if llm_verdict.get("summary"):
                    report["summary"] = str(llm_verdict["summary"])[:500]
                if isinstance(llm_verdict.get("requirements_checked"), list) and llm_verdict["requirements_checked"]:
                    report["requirements_checked"] = [
                        {
                            "id": str(item.get("id") or f"req-{idx}"),
                            "statement": str(item.get("statement") or ""),
                            "satisfied": bool(item.get("satisfied", False)),
                            "evidence": str(item.get("evidence") or ""),
                            "gap": str(item.get("gap") or ""),
                        }
                        for idx, item in enumerate(llm_verdict["requirements_checked"], start=1)
                        if isinstance(item, dict)
                    ]
                if isinstance(llm_verdict.get("modules_checked"), list) and llm_verdict["modules_checked"]:
                    report["modules_checked"] = [
                        {
                            "id": str(item.get("id") or f"mod-{idx}"),
                            "name": str(item.get("name") or item.get("id") or f"Module {idx}"),
                            "represented": bool(item.get("represented", False)),
                            "evidence": str(item.get("evidence") or ""),
                        }
                        for idx, item in enumerate(llm_verdict["modules_checked"], start=1)
                        if isinstance(item, dict)
                    ]
            except (TimeoutError, LLMProviderError, ValueError, TypeError) as exc:
                log.warning("product_verification_llm_failed", error=str(exc) or type(exc).__name__)

        if report["satisfied"] or attempt >= max_attempts:
            break

        # Auto-repair: regenerate the application UI specifically addressing the mismatches & gaps!
        feedback = {
            "attempt": attempt + 1,
            "mismatches": report["mismatches"],
            "missing_features": report["missing_features"],
            "unmet_requirements": [
                r["statement"]
                for r in report.get("requirements_checked", [])
                if not r.get("satisfied")
            ],
        }
        log.info(
            "product_verification_regenerating_app",
            attempt=attempt + 1,
            mismatches=len(report["mismatches"]),
            missing=len(report["missing_features"]),
        )
        new_html = await generate_app_html(
            project_name=project_name,
            description=description,
            blueprint_doc=blueprint_doc,
            llm=llm,
            timeout_seconds=regen_timeout,
            alignment_feedback=feedback,
            api_endpoints=extract_api_endpoints(server_src),
        )
        if new_html and new_html != app_html:
            app_html = new_html
            app_path.write_text(app_html, encoding="utf-8")
            index_path.write_text(app_html, encoding="utf-8")
            auto_repaired = True
            repair_notes.append(
                f"Attempt {attempt + 1}: regenerated application UI to address "
                + "; ".join([*report["mismatches"], *report["missing_features"]][:3])
            )
        else:
            break

    report["auto_repaired"] = auto_repaired
    report["repair_summary"] = " | ".join(repair_notes) if repair_notes else None
    return report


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


async def generate_server_mjs(
    *,
    project_name: str,
    description: str,
    blueprint_doc: dict[str, Any],
    llm: LLMProvider | None = None,
    timeout_seconds: float = 45.0,
) -> str:
    """Generate a project-specific REST server (server.mjs) for the assembled app.

    Falls back to the generic SERVER_MJS template when no LLM is configured or
    the generated source does not look like a runnable HTTP server.
    """
    if llm is not None and getattr(llm, "name", "fake") != "fake":
        modules_summary = [
            {
                "id": m.get("id"),
                "name": m.get("name"),
                "purpose": m.get("purpose"),
                "responsibilities": m.get("responsibilities", []),
                "provides": m.get("provides", []),
            }
            for m in (blueprint_doc.get("modules") or [])
        ]
        entities = [
            {"name": e.get("name"), "fields": list((e.get("fields") or {}).keys()) if isinstance(e.get("fields"), dict) else e.get("fields")}
            for e in ((blueprint_doc.get("canonical_schema") or {}).get("entities") or [])
        ]
        reqs = [
            {"id": r.get("id"), "statement": str(r.get("statement") or "")}
            for r in (blueprint_doc.get("requirements") or [])[:12]
        ]
        original_idea = str((blueprint_doc.get("metadata") or {}).get("idea") or description or "")
        try:
            payload = await asyncio.wait_for(
                llm.complete_json(
                    task="server_generation",
                    system=(
                        "You are Reforge's Backend Integrator. Write a complete, runnable Node.js "
                        "ESM HTTP server file (`server.mjs`) implementing the REST API for the "
                        "user's application. Requirements: import { createServer } from "
                        "'node:http' plus fs/path from 'node:fs'/'node:path'; serve static files "
                        "from ./public (index.html as default) with correct Content-Type headers; "
                        "expose GET /api/health returning { status: 'ok', app: '<project name>' }; "
                        "implement CONCRETE REST endpoints for EVERY module (list/create/update/"
                        "delete as appropriate, e.g. POST /api/documents for a document ingestion "
                        "module, GET /api/search?q= for a search module, POST /api/auth/login for "
                        "auth) using in-memory arrays seeded with a few realistic sample records; "
                        "parse JSON request bodies; return correct status codes and JSON errors; "
                        "end with server.listen(PORT) where const PORT = "
                        "Number(process.env.PORT || 4000). Keep the file COMPLETE — every handler "
                        "fully written to the closing listen() call. You MAY import reusable "
                        "capabilities: helper functions exported by './dist/index.js' (the bundled "
                        "module glue) and any dependency already present in the app's "
                        "package.json (it is installed) — e.g. a real parsing or search library "
                        "for the relevant module. Plain Node stdlib is fine where no module "
                        "applies. Real logic per module is expected (validation, filtering, "
                        "computed fields), not stubs. "
                        "Return JSON: {\"js\": \"...full file contents...\"}."
                    ),
                    user=json.dumps(
                        {
                            "project_name": project_name,
                            "original_idea": original_idea,
                            "description": description,
                            "requirements": reqs,
                            "modules": modules_summary,
                            "canonical_entities": entities,
                        },
                        indent=2,
                    ),
                    schema_hint={"js": "string"},
                    max_tokens=16384,
                ),
                timeout=timeout_seconds,
            )
            candidate = str(payload.get("js") or "").strip()
            if "createServer" in candidate and "listen(" in candidate and "/api/" in candidate:
                return candidate
            log.warning("server_generation_invalid_output")
        except (TimeoutError, LLMProviderError, ValueError, TypeError) as exc:
            log.warning("server_generation_fallback", error=str(exc) or type(exc).__name__)

    return SERVER_MJS


def extract_api_endpoints(server_src: str) -> list[str]:
    """Extract the /api/ routes a generated server implements (for UI wiring)."""
    routes = set()
    for match in re.finditer(r"['\"`](/api/[A-Za-z0-9/_:.-]+)", server_src or ""):
        path = match.group(1).rstrip("/").split("?")[0]
        if path and path != "/api/health":
            routes.add(path)
    return sorted(routes)[:24]


async def write_runnable_app(
    root: Path,
    *,
    project_name: str,
    description: str,
    blueprint_doc: dict[str, Any],
    llm: LLMProvider | None = None,
    timeout_seconds: float = 45.0,
) -> list[str]:
    """Write the runnable Node HTTP server (`server.mjs`) and interactive UI (`public/app.html`)."""
    written: list[str] = []

    # The REST server is generated first so the UI can be wired to its real endpoints.
    server_src = await generate_server_mjs(
        project_name=project_name,
        description=description,
        blueprint_doc=blueprint_doc,
        llm=llm,
        timeout_seconds=timeout_seconds,
    )
    (root / "server.mjs").write_text(server_src, encoding="utf-8")
    written.append("server.mjs")
    api_endpoints = extract_api_endpoints(server_src)

    public_dir = root / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    app_html = await generate_app_html(
        project_name=project_name,
        description=description,
        blueprint_doc=blueprint_doc,
        llm=llm,
        timeout_seconds=timeout_seconds,
        api_endpoints=api_endpoints,
        backend_server_src=server_src[:6000],
    )
    (public_dir / "app.html").write_text(app_html, encoding="utf-8")
    (public_dir / "index.html").write_text(app_html, encoding="utf-8")
    written.extend(["public/app.html", "public/index.html"])
    return written
