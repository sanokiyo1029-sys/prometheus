"use client";

import {ArrowRight, Check, Clipboard, Download, FlaskConical, LockKeyhole, Play, RotateCw, X} from "lucide-react";
import Link from "next/link";
import {useSearchParams} from "next/navigation";
import {useCallback, useEffect, useState} from "react";
import {api, apiUrl, type CasePage, type Evaluation, type Project, type Prompt, type Report, type Round, type Run} from "../lib/api";
import {ACTIVE, human, percentage, textDiff} from "../lib/display";
import {Code, Empty, ErrorNotice, Heading, Mode, Status} from "./ui";

type RunView = "arena" | "evidence" | "report";
type LinkTo = (target: "lab" | RunView) => string;

export function Arena({runId, view, project, link}: {runId: string; view: RunView; project: Project; link: LinkTo}) {
  const [run, setRun] = useState<Run>();
  const [rounds, setRounds] = useState<Round[]>([]);
  const [evaluations, setEvaluations] = useState<Evaluation[]>([]);
  const [prompts, setPrompts] = useState<Prompt[]>([]);
  const [data, setData] = useState<Report>();
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const base = `/experiments/${runId}`;
  const refresh = useCallback(async () => {
    const info = await api<Run>(base);
    const [evals, ancestry, generations, report] = await Promise.all([
      api<Evaluation[]>(base + "/evaluations"), api<Prompt[]>(`/projects/${project.id}/prompts`),
      api<Round[]>(base + "/rounds"), info.state === "completed" ? api<Report>(base + "/report") : undefined,
    ]);
    setRun(info); setEvaluations(evals); setPrompts(ancestry); setRounds(generations); setData(report); setError("");
    return ACTIVE.has(info.state);
  }, [base, project.id]);
  useEffect(() => {
    let stopped = false, timer: ReturnType<typeof setTimeout>;
    async function poll(delay: number) {
      if (stopped) return;
      try {
        if (await refresh() && !stopped) timer = setTimeout(() => void poll(1500), 1500);
      } catch (failure) {
        if (stopped) return;
        setError((failure as Error).message);
        timer = setTimeout(() => void poll(Math.min(delay * 2, 10_000)), delay);
      }
    }
    void poll(2000);
    return () => {stopped = true; clearTimeout(timer);};
  }, [refresh, view, run?.state]);

  async function act(action: string, body: object = {}) {
    setBusy(true); setActionError("");
    try {await api(base + "/" + action, body); await refresh(); setConfirm(false);}
    catch (failure) {setActionError((failure as Error).message);}
    finally {setBusy(false);}
  }

  const title = view === "arena" ? "Evolution Arena" : view === "evidence" ? "Evidence Inspector" : "Final Report";
  return <>
    <Heading label={project.name} title={title} subtitle={
      view === "arena" ? "Follow prompt versions, validation scores, and selection decisions." :
      view === "evidence" ? "Trace each score to its case, response, and provider attempts." :
      "Compare the locked finalist and baseline on the sealed holdout split."
    } action={run && <Mode mode={run.mode}/>} />
    {error && <ErrorNotice message={error}/>}
    {actionError && <ErrorNotice message={actionError}/>}
    {!run && !error && <p className="muted" role="status">Loading experiment…</p>}
    {run && <>
      <div className="panel run-strip" aria-live="polite"><Status state={run.state}/><span>{run.config.inference.model}</span>
        <span>{run.attempt_count} / {run.config.budget.max_provider_attempts} attempts</span>
        {run.jobs.at(-1) && <span>{run.jobs.at(-1)?.progress.cases_recorded ?? 0} case results in current job</span>}
        {ACTIVE.has(run.state) && run.state !== "canceling" && <button className="button quiet cancel" disabled={busy}
          onClick={() => void act("cancel")}><X size={15}/> Cancel run</button>}
      </div>
      {run.last_error && <div className="notice error" role="status">{human(run.last_error)}. Committed evidence remains available.</div>}
      {view === "arena" && <Evolution run={run} rounds={rounds} evaluations={evaluations} prompts={prompts} link={link}/>}
      {view === "evidence" && <Evidence evaluations={evaluations} prompts={prompts}/>}
      {view === "report" && (data ? <FinalReport data={data} base={base} link={link}/> :
        <section className="panel padded">
          {run.state === "awaiting_lock" ? <>
            <h2>Lock the finalist</h2><p className="muted">Locking freezes the proposed version for this revision. The next action runs the six holdout cases for both versions.</p>
            <p className="muted">{run.baseline_id === run.finalist_id ? "The baseline remains the finalist. One evaluation will be shared." :
              "The selected candidate will be evaluated under the baseline model and settings."}</p>
            <label className="check"><input type="checkbox" checked={confirm} onChange={event => setConfirm(event.target.checked)}/>
              Confirm this finalist for the sealed holdout.</label>
            <button className="button primary" disabled={!confirm || busy} onClick={() => void act("lock")}><LockKeyhole size={16}/> Lock finalist</button></> :
            run.state === "locked" ? <><h2>Finalist locked</h2><p className="muted">Run holdout verification to reveal paired results.</p>
              <button className="button primary" disabled={busy} onClick={() => void act("holdout")}><Play size={16}/> Run holdout</button></> :
            run.locked_at && ["failed", "canceled"].includes(run.state) ? <><h2>Holdout incomplete</h2>
              <p className="muted">Resume missing cases under the original configuration and attempt budget.</p>
              <button className="button primary" disabled={busy} onClick={() => void act("holdout", {resume: true})}><RotateCw size={16}/> Resume holdout</button></> :
            <><h2>Report pending</h2><p className="muted">Paired evidence is available after a finalist is locked and verification completes.</p>
              <Link className="button secondary" href={link("arena")}>View evolution <ArrowRight size={16}/></Link></>}
        </section>)}
    </>}
  </>;
}

function scoreText(evaluation?: Evaluation) {
  if (!evaluation) return "—";
  const m = evaluation.metrics;
  return m.complete ? `${m.passed} / ${m.scheduled} · ${percentage(m.strict_rate)}` : `${m.received} / ${m.scheduled} received`;
}

function Evolution({run, rounds, evaluations, prompts, link}: {
  run: Run; rounds: Round[]; evaluations: Evaluation[]; prompts: Prompt[]; link: LinkTo;
}) {
  const [version, setVersion] = useState<string>();
  const rows = [{id: run.baseline_id, label: "Baseline", reason: "Frozen starting instruction"},
    ...rounds.flatMap(round => round.candidates.map(candidate => ({
      id: candidate.prompt_id ?? candidate.id, label: `Round ${round.ordinal} · Candidate ${candidate.ordinal}`,
      reason: candidate.reason ? human(candidate.reason) : human(candidate.status),
    })))];
  const selected = prompts.find(prompt => prompt.id === (version || run.finalist_id || run.baseline_id));
  const prior = prompts.find(prompt => prompt.id === selected?.parent_id);
  const selectedValues = evaluations.filter(e => e.prompt_id === selected?.id && e.split !== "holdout");
  const stages = [
    ["Baseline", ["queued", "evaluating_baseline"]], ["Evolution", ["evolving"]],
    ["Finalist lock", ["awaiting_lock", "locked"]], ["Holdout", ["verifying_holdout", "completed"]],
  ] as const;
  const stageIndex = stages.findIndex(([, states]) => (states as readonly string[]).includes(run.state));
  return <>
    <ol className="panel stages" aria-label="Experiment stages">{stages.map(([label], index) =>
      <li key={label} aria-current={index === stageIndex ? "step" : undefined} className={index <= stageIndex ? "reached" : ""}>
        <span className="stage-dot">{(index < stageIndex || run.state === "completed") && <Check size={12}/>}</span>{label}
      </li>)}</ol>
    <div className="section-heading"><div><h2>Prompt evaluations</h2><p>Complete validation scores drive selection. Training errors guide mutation.</p></div>
      <Link href={link("evidence")} className="button secondary">Inspect evidence <ArrowRight size={15}/></Link></div>
    <div className="panel table-wrap"><table><thead><tr><th>Version</th><th>Train strict pass</th><th>Validation strict pass</th><th>Decision</th></tr></thead>
      <tbody>{rows.map(row => <tr key={row.id} className={row.id === selected?.id ? "selected-row" : ""}>
        <th scope="row">{prompts.some(p => p.id === row.id) ? <button className="text-button"
          aria-pressed={row.id === selected?.id} onClick={() => setVersion(row.id)}>{row.label}</button> : row.label}</th>
        <td>{scoreText(evaluations.find(e => e.prompt_id === row.id && e.split === "train"))}</td>
        <td>{scoreText(evaluations.find(e => e.prompt_id === row.id && e.split === "validation"))}</td>
        <td>{row.id === run.finalist_id ? <span className="champion">{run.locked_at ? "Locked finalist" : "Champion"}</span> : row.reason}</td>
      </tr>)}</tbody></table></div>
    <div className="lab-grid detail-grid">
      {selected && <section className="panel padded">
        <div className="section-heading"><div><h2>{prior ? "Prompt diff" : "Prompt instruction"}</h2><p>{human(selected.strategy)} · {selected.id.slice(0, 8)}</p></div></div>
        {prior ? <div className="diff" aria-label="Changes from parent prompt">{textDiff(prior.instruction, selected.instruction).map((line, i) =>
          <div key={i} className={line.kind}><span aria-label={line.kind}>{line.kind === "added" ? "+" : line.kind === "removed" ? "−" : " "}</span>{line.text || " "}</div>)}</div> :
          <Code value={selected.instruction}/>}
        {prior && <p className="muted small">Parent version {prior.id.slice(0, 8)}</p>}
        {selected.rationale && <><h3>Version rationale</h3><p className="muted">{selected.rationale}</p></>}
      </section>}
      <section className="panel padded"><h2>Selection policy</h2>
        <p className="muted">Candidates must complete evaluation, meet baseline schema validity, and improve strict validation passes by at least one case.</p>
        <p className="muted small">Ties use schema-valid count, prompt length, then stable version ID.</p>
        {run.stop_reason && <p className="small"><strong>Stop reason</strong> · {human(run.stop_reason)}</p>}
        {run.state === "awaiting_lock" && run.baseline_id === run.finalist_id && <p className="muted">No candidate improved the baseline.</p>}
        {selectedValues.map(e => <details key={e.id}><summary>{human(e.split)} failures</summary>
          <ul className="plain-list">{Object.entries(e.metrics.failure_counts).map(([code, count]) =>
            <li key={code}><span>{human(code)}</span><strong>{count}</strong></li>)}
            {!Object.keys(e.metrics.failure_counts).length && <li>No recorded failures</li>}</ul></details>)}
        {["awaiting_lock", "locked", "completed"].includes(run.state) &&
          <Link className="button primary" href={link("report")}>Open final report <ArrowRight size={16}/></Link>}
      </section>
    </div>
  </>;
}

function Evidence({evaluations, prompts}: {evaluations: Evaluation[]; prompts: Prompt[]}) {
  const search = useSearchParams();
  const [selection, setSelection] = useState("");
  const selected = evaluations.find(e => e.id === (selection || search.get("evaluation"))) ??
    evaluations.find(e => e.split === search.get("split")) ?? evaluations[0];
  const [page, setPage] = useState<CasePage>();
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const [caseKey, setCaseKey] = useState("");
  const evaluationId = selected?.id, received = selected?.metrics.received, errors = selected?.metrics.provider_errors;
  useEffect(() => {
    if (!evaluationId) return;
    let done = false;
    api<CasePage>(`/evaluations/${evaluationId}/cases`).then(result => {
      if (!done) {setPage(result); setError("");}
    }).catch(failure => {if (!done) setError(failure.message);});
    return () => {done = true;};
  }, [evaluationId, received, errors]);
  if (!selected) return <Empty title="No case evidence yet">Results appear as the worker commits responses.</Empty>;
  const visible = (page?.items ?? []).filter(row => {
    const matches = [row.case_key, ...row.failure_codes, ...row.tags, JSON.stringify(row.input)].join(" ").toLowerCase().includes(query.toLowerCase());
    return matches && (filter === "all" || (filter === "passed" ? row.score.passed : !row.score.passed));
  });
  const item = visible.find(row => row.case_key === (caseKey || search.get("case"))) ?? visible[0];
  const metrics = selected.metrics;
  return <>
    <section className="panel padded evidence-controls">
      <label>Evaluation<select value={selected.id} onChange={event => {setSelection(event.target.value); setPage(undefined);}}>
        {evaluations.map(e => <option key={e.id} value={e.id}>{human(e.split)} · {human(prompts.find(p => p.id === e.prompt_id)?.strategy ?? "Version")} · {e.prompt_id.slice(0, 8)}</option>)}
      </select></label>
      <label>Search cases<input type="search" placeholder="Case ID, text, or failure code" value={query} onChange={event => setQuery(event.target.value)}/></label>
      <label>Outcome<select value={filter} onChange={event => setFilter(event.target.value)}>
        <option value="all">All outcomes</option><option value="passed">Strict pass</option><option value="failed">Non-pass</option></select></label>
    </section>
    <div className="evidence-metrics" aria-label="Evaluation metrics">
      <span>Strict pass · {scoreText(selected)}</span><span>Schema valid · {metrics.schema_valid} / {metrics.received}</span>
      <span>Challenge pass · {metrics.challenge.passed} / {metrics.challenge.received}</span>
      {metrics.field_matches.total > 0 && <span>Extraction fields · {metrics.field_matches.matched} / {metrics.field_matches.total}</span>}
      <span>Provider errors · {metrics.provider_errors}</span><span>Refusals · {metrics.refusals}</span>
    </div>
    {error && <ErrorNotice message={error}/>}
    {!page && !error && <p className="muted" role="status">Loading case evidence…</p>}
    {page && !visible.length && <Empty title="No matching cases">Change the search or outcome filter, or wait for results.</Empty>}
    {page && item && <div className="evidence-grid">
      <section className="panel cases" aria-label="Case results">{visible.map(row =>
        <button key={row.id} className="case-row" aria-pressed={row.id === item.id} onClick={() => setCaseKey(row.case_key)}>
          <span>{row.case_key}<small>{row.failure_codes.map(human).join(", ") || "Strict pass"}</small></span>
          <span className={row.score.passed ? "pass pill" : "fail pill"}>{row.score.passed ? "Pass" : "Non-pass"}</span>
        </button>)}</section>
      <section className="panel padded"><div className="section-heading"><div><h2>{item.case_key}</h2><p>{human(page.split)} · {item.tags.join(", ")}</p></div>
        <span className={item.score.passed ? "pass pill" : "fail pill"}>{item.score.passed ? "Strict pass" : human(item.status)}</span></div>
        <h3>Input</h3><Code value={item.input}/>
        <h3>Expected reference</h3><Code value={item.reference}/>
        <h3>Raw response</h3><Code value={item.response_text ?? "No model response"} />
        <p className="muted small">Schema {item.score.schema_valid ? "valid" : "unconfirmed or invalid"}{item.failure_codes.length > 0 ? " · " + item.failure_codes.map(human).join(", ") : ""}</p>
        <details><summary>Provider attempts ({item.attempts.length})</summary><Code value={item.attempts}/></details>
        {item.parsed && <details><summary>Parsed output</summary><Code value={item.parsed}/></details>}
      </section>
    </div>}
  </>;
}

function FinalReport({data, base, link}: {data: Report; base: string; link: LinkTo}) {
  const [notice, setNotice] = useState("");
  const delta = data.delta_percentage_points;
  const rows = [["Baseline", data.baseline, "baseline_passed"], ["Finalist", data.finalist, "finalist_passed"]] as const;
  const evidenceLink = link("evidence") + "&split=holdout";
  async function copy() {
    try {await navigator.clipboard.writeText(data.tested_prompt.instruction); setNotice("Tested prompt copied.");}
    catch {setNotice("Clipboard access failed. Select the tested prompt text to copy it.");}
  }
  return <>
    <div className="report-grid">
      {rows.map(([label, row]) => <article className="panel padded metric-card" key={label}><h2>{label}</h2>
        <strong>{row.metrics.passed}<span> / {row.metrics.scheduled}</span></strong>
        <p className="muted">{percentage(row.metrics.strict_rate)} strict pass</p>
        <progress value={row.metrics.passed} max={row.metrics.scheduled} aria-label={label + " strict passes"}/></article>)}
      <article className="panel padded metric-card"><h2>Holdout change</h2><strong>{delta > 0 ? "+" : ""}{delta}<span> pp</span></strong>
        <p className="muted">{data.same_prompt ? "Same prompt evaluated once" : delta === 0 ? "No measured improvement" : delta < 0 ? "Holdout regression" : "More holdout cases passed"}</p></article>
    </div>
    {data.mode !== "LIVE" && <div className="notice"><FlaskConical size={18}/> These measurements describe simulated fixture responses.</div>}
    <section className="panel padded"><div className="section-heading"><div><h2>Paired holdout evidence</h2><p>{data.limitations}</p></div>
      <Link href={evidenceLink} className="button secondary">Inspect cases <ArrowRight size={16}/></Link></div>
      <div className="split-grid paired">{Object.entries(data.paired).map(([outcome, count]) =>
        <div key={outcome}><strong>{count}</strong><span>{human(outcome)}</span></div>)}</div>
      <div className="table-wrap"><table aria-label="Holdout outcomes by case"><thead><tr><th>Case</th><th>Baseline</th><th>Finalist</th></tr></thead>
        <tbody>{data.paired_cases.map(item => <tr key={item.case_key}><th scope="row">{item.case_key}</th>
          {rows.map(([label, row, outcome]) => <td key={label}>
            <Link className={item[outcome] ? "pass pill result-link" : "fail pill result-link"}
              href={evidenceLink + "&" + new URLSearchParams({evaluation: row.id, case: item.case_key})}
              aria-label={label + " " + item.case_key + " " + (item[outcome] ? "pass" : "non-pass")}>
              {item[outcome] ? "Pass" : "Non-pass"}
            </Link>
          </td>)}
        </tr>)}</tbody>
      </table></div>
      <div className="table-wrap report-metrics"><table aria-label="Holdout evaluation metrics"><thead><tr><th>Version</th><th>Schema valid</th><th>Median latency</th><th>Reported input / output tokens</th></tr></thead>
        <tbody>{rows.map(([label, row]) => <tr key={label}><th scope="row">{label}</th>
          <td>{row.metrics.schema_valid} / {row.metrics.received}</td>
          <td>{row.metrics.latency_ms.median === null ? "Unknown" : `${row.metrics.latency_ms.median} ms (n=${row.metrics.latency_ms.samples})`}</td>
          <td>{row.metrics.tokens.input.total ?? "Unknown"} / {row.metrics.tokens.output.total ?? "Unknown"}</td></tr>)}</tbody>
      </table></div>
    </section>
    <section className="panel padded report-prompt"><div className="section-heading"><div><h2>Tested prompt</h2>
      <p>{data.experiment.config.inference.model} · Dataset v{data.experiment.config.dataset_version}</p></div>
      <button className="button secondary" onClick={() => void copy()}><Clipboard size={16}/> Copy prompt</button></div>
      <Code value={data.tested_prompt.instruction}/>{notice && <p role="status" className="muted">{notice}</p>}
      <div className="actions"><a className="button primary" href={apiUrl(base + "/export?format=json")}><Download size={16}/> Export JSON</a>
        <a className="button secondary" href={apiUrl(base + "/export?format=csv")}><Download size={16}/> Export CSV</a></div>
      <details><summary>Frozen configuration and provenance</summary>
        <Code value={{...data.experiment.config, config_hash: data.experiment.config_hash, locked_at: data.experiment.locked_at}}/></details>
    </section>
  </>;
}
