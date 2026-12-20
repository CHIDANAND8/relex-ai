import React, { useRef, useState } from "react";
import { Attachment, Download, sendPrompt } from "./PromptFiles";

const guides = [
  [/pay|salary|deduction|bonus/i, "Compare the pay period and line items with expected amounts. Share only the disputed line privately.", "verify the calculation and confirm when any correction will appear"],
  [/leave|vacation|time off/i, "Check the leave balance and dates. Agree on coverage and record the decision in Requests.", "confirm the dates and who will cover urgent work"],
  [/conflict|disagree|feedback|misunderstand/i, "List specific events and their impact without assigning blame. Arrange a private conversation.", "schedule a private discussion and agree on one change"],
  [/deadline|delay|workload|project/i, "Identify the blocker and affected deadline. Propose a smaller scope or revised date and assign an owner.", "confirm the priority and a realistic deadline"],
  [/document|letter|certificate/i, "Check Documents for the latest version. List missing details and upload supporting files if needed.", "confirm which documents are needed and when they will be ready"],
  [/onboard|new hire|joining/i, "Confirm the start date, equipment and account access. Assign a contact and book a first-week check-in.", "confirm the first-day schedule and point of contact"],
  [/.*/, "Describe what happened, when it started and who is affected. Propose one concrete change.", "suggest a next step and confirm who will handle it"],
];

export default function PersonalAssistant({ admin, name, disabled, compose, request, refresh, memory, onClear }) {
  const [messages, setMessages] = useState([]);
  const [older, setOlder] = useState(null);
  const items = [...new Map([...(memory?.items || []), ...(older?.items || []), ...messages]
    .map(m => [m.id, m])).values()].sort((a,b) => b.id - a.id);
  async function historyAction(clear) {
    if (clear && !window.confirm("Delete all saved assistant conversations for your account?")) return;
    setBusy(true);
    setError("");
    try {
      if (clear) {
        await request("memory/clear", {});
        setMessages([]); setOlder(null); setAnswer(null); onClear();
      } else {
        const page = await request("memory?before=" + Math.min(...items.map(m => m.id)));
        setOlder({items:[...(older?.items || []), ...page.items], more:page.more});
      }
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);

  const [error, setError] = useState("");
  async function ask(event) {
    event.preventDefault();
    setBusy(true);
    setAnswer(null);
    setError("");
    const text = topic.trim();
    try {
      const response = await sendPrompt(request, text, file, true);
      if (response.saved) await refresh();
      setMessages(previous => [...previous, {text, ...response, id:response.turnId || Date.now()}].slice(-20));
      setFile(null);
      setTopic("");
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  const dialog = useRef(null);
  const [topic, setTopic] = useState("");
  const [answer, setAnswer] = useState(null);
  function plan(event) {
    event.preventDefault();
    const issue = topic.trim();
    const [, steps, ask] = guides.find(([pattern]) => pattern.test(issue));
    const greeting = admin ? "Hello" : "Hello HR team";
    setAnswer({ steps, message: greeting + ",\n\n" + issue + "\n\nCould you please " + ask +
      "? Please let me know when I can expect an update.\n\nThank you,\n" + name });
  }
  return <>
    <button className="rx-launch" onClick={() => dialog.current.showModal()}>✦ Personal assistant</button>
    <dialog ref={dialog} className="rx-coach" aria-label="Personal assistant">
      <div className="rx-row"><b>✦ Personal assistant</b>
        <button onClick={() => dialog.current.close()}>Close</button></div>
      <p>Ask about pay, policies or a document. Use + to attach a file. Visual descriptions go to the media provider.</p>
      <p>Questions and replies are saved for follow-ups. Clear memory to delete them.</p>
      {items.length > 0 && <div className="rx-history" aria-live="polite">
        {items.map(m => <article key={m.id}>
          <b>{m.text}</b><div className="rx-body">{m.reply}</div><Download result={m}/>
        </article>)}
        {(older?.more ?? memory?.more) && <button disabled={busy} onClick={() => historyAction(false)}>Older replies</button>}
        <button disabled={busy || disabled} onClick={() => historyAction(true)}>Clear memory</button>
      </div>}
      <form onSubmit={ask}>
        <div className="rx-row"><Attachment file={file} onChange={setFile} busy={busy}/></div>
        <label>What would you like to resolve?
          <textarea disabled={busy} required rows={4} maxLength={100000} value={topic}
            placeholder="What is my net pay? Or convert PDF to Word…"
            onChange={event => { setTopic(event.target.value); setAnswer(null); }}/>
        </label>
        <div className="rx-row">
          <button className="primary" disabled={busy || !topic.trim()}>{busy ? "Working…" : "Ask"}</button>
          <button type="button" disabled={busy || !topic.trim()} onClick={plan}>Create a plan</button>
        </div>
      </form>
      {error && <p role="alert">{error}</p>}
      {answer && <div aria-live="polite">
        <h2>Action plan</h2>
        <ol><li>{answer.steps}</li>
          <li>{admin ? "Contact the employee privately and invite their perspective." : "Message HR with the relevant details and your preferred outcome."}</li>
          <li>Summarize the agreement in writing and follow up on the agreed date.</li></ol>
        <h2>Suggested message</h2>
        <div className="rx-body">{answer.message}</div>
        {disabled && <p>Finish your current task before starting a message.</p>}
        <button disabled={disabled} onClick={() => {
          dialog.current.close();
          compose(answer.message);
        }}>Edit message to {admin ? "employee" : "HR"} →</button>
      </div>}
    </dialog>
  </>;
}
