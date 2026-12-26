import { useEffect, useRef, useState } from "react";
import "./App.css";

const BACKEND = "https://krikbuzz-backend-dnyo.onrender.com";
const API = BACKEND + "/api";
const matchId = "demo";

export default function App() {
  const [match, setMatch] = useState(null);
  const [balls, setBalls] = useState([]);
  const [messages, setMessages] = useState([]);
  const [leaderboard, setLeaderboard] = useState([]);
  const [token, setToken] = useState(localStorage.getItem("token") || "");
  const [mode, setMode] = useState("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [notice, setNotice] = useState("");
  const [connected, setConnected] = useState(false);
  const lastSeq = useRef(0);

  async function request(path, method = "GET", body, auth = token) {
    const response = await fetch(API + path, {
      method,
      headers: {
        "Content-Type": "application/json",
        ...(auth ? { Authorization: `Bearer ${auth}` } : {})
      },
      body: body ? JSON.stringify(body) : undefined
    });

    const data = await response.json();

    if (!response.ok) {
      throw new Error(
        typeof data.detail === "string"
          ? data.detail
          : "Request failed"
      );
    }

    return data;
  }

  async function loadMatch() {
    const matches = await request("/matches");
    setMatch(matches.find(item => item.id === matchId) || null);
  }

  async function loadLeaderboard() {
    const data = await request(`/matches/${matchId}/leaderboard`);
    setLeaderboard(data);
  }

  function addBall(ball) {
    lastSeq.current = Math.max(lastSeq.current, ball.seq);

    setBalls(previous => {
      if (previous.some(item => item.seq === ball.seq)) {
        return previous;
      }
      return [...previous, ball].sort((a, b) => a.seq - b.seq);
    });

    if (ball.score !== undefined) {
      setMatch(previous => previous ? {
        ...previous,
        score: ball.score,
        wickets: ball.wickets,
        overs: ball.overs,
        status: ball.status
      } : previous);
    }
  }

  function addMessage(chat) {
    setMessages(previous => {
      if (previous.some(item => item.id === chat.id)) {
        return previous;
      }
      return [...previous, chat].sort((a, b) => a.id - b.id);
    });
  }

  useEffect(() => {
    let active = true;
    let socket;
    let retry;

    async function connect() {
      try {
        await loadMatch();

        const [history, chats, ranking] = await Promise.all([
          request(`/matches/${matchId}/balls`),
          request(`/matches/${matchId}/chat`),
          request(`/matches/${matchId}/leaderboard`)
        ]);

        if (!active) return;

        history.forEach(addBall);
        chats.forEach(addMessage);
        setLeaderboard(ranking);

        const protocol = location.protocol === "https:" ? "wss" : "ws";

        socket = new WebSocket(
          `${BACKEND.replace("https://", "wss://")}/ws?matchId=${matchId}&since=${lastSeq.current}`
        );

        socket.onopen = () => setConnected(true);

        socket.onmessage = event => {
          const data = JSON.parse(event.data);

          if (data.type === "ball") {
            addBall(data);
            loadLeaderboard().catch(() => {});
          }

          if (data.type === "chat") {
            addMessage(data);
          }
        };

        socket.onclose = () => {
          setConnected(false);

          if (active) {
            retry = setTimeout(connect, 3000);
          }
        };

        socket.onerror = () => socket.close();
      } catch (error) {
        if (active) {
          setNotice(error.message);
          retry = setTimeout(connect, 3000);
        }
      }
    }

    connect();

    return () => {
      active = false;
      clearTimeout(retry);
      socket?.close();
    };
  }, []);

  async function authenticate(event) {
    event.preventDefault();

    try {
      if (mode === "signup") {
        await request("/auth/signup", "POST", {
          name,
          email,
          password
        });

        setMode("login");
        setNotice("Account created. Please log in.");
        return;
      }

      const data = await request("/auth/login", "POST", {
        email,
        password
      });

      const accessToken = data.access_token || data.token;

      if (!accessToken) {
        throw new Error("Login succeeded, but no token was returned.");
      }

      localStorage.setItem("token", accessToken);
      setToken(accessToken);
      setNotice("Login successful!");
    } catch (error) {
      setNotice(error.message);
    }
  }

  async function predict(runs) {
    try {
      const data = await request(
        `/matches/${matchId}/predictions`,
        "POST",
        { predicted_runs: runs }
      );

      setNotice(`Prediction saved for ball ${data.ball_seq}`);
    } catch (error) {
      setNotice(error.message);
    }
  }

  async function sendChat(event) {
    event.preventDefault();

    if (!message.trim()) return;

    try {
      const data = await request(
        `/matches/${matchId}/chat`,
        "POST",
        { message }
      );

      addMessage(data);
      setMessage("");
    } catch (error) {
      setNotice(error.message);
    }
  }

  async function askAI(event) {
    event.preventDefault();

    if (!question.trim()) return;

    try {
      setAnswer("Thinking...");

      const data = await request(
        `/matches/${matchId}/ask`,
        "POST",
        { question }
      );

      setAnswer(data.answer);
    } catch (error) {
      setAnswer(error.message);
    }
  }

  async function startMatch() {
    try {
      const data = await request(
        `/matches/${matchId}/simulate`,
        "POST"
      );

      setNotice(data.message);
    } catch (error) {
      setNotice(error.message);
    }
  }

  function logout() {
    localStorage.removeItem("token");
    setToken("");
    setNotice("Logged out.");
  }

  return (
    <main>
      <header>
        <h1>Krikbuzz Live</h1>
        <p>Live Cricket Match Centre</p>
        <span>{connected ? "?? Live connected" : "?? Reconnecting..."}</span>
      </header>

      {notice && <p className="notice">{notice}</p>}

      <section>
        <h2>
          {match ? `${match.team1} vs ${match.team2}` : "Loading match..."}
        </h2>

        {match && (
          <>
            <h1>{match.score}/{match.wickets}</h1>
            <p>Overs: {match.overs}</p>
            <p>Status: {match.status}</p>
          </>
        )}

        <button onClick={startMatch}>Start Simulation</button>
      </section>

      {!token ? (
        <section>
          <h2>{mode === "login" ? "Login" : "Create Account"}</h2>

          <form onSubmit={authenticate}>
            {mode === "signup" && (
              <input
                placeholder="Your name"
                value={name}
                onChange={e => setName(e.target.value)}
                required
              />
            )}

            <input
              type="email"
              placeholder="Email"
              value={email}
              onChange={e => setEmail(e.target.value)}
              required
            />

            <input
              type="password"
              placeholder="Password"
              value={password}
              onChange={e => setPassword(e.target.value)}
              required
            />

            <button type="submit">
              {mode === "login" ? "Login" : "Sign Up"}
            </button>
          </form>

          <button onClick={() =>
            setMode(mode === "login" ? "signup" : "login")
          }>
            {mode === "login" ? "Create account" : "Already have an account"}
          </button>
        </section>
      ) : (
        <section>
          <p>You are logged in.</p>
          <button onClick={logout}>Logout</button>
        </section>
      )}

      <section>
        <h2>Predict the Next Ball</h2>

        {[0, 1, 2, 3, 4, 6].map(runs => (
          <button
            key={runs}
            disabled={!token || match?.status === "completed"}
            onClick={() => predict(runs)}
          >
            {runs}
          </button>
        ))}

        <p>Correct prediction = 10 points</p>
      </section>

      <section>
        <h2>Ball-by-Ball Commentary</h2>

        {balls.length === 0 && <p>No balls yet.</p>}

        {balls.slice().reverse().map(ball => (
          <p key={ball.seq}>
            Ball {ball.seq}: {ball.commentary}
          </p>
        ))}
      </section>

      <section>
        <h2>Fan Chat</h2>

        {messages.map(chat => (
          <p key={chat.id}>
            <strong>{chat.name}:</strong> {chat.message}
          </p>
        ))}

        <form onSubmit={sendChat}>
          <input
            placeholder="Type your message"
            value={message}
            onChange={e => setMessage(e.target.value)}
          />
          <button disabled={!token}>Send</button>
        </form>
      </section>

      <section>
        <h2>Leaderboard</h2>

        {leaderboard.length === 0 && <p>No predictions yet.</p>}

        {leaderboard.map(player => (
          <p key={player.user_id}>
            {player.rank}. {player.name} — {player.points} points
          </p>
        ))}
      </section>

      <section>
        <h2>AI Cricket Assistant</h2>

        <form onSubmit={askAI}>
          <input
            placeholder="Ask about the match"
            value={question}
            onChange={e => setQuestion(e.target.value)}
          />
          <button type="submit">Ask AI</button>
        </form>

        {answer && <p>{answer}</p>}
      </section>
    </main>
  );
}

