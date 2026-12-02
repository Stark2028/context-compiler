"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "./api";

type Result = { summary: { budget: number; method: string; complete: number; token_reduction: number }[]; dataset_size: number };

export function LandingBenchmark() {
  const [result, setResult] = useState<Result | null>(null);
  useEffect(() => { void api<Result>("/evaluations").then(setResult).catch(() => {}); }, []);
  const measured = result?.summary.find(row => row.method === "coverage" && row.budget === 512);
  if (!measured || !result) return null;
  return <section className="landingMeasurement">
    <h2>Measured on the handbook benchmark</h2>
    <p>At a 512-token ceiling, coverage-aware selection retained the required evidence or correctly abstained in {Math.round(measured.complete * 100)}% of {result.dataset_size} cases, with {measured.token_reduction.toFixed(1)}% lower input context on average.</p>
    <Link href="/evaluations">Compare all methods</Link>
  </section>;
}
