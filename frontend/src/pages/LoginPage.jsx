import { useState } from "react";

const QUICK_ACCOUNTS = [
  { label: "Parent (P001)", caller_id: "P001", role: "parent" },
  { label: "Teen (ST001)", caller_id: "ST001", role: "teen" },
  { label: "Coach (C01)", caller_id: "C01", role: "coach" },
];

export default function LoginPage({ apiBase, onLogin }) {
  const [role, setRole] = useState("parent");
  const [callerId, setCallerId] = useState("P001");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await fetch(`${apiBase}/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ caller_id: callerId.trim(), role }),
      });
      const data = await res.json();
      if (!data.ok) {
        setError(data.error?.message || "Invalid caller ID or role.");
        return;
      }
      onLogin(data.user);
    } catch {
      setError("Could not reach backend server at " + apiBase);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-slate-900 via-indigo-950 to-slate-900 p-4">
      <div className="w-full max-w-md bg-white rounded-2xl shadow-xl border border-slate-200 p-8">
        <div className="mb-6">
          <span className="inline-block px-2.5 py-1 text-xs font-semibold rounded-full bg-indigo-50 text-indigo-700 mb-2">
            Alcovia AI Assistant
          </span>
          <h1 className="text-2xl font-bold text-slate-900">Sign in to continue</h1>
          <p className="text-sm text-slate-500 mt-1">
            Authenticate with your ID from built-in database to chat with Alcovia AI Assistant.
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1">Role</label>
            <select
              value={role}
              onChange={(e) => setRole(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
            >
              <option value="parent">Parent</option>
              <option value="teen">Teen</option>
              <option value="coach">Coach</option>
            </select>
          </div>

          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1">Caller ID</label>
            <input
              type="text"
              value={callerId}
              onChange={(e) => setCallerId(e.target.value)}
              placeholder="e.g. P001, ST001, C01"
              required
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
            />
          </div>

          {error && (
            <div className="rounded-lg bg-red-50 border border-red-200 px-3 py-2 text-sm text-red-700">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white font-semibold py-2.5 text-sm transition cursor-pointer"
          >
            {loading ? "Signing in..." : "Sign In"}
          </button>
        </form>

        <div className="mt-6 pt-5 border-t border-slate-200">
          <p className="text-xs font-medium text-slate-500 mb-2">Quick fill sample IDs:</p>
          <div className="flex flex-wrap gap-2">
            {QUICK_ACCOUNTS.map((acc) => (
              <button
                key={acc.caller_id}
                type="button"
                onClick={() => {
                  setCallerId(acc.caller_id);
                  setRole(acc.role);
                  setError("");
                }}
                className="text-xs px-2.5 py-1.5 rounded-md bg-slate-100 hover:bg-slate-200 text-slate-700 font-medium cursor-pointer"
              >
                {acc.label}
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
