import React, { useEffect, useState } from "react";
import { apiFetch } from "../services/apiClient";
import "../styles/Workspace.css";
import PersonalAssistant from "../components/PersonalAssistant";
import MyProfile from "../components/MyProfile";
import { PasswordRecovery, IssueCode } from "../components/PasswordRecovery";
import { Attachment, Download, sendPrompt } from "../components/PromptFiles";

const letters = ["Offer letter", "Appointment letter", "Job confirmation"];
const documents = [...letters, "Payslip"];
const groups = {
  Inbox: ["Message", "Announcement", "Create employee", "Manage access"],
  Requests: ["Leave"],
  Documents: [...documents, "Upload"],
  Attendance: ["Check in", "Check out"],
  Policies: ["Publish policy"],
};
const bots = {
  "People": ["Create employee", "Manage access", "People"],
  "Employee services": ["Leave", "Check in", "Check out", "Message", "Attendance", "Inbox"],
  "Recruitment": [...letters, "Documents"],
  "Payroll": ["Payslip", "Documents"],
  "Policy": ["Policies", "Publish policy", "Announcement"],
  "Approvals": ["Requests"],
};
const employeeBots = {
  People: ["My profile", "Message"],
  "Employee services": ["Leave", "Check in", "Check out", "Attendance", "Inbox"],
  Recruitment: [...letters, "Message"],
  Payroll: ["Payslip", "Message"],
  Policy: ["Policies", "Message"],
  Approvals: ["Requests", "Leave"],
};
const botIcons = ["◎", "✧", "▤", "◈", "§", "☑"];
const sections = ["Assistant", "People", ...Object.keys(groups)];
const destinations = {
  "Create employee": "People", "Manage access": "People", "Publish policy": "Policies",
  "Check in": "Attendance", "Check out": "Attendance", Leave: "Requests",
};
const icons = ["✦", "◎", "✉", "☑", "▤", "◷", "§"];

function request(path, data, stream = false) {
  return apiFetch("/hr/" + path, {
    headers: { Authorization: "Bearer " + (sessionStorage.getItem("hrSession") || "") },
    stream,
    ...(data && { method: "POST", body: data instanceof FormData ? data : JSON.stringify(data) }),
  });
}

function draft(kind, name) {
  const intro = {
    "Offer letter": "We are pleased to offer you the position of [position] at [company], starting [date].",
    "Appointment letter": "We are pleased to appoint you as [position] at [company], effective [date].",
    "Job confirmation": "Following your probation review, we confirm your employment as [position] at [company] effective [date].",
  };
  if (letters.includes(kind)) return kind + "\n\nDear " + name + ",\n\n" + intro[kind] +
    "\n\n[Terms and next steps]\n\nRegards,\nHuman Resources";
  if (kind === "Payslip") return "Salary statement · " + name +
    "\nPeriod: [month]\nCurrency: [currency]\nGross pay: [amount]\nDeductions: [amount]\nNet pay: [amount]";
  return "";
}

function Task({ kind, target, initial, data, submit, cancel, busy }) {
  const admin = data.role === "admin";
  const access = kind === "Manage access";
  const create = kind === "Create employee";
  const select = access || documents.includes(kind) || (admin && kind === "Message");
  const attendance = kind.startsWith("Check ");
  const [reference] = useState(() => crypto.randomUUID());
  const [name, setName] = useState(target || "");
  const [body, setBody] = useState(initial || draft(kind, target || ""));
  const [review, setReview] = useState(null);
  const [error, setError] = useState("");
  const choices = data.people.filter(p => access ? p.name !== data.name : ["admin","employee"].includes(p.role));

  function preview(event) {
    event.preventDefault();
    if (documents.includes(kind) && /\[[^\]]+\]/.test(body)) {
      setError("Replace the bracketed fields before issuing this document.");
      return;
    }
    setError("");
    setReview({ ...Object.fromEntries(new FormData(event.currentTarget)), kind, reference });
  }

  return <article className="rx-card">
    <h2>{kind}</h2>
    <form onSubmit={preview} hidden={!!review}>
      {create && <>
        <label>Username or email<input name="target" required autoComplete="off" defaultValue={target}/></label>
        <label>Initial password<input type="password" name="password" minLength="10" required autoComplete="new-password"/></label>
      </>}
      {select && <label>Account<select name="target" required value={name} onChange={e => {
        setName(e.target.value);
        if (documents.includes(kind)) setBody(draft(kind, e.target.value));
      }}>
        <option value="">Choose a person</option>
        {choices.map(p => <option key={p.name} value={p.name}>{p.name} · {p.role}</option>)}
      </select></label>}
      {access && <label>New access<select name="role">
        <option value="employee">Employee</option><option value="admin">HR administrator</option>
        <option value="disabled">Disabled</option>
      </select></label>}
      {kind === "Leave" && <div className="rx-row">
        <label>From<input required type="date" name="start"/></label>
        <label>Through<input required type="date" name="end"/></label>
      </div>}
      {!attendance && !access && <label>{create ? "Welcome message (optional)" : kind === "Leave" ? "Reason" :
        kind === "Message" && !admin ? "Message to HR" : "Content"}
        <textarea name="body" rows={documents.includes(kind) ? 10 : 4} required={!create}
          value={body} onChange={e => setBody(e.target.value)}/>
      </label>}
      {error && <p role="alert">{error}</p>}
      <button className="primary">Review</button> <button type="button" onClick={cancel}>Cancel</button>
    </form>
    {review && <>
      <p>{review.target || (["Announcement","Publish policy"].includes(kind) ? "Everyone" :
        kind === "Message" ? "HR team" : data.name)} {review.role} {review.start && review.start + " through " + review.end}</p>
      <div className="rx-body">{review.body}</div>
      <button className="primary" disabled={busy} onClick={() => submit(review)}>Confirm {kind.toLowerCase()}</button>{" "}
      <button disabled={busy} onClick={() => setReview(null)}>Edit</button>
    </>}
  </article>;
}

export default function Workspace({ createAccount = false }) {
  const [light, setLight] = useState(localStorage.getItem("theme") === "light");
  const theme = <button type="button" onClick={() => {
    document.body.classList.toggle("light-mode", !light);
    localStorage.setItem("theme", light ? "dark" : "light");
    setLight(!light);
  }}>{light ? "☾ Dark mode" : "☀ Light mode"}</button>;
  const [mode, setMode] = useState(createAccount ? "register" : "employee");
  const [notice, setNotice] = useState(() => sessionStorage.getItem("hrGoogleNotice") || "");
  useEffect(() => { sessionStorage.removeItem("hrGoogleNotice"); }, []);
  const [username, setUsername] = useState("");
  const [data, setData] = useState(null);
  const [page, setPage] = useState(() => {
    const section = new URLSearchParams(window.location.search).get("section");
    return sections.includes(section) || section === "Profile" ? section : "Assistant";
  });
  const [bot, setBot] = useState("");
  const [file, setFile] = useState(null);
  const [prompt, setPrompt] = useState("");
  const [result, setResult] = useState({});
  const [task, setTask] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("");
  const [signed, setSigned] = useState(!!sessionStorage.getItem("hrSession"));

  useEffect(() => {
    if (!signed) return;
    let active = true;
    async function refresh() {
      try {
        const snapshot = await request("workspace");
        if (active) setData(snapshot);
      } catch (e) {
        if (!active) return;
        if (e.message.includes("sign in")) {
          sessionStorage.removeItem("hrSession");
          setData(null);
          setSigned(false);
        }
        setError(e.message);
      }
    }
    refresh();
    const timer = setInterval(refresh, 30000);
    return () => { active = false; clearInterval(timer); };
  }, [signed]);

  async function run(work) {
    setBusy(true);
    setError("");
    try { await work(); }
    catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  function signOut() {
    request("logout", {}).catch(() => {});
    sessionStorage.removeItem("hrSession");
    window.location.replace("/");
  }

  const alert = error && <div role="alert">{error}</div>;
  const registering = mode === "register";

  function switchMode(next) {
    setMode(next);
    setNotice("");
    setError("");
  }

  function googleLogin() {
    run(async () => {
      const redirect = window.location.origin + "/oauth/callback";
      const {url, state, verifier} = await request("google/start", {redirect});
      sessionStorage.setItem("hrGoogle", JSON.stringify({
        state, verifier, role: registering || mode === "recover" ? null : mode,
        recovery: mode === "recover", started: Date.now(),
      }));
      window.location.assign(url);
    });
  }

  function authenticate(event) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const credentials = { username: username.trim(), password: fields.get("password") };
    setNotice("");
    run(async () => {
      if (registering) {
        if (credentials.password !== fields.get("confirm")) {
          throw new Error("Passwords do not match.");
        }
        await apiFetch("/auth/signup", {
          method: "POST",
          body: JSON.stringify(credentials),
        });
        setMode("employee");
        setNotice("Account created. HR must enable your access before you can sign in.");
        return;
      }
      const response = await request("login", { ...credentials, role: mode });
      sessionStorage.setItem("hrSession", response.token);
      setSigned(true);
    });
  }

  if (!data && mode === "recover") return <div className="rx rx-login">
    <div className="rx-card">
      <PasswordRecovery username={username} onGoogle={googleLogin} busy={busy}/>
      {alert}
    </div>
  </div>;

  if (!data) return <div className="rx rx-login">
    <div className="rx-card">
      {theme}
      <strong className="rx-logo">✦ RELEX AI</strong>
      <h1>{registering ? "Create account" : "People workspace"}</h1>
      {signed ? <><p>Loading your workspace…</p><button type="button" onClick={signOut}>Sign out</button></> :
        <>
          {registering ? <p>HR will review your account and assign access.</p> :
            <div className="rx-modes" role="group" aria-label="Sign in as">
              {["employee", "admin"].map(role =>
                <button type="button" key={role} aria-pressed={mode === role}
                  disabled={busy} onClick={() => switchMode(role)}>
                  {role === "employee" ? "User" : "Admin"}
                </button>)}
            </div>}
          {notice && <p role="status">{notice}</p>}
          <form key={mode} onSubmit={authenticate}>
            <label>Username or email
              <input name="username" autoComplete="username" value={username}
                onChange={event => setUsername(event.target.value)} required
                minLength={registering ? 2 : 1} maxLength={registering ? 100 : undefined}/>
            </label>
            <label>Password
              <input type="password" name="password" required minLength={registering ? 10 : 1}
                placeholder={registering ? "At least 10 characters" : undefined}
                autoComplete={registering ? "new-password" : "current-password"}/>
            </label>
            {registering && <label>Confirm password
              <input type="password" name="confirm" required autoComplete="new-password"/>
            </label>}
            <button type="submit" className="primary" disabled={busy}>
              {busy ? "Please wait…" : registering ? "Create account" :
                mode === "admin" ? "Sign in as Admin" : "Sign in as User"}
            </button>
          </form>
          {!registering && <button type="button" className="rx-switch" disabled={busy}
            onClick={() => switchMode("recover")}>Forgot password?</button>}
          <div className="rx-divider">or</div>
          <button className="rx-google" type="button" disabled={busy} onClick={googleLogin}>
            <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" fill="#4285F4"/>
              <path d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" fill="#34A853"/>
              <path d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z" fill="#FBBC05"/>
              <path d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1c-2.9 0-5.45 1.67-7.28 4.1l3.66 2.84c.87-2.6 3.3-4.56 6.16-4.56z" fill="#EA4335"/>
            </svg>
            Continue with Google
          </button>
          <button className="rx-switch" type="button" disabled={busy}
            onClick={() => switchMode(registering ? "employee" : "register")}>
            {registering ? "Back to sign in" : "Create account"}
          </button>
        </>}
      {alert}
    </div>
  </div>;

  const admin = data.role === "admin";
  const pending = data.entries.filter(e => e.status === "Pending").length;
  const assistants = admin ? bots : employeeBots;
  const available = Object.keys(assistants);
  const lastPunch = data.entries.find(e => groups.Attendance.includes(e.kind) && e.author === data.name);
  const checkedIn = lastPunch?.kind === "Check in";
  const punch = checkedIn ? "Check out" : "Check in";
  const options = bot ? assistants[bot].filter(k => admin || !groups.Attendance.includes(k) || k === punch) :
    admin ? ["Create employee","Offer letter","Requests","Announcement"] : [punch,"Leave","Documents","Message"];
  const summary = [
    admin ? ["People", "Total users", data.people.length, "Manage accounts"] :
      ["Attendance", "Attendance", checkedIn ? "In" : "Out", lastPunch ? "View time records" : "No time recorded"],
    ["Requests", "Pending requests", pending, admin ? "Review requests" : "Track leave"],
    ["Documents", "Documents", data.entries.filter(e => groups.Documents.includes(e.kind)).length, "Upload & download"],
  ];
  const entries = data.entries.filter(e => groups[page]?.includes(e.kind) &&
    [e.author,e.recipient,e.body,e.kind,e.status].join(" ").toLowerCase().includes(filter.toLowerCase()));

  function open(action, target, response = {}) {
    if (action === "My profile") action = "People";
    const documentFilter = !admin && documents.includes(action) ? action : "";
    if (documentFilter) action = "Documents";
    const section = sections.includes(action) || action === "Profile" ? action : "Assistant";
    const url = new URL(window.location.href);
    if (section === "Assistant") url.searchParams.delete("section");
    else url.searchParams.set("section", section);
    window.history.replaceState(window.history.state, "", url);
    const main = document.querySelector(".rx-shell main");
    if (main) main.scrollTop = 0;
    setError("");
    setFilter(documentFilter);
    setResult(response);
    setTask(null);
    if (sections.includes(action) || action === "Profile") {
      setPage(action);
      setBot("");
    } else {
      setPage("Assistant");
      if (action) {
        setBot(available.find(b => bots[b].includes(action)) || "");
        setTask({kind: action, target, initial: response.initial});
      }
    }
  }

  function ask(e) {
    e.preventDefault();
    const question = prompt.trim();
    if (!question) return;
    run(async () => {
      const answer = await sendPrompt(request, question, file);
      if (answer.turnId) setData(current => ({...current, memory: {
        items: [{id:answer.turnId, text:question, reply:answer.reply}, ...(current.memory?.items || [])],
        more: current.memory?.more,
      }}));
      if (answer.saved) setData(await request("workspace"));
      setFile(null);
      open(answer.action, answer.target, {...answer, question});
      setPrompt("");
    });
  }

  function save(path, payload, destination) {
    run(async () => {
      const response = await request(path, payload);
      open(destination, null, {reply: response.message});
      setData(await request("workspace"));
    });
  }

  return <div className="rx rx-shell">
    <aside>
      <strong className="rx-logo">✦ RELEX AI</strong>
      <nav aria-label="Workspace">{sections.map((s,i) => <button key={s} aria-current={page === s ? "page" : undefined} className={page === s ? "selected" : ""} onClick={() => open(s)}>
        <span aria-hidden="true">{icons[i]}</span> {s === "People" && !admin ? "Profile" : s}
        {s === "Requests" && pending > 0 && <small>{pending}</small>}
      </button>)}</nav>
      <button onClick={signOut}>Sign out ↗</button>
    </aside>
    <main>
      <header><b>{admin ? "Admin" : "Employee"} Control Center</b>
        <button onClick={() => open(admin ? "Profile" : "People")}>{data.name} · My profile</button>{theme}</header>
      <section>
        <h1>{page === "Assistant" ? "Hello, " + data.name : page === "People" && !admin ? "My profile" : page}</h1>
        {page === "Assistant" && !task && <div className="rx-summary">
          {summary.map(([section, title, value, link]) =>
            <button key={section} onClick={() => open(section)}>
              <span>{title}</span><strong>{value}</strong><em>{link} ↗</em>
            </button>)}
        </div>}
        <form className="rx-ask" onSubmit={ask}>
          <Attachment file={file} onChange={setFile} busy={busy}/>
          <textarea aria-label="Ask RELEX" rows={1} maxLength={100000} disabled={busy}
            value={prompt} onChange={e => setPrompt(e.target.value)}
            onKeyDown={e => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                e.currentTarget.form.requestSubmit();
              }
            }}
            placeholder={file ? "Ask about this file or describe the output…" : "Ask RELEX or attach a file…"}/>
          <button className="primary" disabled={busy || !prompt.trim()}>{busy ? "…" : "Ask ↗"}</button>
        </form>
        {alert}
        {result.reply && <article className="rx-card" aria-live="polite">
          {result.question && <p>{result.question}</p>}<b>✦ RELEX</b>
          <div className="rx-body">{result.reply}</div>
          <Download result={result}/>
        </article>}
        {task && <Task key={task.kind + task.target + result.question} {...task} data={data} busy={busy}
          cancel={() => open("Assistant")} submit={t => save("task", t, destinations[t.kind] ||
            (documents.includes(t.kind) ? "Documents" : "Inbox"))}/>}
        {page === "Assistant" && !task && <>
          <div className="glass-card rx-tools">
          <h2>AI assistants</h2>
          <div className="rx-grid">{available.map((b,i) =>
            <button key={b} aria-pressed={bot === b} className={bot === b ? "selected" : ""} onClick={() => setBot(bot === b ? "" : b)}>
              <span aria-hidden="true">{botIcons[i]}</span>{b}
            </button>)}</div>
          <h2>{bot || "Quick actions"}</h2>
          <div className="rx-row">{options.map(k => <button key={k} onClick={() => open(k)}>{k} ↗</button>)}</div>
          </div>
          <h2>Recent activity</h2>
          {data.entries.slice(0,4).map(e => <button key={e.id} className="rx-line" onClick={() =>
            open(Object.keys(groups).find(g => groups[g].includes(e.kind)))}>
            {e.kind} · {e.recipient || "Everyone"} <small>{e.status}</small></button>)}
          {!data.entries.length && <p>Your first transaction will appear here.</p>}
        </>}
        {(page === "Profile" || (page === "People" && !admin)) && <MyProfile request={request} account={data.name}/>}
        {page !== "Assistant" && page !== "Profile" && (admin || page !== "People") && <input type="search" aria-label="Filter records" placeholder="Filter records…"
          value={filter} onChange={e => setFilter(e.target.value)}/>}
        {page === "People" && admin && <>
          {admin && <button className="primary" onClick={() => open("Create employee")}>+ Create employee</button>}
          {data.people.filter(p => p.name.toLowerCase().includes(filter.toLowerCase())).map(p =>
            <article className="rx-card rx-row" key={p.name}><b>{p.name}</b><small>{p.role === "user" ? "Awaiting access" : p.role}</small>
              {admin && p.name !== data.name && <button onClick={() => open("Manage access",p.name)}>Manage access</button>}
              {admin && p.role === "employee" && <IssueCode username={p.name} request={request}/>}
            </article>)}
        </>}
        {page === "Documents" && <p>Use + to attach a file. To share it with HR administrators, type {admin ? '"upload to username" using the recipient’s account name' : '"upload to HR"'}.</p>}
        {groups[page] && !entries.length && <p>No matching records yet.</p>}
        {!admin && page === "Documents" && <button onClick={() => open("Message")}>Ask HR about a document</button>}
        {page === "Attendance" && <button className="primary" onClick={() => open(punch)}>{punch}</button>}
        {page === "Requests" && <button className="primary" onClick={() => open("Leave")}>Request leave</button>}
        {page === "Inbox" && <button className="primary" onClick={() => open("Message")}>{admin ? "Send message" : "Message HR"}</button>}
        {entries.map(e => <article key={e.id} className="rx-card">
          <div className="rx-row"><b>{e.kind} · #{e.id}</b><small>{e.status} {e.reviewer && "by " + e.reviewer}</small></div>
          <p>{e.author} → {e.kind === "Message" && e.author === e.recipient ? "HR" : e.recipient || "Everyone"} · {new Date(e.created+"Z").toLocaleString()}</p>
          <div className="rx-body">{e.body}</div>
          {e.kind === "Upload" ? <button disabled={busy} onClick={() => run(async () => {
            const response = await request("files/" + e.id, null, true);
            const link = document.createElement("a");
            link.href = URL.createObjectURL(await response.blob());
            link.download = e.body;
            link.click();
            setTimeout(() => URL.revokeObjectURL(link.href), 30000);
          })}>Download ↓</button> : page === "Documents" && <a download={e.kind+"-"+e.id+".txt"} href={"data:text/plain;charset=utf-8," + encodeURIComponent(e.body)}>Download ↓</a>}
          {e.kind === "Message" && <button onClick={() => open("Message",e.recipient)}>Reply</button>}
          {admin && e.status === "Pending" && e.author !== data.name && ["Approved","Declined"].map(d =>
            <button key={d} disabled={busy} onClick={() => save("review/"+e.id+"/"+d, {}, "Requests")}>
              {d === "Approved" ? "Approve" : "Decline"}</button>)}
        </article>)}
      </section>
    </main>
    <PersonalAssistant admin={admin} name={data.name} disabled={!!task || busy} request={request}
      memory={data.memory} onClear={() => {
        setResult({}); setData(current => ({...current, memory:{items:[],more:false}}));
      }}
      refresh={async () => setData(await request("workspace"))}
      compose={initial => open("Message", "", {initial})}/>
  </div>;
}
