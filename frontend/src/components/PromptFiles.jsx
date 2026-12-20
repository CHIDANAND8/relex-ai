import React, { useEffect, useRef, useState } from "react";

const types = {
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
  "application/pdf": "pdf", "text/csv": "csv", "text/plain": "txt",
  "video/mp4": "mp4", "image/jpeg": "jpg", "audio/mpeg": "mp3",
};

export async function sendPrompt(request, text, file, chat = false) {
  const body = new FormData();
  body.set("text", text);
  body.set("chat", String(chat));
  if (file) body.set("file", file);
  const response = await request("prompt", body, true);
  const mime = response.headers.get("content-type")?.split(";")[0];
  if (mime === "application/json") return response.json();
  const extension = types[mime];
  if (!extension) throw new Error("Unexpected response. Please try again.");
  return {reply: "Your " + extension.toUpperCase() + " is ready.", extension,
    turnId: Number(response.headers.get("X-Turn-Id")), blob: await response.blob()};
}

export function Attachment({ file, onChange, busy }) {
  const picker = useRef(null);
  return <>
    <input type="file" ref={picker} hidden className="rx-picker" aria-label="Choose attachment"
      accept=".pdf,.docx,.txt,.csv,.xlsx,.png,.jpg,.jpeg,.mp4,.mov,.webm"
      onChange={e => {
        if (e.target.files.length) onChange(e.target.files[0]);
        e.target.value = "";
      }}/>
    <button type="button" className="rx-plus" aria-label="Attach file" title="Attach file"
      disabled={busy} onClick={() => picker.current.click()}>+</button>
    {file && <button type="button" className="rx-attached" disabled={busy} onClick={() => onChange(null)}
      aria-label={"Remove " + file.name}>{file.name} ×</button>}
  </>;
}

export function Download({ result }) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    if (!result.blob) return;
    const link = URL.createObjectURL(result.blob);
    setUrl(link);
    return () => URL.revokeObjectURL(link);
  }, [result.blob]);
  if (!result.blob || !url) return null;
  const name = "relex." + result.extension;
  return <div className="rx-download">
    {result.extension === "jpg" && <img src={url} alt="Generated result"/>}
    {result.extension === "mp4" && <video controls src={url} aria-label="Video result"/>}
    {result.extension === "mp3" && <audio controls src={url}/>}
    <a download={name} href={url}>Download {name} ↓</a>
  </div>;
}
