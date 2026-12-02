"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Braces, Moon, Sun } from "lucide-react";
import { useEffect, useState } from "react";

const links = [["Workspace", "/workspace"], ["Prove", "/prove"], ["Agent", "/agent"], ["Evaluations", "/evaluations"],
  ["Memory", "/memory"], ["MCP", "/mcp"], ["Settings", "/settings"]];

export function Header() {
  const path = usePathname();
  const [light, setLight] = useState(false);
  useEffect(() => {
    const value = localStorage.getItem("cc-theme") === "light";
    document.documentElement.dataset.theme = value ? "light" : "dark";
    setLight(value);
  }, []);
  function toggle() {
    const next = !light;
    setLight(next);
    document.documentElement.dataset.theme = next ? "light" : "dark";
    localStorage.setItem("cc-theme", next ? "light" : "dark");
  }
  return <header className="topbar">
    <Link href="/" className="brand"><span className="brandMark"><Braces size={21} /></span><span>Context Compiler</span></Link>
    <nav aria-label="Main navigation">{links.map(([label, href]) => <Link key={href} href={href} aria-current={path === href ? "page" : undefined}>{label}</Link>)}</nav>
    <button className="iconButton theme" aria-label={light ? "Use dark theme" : "Use light theme"} onClick={toggle}>{light ? <Moon size={18} /> : <Sun size={18} />}</button>
  </header>;
}
