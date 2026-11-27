import {
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type FormEvent,
} from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  ChevronDown,
  Code2,
  Download,
  Ellipsis,
  FileText,
  Hash,
  MessageSquare,
  Monitor,
  Plus,
  Search,
  Send,
  Smartphone,
  Sparkles,
  Users,
  X,
} from "lucide-react";
import { useDemo } from "../context";
import { downloadSource } from "../downloads";
import { Badge, Button, IconButton, PageTitle } from "../components/ui";

type ChatEntry = { role: "user" | "agent"; text: string; changed?: boolean };
export function Preview() {
  const { navigate, notify, projectName } = useDemo();
  const [mobile, setMobile] = useState(false);
  const [device, setDevice] = useState("Pixel 8");
  const [channel, setChannel] = useState("design-room");
  const [draft, setDraft] = useState("");
  const [conversation, setConversation] = useState<
    { author: string; text: string; time: string }[]
  >([
    {
      author: "Jamie Chen",
      text: "I pulled together the first concepts. The team messenger is starting to feel like us.",
      time: "10:42",
    },
    {
      author: "Alex Harper",
      text: "Love this direction. Let’s keep it simple, clear, and a little unexpected.",
      time: "10:44",
    },
  ]);
  const [prompt, setPrompt] = useState("");
  const [history, setHistory] = useState<ChatEntry[]>([
    {
      role: "agent",
      text: "Your idea has a home. Try a mint accent or add a conversation search to see this preview change.",
    },
  ]);
  const [editing, setEditing] = useState(false);
  const [mint, setMint] = useState(false);
  const [hasSearch, setHasSearch] = useState(false);
  const [chatSearch, setChatSearch] = useState("");
  const [drawer, setDrawer] = useState(false);
  const editTimer = useRef<ReturnType<typeof setTimeout> | undefined>(
    undefined,
  );
  useEffect(() => () => clearTimeout(editTimer.current), []);
  function sendMessage(event: FormEvent) {
    event.preventDefault();
    if (!draft.trim()) return;
    setConversation([
      ...conversation,
      { author: "Alex Harper", text: draft.trim(), time: "Now" },
    ]);
    setDraft("");
    notify("Message added to the local preview. No network message was sent.");
  }
  function edit(instruction = prompt) {
    if (!instruction.trim() || editing) return;
    setPrompt("");
    setHistory((h) => [...h, { role: "user", text: instruction }]);
    setEditing(true);
    editTimer.current = setTimeout(() => {
      const lower = instruction.toLowerCase();
      const supported = /mint|green|search|reset/.test(lower);
      if (/mint|green/.test(lower)) setMint(true);
      if (/search/.test(lower)) setHasSearch(true);
      if (/reset/.test(lower)) {
        setMint(false);
        setHasSearch(false);
      }
      setHistory((h) => [
        ...h,
        {
          role: "agent",
          changed: supported,
          text: supported
            ? /search/.test(lower)
              ? "A conversation search is now visible. Try a name or a word from a message."
              : /reset/.test(lower)
                ? "The original preview styling has been restored."
                : "Done. A fresh mint accent is now applied to your application preview."
            : "This design prototype supports “mint accent”, “add search”, and “reset”. Full agent customization connects after a design is chosen.",
        },
      ]);
      setEditing(false);
      notify(
        supported
          ? "Preview updated. You can reset it at any time."
          : "Try one of the supported preview edits.",
      );
    }, 800);
  }
  const visibleMessages = conversation.filter((m) =>
    `${m.author} ${m.text}`.toLowerCase().includes(chatSearch.toLowerCase()),
  );
  return (
    <>
      <PageTitle
        title="Your idea, with a life of its own."
        description="Look around. Try it out. Make it feel a little more like you."
      >
        <Badge kind="accent">Local interactive preview</Badge>
        <Button
          variant="secondary"
          icon={Code2}
          onClick={() => navigate("explorer")}
        >
          Source
        </Button>
        <Button
          icon={Download}
          onClick={() => {
            void downloadSource()
              .then(() => notify("Sample source archive downloaded."))
              .catch(() =>
                notify("Sample download unavailable. Try again.", "error"),
              );
          }}
        >
          Sample source
        </Button>
      </PageTitle>
      <section className="preview-workspace">
        <div className="preview-toolbar">
          <div
            className="preview-modes"
            role="group"
            aria-label="Preview device"
          >
            <button
              type="button"
              className={!mobile ? "active" : ""}
              aria-pressed={!mobile}
              onClick={() => setMobile(false)}
            >
              <Monitor size={15} />
              Desktop
            </button>
            <button
              type="button"
              className={mobile ? "active" : ""}
              aria-pressed={mobile}
              onClick={() => setMobile(true)}
            >
              <Smartphone size={15} />
              Mobile
            </button>
          </div>
          <div className="preview-address">
            <span />
            {projectName.toLowerCase().replaceAll(" ", "-")}.preview{" "}
            <Check size={12} />
          </div>
          {mobile ? (
            <label className="device-select">
              <span className="sr-only">Phone device</span>
              <select
                value={device}
                onChange={(e) => setDevice(e.target.value)}
              >
                <option>Pixel 8</option>
                <option>iPhone 15</option>
              </select>
              <ChevronDown size={13} />
            </label>
          ) : (
            <span className="preview-hint">Changes stay in this prototype</span>
          )}
        </div>
        <div className="preview-split">
          <div className={`app-preview-stage ${mobile ? "is-mobile" : ""}`}>
            <div
              className={`messenger ${mobile ? "phone-frame" : ""}`}
              style={
                {
                  "--messenger-accent": mint ? "#246450" : "#4d42a6",
                  "--messenger-tint": mint ? "#e4f2eb" : "#eeecf8",
                } as CSSProperties
              }
            >
              <aside
                className={`messenger-sidebar ${drawer ? "mobile-open" : ""}`}
              >
                <div className="messenger-logo">
                  <span>
                    <MessageSquare size={19} />
                  </span>
                  <strong>
                    Gather<span>.</span>
                  </strong>
                  {mobile && (
                    <IconButton
                      icon={X}
                      label="Close conversations"
                      onClick={() => setDrawer(false)}
                    />
                  )}
                </div>
                <div className="messenger-workspace">
                  <span className="messenger-workspace-icon">S</span>
                  <span>
                    The Studio<small>A space for good ideas</small>
                  </span>
                  <ChevronDown size={12} />
                </div>
                <div className="channel-heading">
                  Your conversations
                  <IconButton
                    icon={Plus}
                    label="Create sample conversation"
                    onClick={() => {
                      setChannel("new-ideas");
                      setDrawer(false);
                      notify("Sample conversation “new-ideas” opened.");
                    }}
                  />
                </div>
                {["general", "design-room", "new-ideas"].map((name) => (
                  <button
                    type="button"
                    className={channel === name ? "active" : ""}
                    key={name}
                    onClick={() => {
                      setChannel(name);
                      setDrawer(false);
                    }}
                  >
                    <Hash size={15} />
                    {name}
                    {name === "design-room" && <span>2</span>}
                  </button>
                ))}
                <div className="channel-heading">
                  People
                  <Users size={13} />
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setChannel("jamie-chen");
                    setDrawer(false);
                  }}
                >
                  <span className="person-dot" />
                  Jamie Chen
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setChannel("morgan-lee");
                    setDrawer(false);
                  }}
                >
                  <span className="person-dot away" />
                  Morgan Lee
                </button>
                <div className="messenger-user">
                  <span className="avatar">AH</span>
                  <span>
                    Alex Harper<small>Here to create</small>
                  </span>
                  <span className="person-dot" />
                </div>
              </aside>
              <div className="messenger-main">
                <div className="conversation-header">
                  {mobile && (
                    <IconButton
                      icon={ArrowLeft}
                      label="Show conversations"
                      onClick={() => setDrawer(true)}
                    />
                  )}
                  <div>
                    <strong>
                      <Hash size={17} />
                      {channel}
                    </strong>
                    <small>A little space for the bigger picture.</small>
                  </div>
                  <IconButton
                    icon={Ellipsis}
                    label="Conversation details"
                    onClick={() =>
                      notify(
                        "Sample conversation: 3 members. Messages are stored only in this preview.",
                      )
                    }
                  />
                </div>
                {hasSearch && (
                  <label className="message-search">
                    <Search size={14} />
                    <input
                      aria-label="Search preview messages"
                      placeholder="Search this conversation…"
                      value={chatSearch}
                      onChange={(e) => setChatSearch(e.target.value)}
                    />
                  </label>
                )}
                <div className="conversation-body">
                  <div className="conversation-day">Today</div>
                  {visibleMessages.map((message, i) => (
                    <div className="message-row" key={`${message.time}-${i}`}>
                      <span
                        className={`message-avatar ${message.author.startsWith("Jamie") ? "jamie" : ""}`}
                      >
                        {message.author.startsWith("Jamie") ? "JC" : "AH"}
                      </span>
                      <div>
                        <div className="message-author">
                          {message.author}
                          <time>{message.time}</time>
                        </div>
                        <p>{message.text}</p>
                        {i === 0 && (
                          <button
                            type="button"
                            className="attachment-preview"
                            onClick={() =>
                              notify(
                                "Attachment preview: a sample concept document. No file was uploaded.",
                              )
                            }
                          >
                            <FileText size={23} />
                            <span>
                              first-thoughts.pdf
                              <small>Concept notes · Sample attachment</small>
                            </span>
                            <ArrowRight size={13} />
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                  {!visibleMessages.length && (
                    <p className="no-messages">
                      No messages match this search.
                    </p>
                  )}
                  <div className="conversation-welcome">
                    <Sparkles size={17} />
                    <span>Good things take a conversation.</span>
                  </div>
                </div>
                <form className="message-composer" onSubmit={sendMessage}>
                  <input
                    aria-label="Write a preview message"
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                    placeholder={`Message #${channel}`}
                  />
                  <button
                    type="submit"
                    disabled={!draft.trim()}
                    aria-label="Send preview message"
                  >
                    <Send size={16} />
                  </button>
                </form>
              </div>
            </div>
          </div>
          <aside className="agent-panel">
            <div className="agent-heading">
              <span className="agent-mark">
                <Sparkles size={18} />
              </span>
              <div>
                <h2>Make it yours.</h2>
                <span>Your creative co-pilot</span>
              </div>
              <span className="agent-ready-dot" />
            </div>
            <div className="agent-history" aria-live="polite">
              {history.map((entry, i) => (
                <div className={`agent-message ${entry.role}`} key={i}>
                  <span>
                    {entry.role === "agent" ? (
                      <>
                        <Sparkles size={12} />
                        Reforge
                      </>
                    ) : (
                      "You"
                    )}
                  </span>
                  <p>{entry.text}</p>
                  {entry.role === "agent" && entry.changed && (
                    <small>
                      <Check size={12} />
                      Local preview updated
                    </small>
                  )}
                </div>
              ))}
              {editing && (
                <div className="agent-thinking">
                  <span />
                  <span />
                  <span />
                  Shaping your changes…
                </div>
              )}
            </div>
            <div className="agent-suggestions">
              <button
                type="button"
                onClick={() => edit("Use a mint accent")}
                disabled={editing}
              >
                <Sparkles size={12} />
                Mint accent
              </button>
              <button
                type="button"
                onClick={() => edit("Add conversation search")}
                disabled={editing}
              >
                <Search size={12} />
                Add search
              </button>
              <button
                type="button"
                onClick={() => edit("Reset preview")}
                disabled={editing}
              >
                Reset
              </button>
            </div>
            <form
              className="agent-composer"
              onSubmit={(e) => {
                e.preventDefault();
                edit();
              }}
            >
              <textarea
                aria-label="Describe a preview change"
                placeholder="A small change. A fresh possibility…"
                rows={2}
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
              />
              <div>
                <small>Sample edits · No AI call</small>
                <button
                  type="submit"
                  aria-label="Apply preview change"
                  disabled={!prompt.trim() || editing}
                >
                  <ArrowRight size={16} />
                </button>
              </div>
            </form>
            <p className="agent-footer">
              <Check size={11} />
              You can always change your mind.
            </p>
          </aside>
        </div>
      </section>
    </>
  );
}
