import { useState } from "react";
import LoginPage from "./pages/LoginPage";
import ChatPage from "./pages/ChatPage";

const API_BASE =
  import.meta.env.VITE_API_BASE ?? (import.meta.env.DEV ? "http://127.0.0.1:8000" : "");

export default function App() {
  const [user, setUser] = useState(null);

  if (!user) {
    return <LoginPage apiBase={API_BASE} onLogin={setUser} />;
  }

  return <ChatPage apiBase={API_BASE} user={user} onLogout={() => setUser(null)} />;
}
