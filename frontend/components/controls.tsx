"use client";

import { useId, type ButtonHTMLAttributes, type ReactNode } from "react";
import { ChevronDown, LoaderCircle } from "lucide-react";
import { number, type Doc, type Mode } from "./api";

export const modes: [Mode, string][] = [["coverage", "Coverage-aware"], ["hybrid", "Hybrid ranking"], ["bm25", "BM25 lexical"], ["naive", "Naive truncation"]];

export function Button({ children, className = "", busy, disabled, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { busy?: boolean }) {
  return <button {...props} className={`button ${className}`} disabled={busy || disabled} aria-busy={busy || undefined}>{busy && <LoaderCircle className="spin" size={16} />}{children}</button>;
}
export function ModeControl({ value, onChange }: { value: Mode; onChange: (mode: Mode) => void }) {
  return <label className="field">Retrieval method<span className="selectWrap"><select value={value} onChange={e => onChange(e.target.value as Mode)}>{modes.map(([mode, name]) => <option key={mode} value={mode}>{name}</option>)}</select><ChevronDown size={16} /></span></label>;
}
export function Budget({ value, onChange }: { value: number; onChange: (number: number) => void }) {
  const id = useId();
  return <div className="field budget"><div><label htmlFor={id}>Token budget</label><span>{number.format(value)} tokens</span></div>
    <input id={id} type="range" min="32" max="8000" step="8" value={Math.min(value, 8000)} onChange={e => onChange(Number(e.target.value))} />
    <input aria-label="Exact token budget" type="number" min="32" max="32000" value={value} onChange={e => onChange(Number(e.target.value))} /></div>;
}
export function DocChoices({ docs, ids, update }: { docs: Doc[]; ids: string[]; update: (ids: string[]) => void }) {
  return <fieldset className="docChoices"><legend>Source documents</legend>{docs.length ? docs.map(doc => <label key={doc.id}>
    <input type="checkbox" checked={ids.includes(doc.id)} disabled={ids.length >= 12 && !ids.includes(doc.id)}
      onChange={e => update(e.target.checked ? [...ids, doc.id] : ids.filter(id => id !== doc.id))} />
    <span>{doc.name}</span></label>) : <p className="muted">Upload or load a handbook in the Workspace.</p>}</fieldset>;
}
export function Notice({ children }: { children: ReactNode }) {
  return <p className="notice" role="alert">{children}</p>;
}
