import { useEffect, useState } from "react";

const SUGGESTIONS = [
  "When is my next session?",
  "What's left on the roadmap?",
  "Show recent progress logs",
  "How long is a mentor session?",
];

export default function ChatPage({ apiBase, user, onLogout }) {
  const [messages, setMessages] = useState([
    {
      role: "assistant",
      text: `Hi ${user.name}! I'm your Alcovia assistant (signed in as ${user.caller_id}, ${user.role}). Ask me about sessions, roadmaps, progress, FAQs, or ask me to reschedule or escalate to a coach.`,
      toolCalls: [],
    },
  ]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [liveSteps, setLiveSteps] = useState([]);
  const [coachTasks, setCoachTasks] = useState([]);

  async function fetchCoachTasks() {
    if (user.role !== "coach") return;
    try {
      const res = await fetch(
        `${apiBase}/coach/tasks?caller_id=${encodeURIComponent(user.caller_id)}&role=${encodeURIComponent(user.role)}`
      );
      const data = await res.json();
      if (data.ok) setCoachTasks(data.tasks || []);
    } catch {
      // ignore
    }
  }

  useEffect(() => {
    fetchCoachTasks();
  }, [user.caller_id, user.role]);

  async function sendMessage(textToSend) {
    const trimmed = (textToSend ?? input).trim();
    if (!trimmed || loading) return;

    const history = messages.map((m) => ({
      role: m.role === "user" ? "user" : "model",
      text: m.text,
    }));

    setMessages((prev) => [...prev, { role: "user", text: trimmed, toolCalls: [] }]);
    if (!textToSend) setInput("");
    setLoading(true);
    setLiveSteps(["Connecting..."]);

    try {
      const res = await fetch(`${apiBase}/chat/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          caller_id: user.caller_id,
          role: user.role,
          message: trimmed,
          history,
        }),
      });

      if (!res.ok || !res.body) {
        throw new Error("Stream failed");
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const frames = buffer.split("\n\n");
        buffer = frames.pop() || "";

        for (const frame of frames) {
          let eventName = "message";
          let dataStr = "";
          for (const line of frame.split("\n")) {
            if (line.startsWith("event:")) eventName = line.slice(6).trim();
            else if (line.startsWith("data:")) dataStr += line.slice(5).trim();
          }
          if (!dataStr) continue;
          const payload = JSON.parse(dataStr);

          if (eventName === "status") {
            setLiveSteps((prev) => [...prev, payload.message]);
          } else if (eventName === "tool_call") {
            setLiveSteps((prev) => [...prev, `Calling ${payload.tool}(${JSON.stringify(payload.args)})...`]);
          } else if (eventName === "tool_result") {
            setLiveSteps((prev) => [...prev, `${payload.tool} -> ${payload.ok ? "ok" : "error"}`]);
          } else if (eventName === "done") {
            setMessages((prev) => [
              ...prev,
              {
                role: "assistant",
                text: payload.reply,
                toolCalls: payload.tool_calls || [],
              },
            ]);
          } else if (eventName === "error") {
            setMessages((prev) => [
              ...prev,
              { role: "assistant", text: `Error: ${payload.message}`, toolCalls: [] },
            ]);
          }
        }
      }
    } catch {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", text: "Failed to reach backend server.", toolCalls: [] },
      ]);
    } finally {
      setLoading(false);
      setLiveSteps([]);
    }
  }

  async function handleReset() {
    await fetch(`${apiBase}/reset`, { method: "POST" });
    setMessages((prev) => [
      ...prev,
      { role: "assistant", text: "Dataset and action log have been reset.", toolCalls: [] },
    ]);
  }

  return (
    <div className="min-h-screen flex flex-col bg-slate-50">
      <header className="bg-white border-b border-slate-200 px-6 py-3 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <span className="font-bold text-slate-900 text-lg">Alcovia Assistant</span>
          <span className="text-xs px-2.5 py-1 rounded-full bg-indigo-50 text-indigo-700 font-semibold">
            {user.name} · {user.caller_id} ({user.role})
          </span>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={handleReset}
            className="text-xs px-3 py-1.5 rounded-lg border border-slate-300 hover:bg-slate-100 text-slate-700 font-medium cursor-pointer"
          >
            Reset Data
          </button>
          <button
            onClick={onLogout}
            className="text-xs px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white font-medium cursor-pointer"
          >
            Sign Out
          </button>
        </div>
      </header>

      <main
        className={`flex-1 w-full mx-auto p-4 flex gap-4 ${
          user.role === "coach" ? "max-w-6xl flex-col lg:flex-row" : "max-w-4xl flex-col"
        }`}
      >
        <div className="flex-1 flex flex-col gap-4 min-w-0">
        <div className="flex flex-wrap gap-2">
          {SUGGESTIONS.map((s) => (
            <button
              key={s}
              onClick={() => sendMessage(s)}
              className="text-xs px-3 py-1.5 rounded-full bg-white border border-slate-200 hover:border-indigo-300 hover:text-indigo-700 text-slate-600 transition cursor-pointer"
            >
              {s}
            </button>
          ))}
        </div>

        <div className="flex-1 bg-white rounded-2xl border border-slate-200 shadow-sm p-4 overflow-y-auto space-y-4 min-h-[420px]">
          {messages.map((msg, idx) => (
            <div key={idx} className={`flex flex-col ${msg.role === "user" ? "items-end" : "items-start"}`}>
              <div
                className={`max-w-[82%] rounded-2xl px-4 py-2.5 text-sm whitespace-pre-wrap ${
                  msg.role === "user"
                    ? "bg-indigo-600 text-white"
                    : "bg-slate-100 text-slate-800"
                }`}
              >
                {msg.text}
              </div>

              {msg.toolCalls && msg.toolCalls.length > 0 && (
                <details className="mt-1.5 max-w-[82%] text-xs bg-slate-50 border border-slate-200 rounded-lg px-3 py-2 text-slate-600">
                  <summary className="cursor-pointer font-medium text-indigo-700">
                    Tools called ({msg.toolCalls.length}): {msg.toolCalls.map((t) => t.tool).join(", ")}
                  </summary>
                  <pre className="mt-2 overflow-x-auto text-[11px] bg-slate-900 text-slate-100 p-2 rounded">
                    {JSON.stringify(msg.toolCalls, null, 2)}
                  </pre>
                </details>
              )}
            </div>
          ))}

          {loading && (
            <div className="rounded-xl bg-indigo-50 border border-indigo-100 px-3.5 py-2.5 text-xs text-indigo-800 space-y-1">
              <div className="font-semibold">Working...</div>
              {liveSteps.map((step, i) => (
                <div key={i} className="font-mono text-[11px] text-indigo-700">
                  • {step}
                </div>
              ))}
            </div>
          )}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendMessage();
          }}
          className="flex gap-2"
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask a question or request an action..."
            className="flex-1 rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
          />
          <button
            type="submit"
            disabled={loading || !input.trim()}
            className="rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white font-semibold px-5 py-2.5 text-sm transition cursor-pointer"
          >
            Send
          </button>
        </form>
        </div>

        {user.role === "coach" && (
          <aside className="w-full lg:w-80 shrink-0 lg:order-first bg-amber-50 border border-amber-200 rounded-2xl p-4 h-fit">
            <div className="flex items-center justify-between mb-3">
              <h2 className="text-sm font-semibold text-amber-900">
                Escalated Coach Tasks ({coachTasks.length})
              </h2>
              <span className="text-[11px] px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 font-medium">
                Read-only
              </span>
            </div>
            {coachTasks.length === 0 ? (
              <p className="text-xs text-amber-700">No escalations yet.</p>
            ) : (
              <div className="space-y-2.5">
                {coachTasks.map((t) => (
                  <div key={t.task_id} className="bg-white border border-amber-200 rounded-lg p-3 text-xs">
                    <div className="font-semibold text-slate-900">
                      {t.task_id} · {t.student_id} · {t.reason}
                    </div>
                    <div className="text-slate-600 mt-1">{t.summary}</div>
                  </div>
                ))}
              </div>
            )}
          </aside>
        )}
      </main>
    </div>
  );
}
