import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import { api } from "../api";

type Item = { id: string; title: string; published: boolean };

/** Admin: write the Markdown editorial players see after solving a problem. */
export default function Editorials() {
  const [problems, setProblems] = useState<Item[]>([]);
  const [selected, setSelected] = useState("");
  const [text, setText] = useState("");
  const [saved, setSaved] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api("/admin/problems/").then((rows: Item[]) => { setProblems(rows); if (rows.length) setSelected(rows[0].id); })
      .catch(e => setStatus((e as Error).message));
  }, []);
  useEffect(() => {
    if (!selected) return;
    const controller = new AbortController();
    setStatus("");
    api("/admin/problems/" + selected + "/editorial", undefined, controller.signal)
      .then(data => { setText(data.editorial); setSaved(data.editorial); })
      .catch(e => { if (!controller.signal.aborted) setStatus((e as Error).message); });
    return () => controller.abort();
  }, [selected]);
  async function save() {
    setBusy(true); setStatus("");
    try {
      const data = await api("/admin/problems/" + selected + "/editorial", { editorial: text }, undefined, "PUT");
      setText(data.editorial); setSaved(data.editorial);
      setStatus(data.editorial ? "Editorial saved." : "Editorial removed.");
    } catch (e) { setStatus((e as Error).message); }
    finally { setBusy(false); }
  }
  return <div className="flex-1 overflow-auto p-6 grid gap-6 lg:grid-cols-2">
    <section className="flex flex-col gap-3">
      <label className="flex flex-col gap-1">Problem
        <select className="bg-gray-800 text-gray-200" value={selected} onChange={e => { if (text === saved || confirm("Discard unsaved changes?")) setSelected(e.target.value); }}>
          {problems.map(p => <option key={p.id} value={p.id}>{p.title}{p.published ? "" : " (draft)"}</option>)}
        </select>
      </label>
      <label className="flex flex-col gap-1 flex-1">Editorial (Markdown). Players see it only after solving the problem.
        <textarea className="min-h-[24rem] font-mono bg-gray-800 text-gray-200" maxLength={20000} value={text} onChange={e => setText(e.target.value)} />
      </label>
      <div className="flex gap-3 items-center">
        <button className="primary" disabled={busy || !selected || text === saved} onClick={save}>Save editorial</button>
        <span role="status">{status}</span>
      </div>
    </section>
    <section aria-label="Preview">
      <h3>Preview</h3>
      {text.trim() ? <ReactMarkdown>{text}</ReactMarkdown> : <p>No editorial. Players see "No editorial has been written for this problem yet."</p>}
    </section>
  </div>;
}
