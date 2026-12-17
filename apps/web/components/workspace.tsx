"use client";

import {Activity, ArrowDownRight, ArrowRight, BookOpenText, ChevronRight, CircleHelp, Database, Flame,
  FlaskConical, FolderOpen, Plus, ScanSearch, ShieldCheck} from "lucide-react";
import Link from "next/link";
import {useRouter, useSearchParams} from "next/navigation";
import {FormEvent, useCallback, useEffect, useRef, useState} from "react";
import {api, type Dataset, type Project, type Prompt, type Provider, type StartResult, type Task} from "../lib/api";
import {maxCalls} from "../lib/display";
import {Arena} from "./arena";
import {Code, Empty, ErrorNotice, Forward, Heading, Mode, Status, TaskIcon} from "./ui";

type View = "projects" | "lab" | "arena" | "evidence" | "report";
const nav = [
  {id: "projects", label: "Projects", icon: FolderOpen},
  {id: "lab", label: "Task Lab", icon: FlaskConical},
  {id: "arena", label: "Evolution Arena", icon: Activity},
  {id: "evidence", label: "Evidence Inspector", icon: ScanSearch},
  {id: "report", label: "Final Report", icon: ShieldCheck},
] as const;

function location(view: View, project?: string | null, run?: string | null) {
  const query = new URLSearchParams();
  if (view !== "projects") query.set("view", view);
  if (view !== "projects" && project) query.set("project", project);
  if (view !== "projects" && run) query.set("run", run);
  return query.size ? "/?" + query.toString() : "/";
}

export function Workspace() {
  const router = useRouter(), params = useSearchParams();
  const view = nav.find(entry => entry.id === params.get("view"))?.id ?? "projects";
  const projectId = params.get("project"), runParam = params.get("run");
  const [projects, setProjects] = useState<Project[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [providers, setProviders] = useState<Provider[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);
  const [initialTask, setInitialTask] = useState("");
  const [help, setHelp] = useState(false);
  const project = projects.find(item => item.id === projectId);
  const task = tasks.find(item => item.id === project?.task_id);
  const runId = runParam ?? project?.experiments[0]?.id;
  const pageName = nav.find(entry => entry.id === view)?.label;

  const refresh = useCallback(async () => {
    try {
      const [p, t, m] = await Promise.all([api<Project[]>("/projects"), api<Task[]>("/tasks"), api<Provider[]>("/providers")]);
      setProjects(p); setTasks(t); setProviders(m); setError("");
    } catch (failure) {
      setError((failure as Error).message);
    } finally {setLoading(false);}
  }, []);
  useEffect(() => { void refresh(); }, [refresh, view]);
  const showCreate = (id = "") => {setInitialTask(id); setCreating(true);};

  return <div className="shell">
    <a className="skip" href="#main">Skip to content</a>
    <aside className="sidebar">
      <Link href="/" className="brand"><span className="brand-mark"><Flame size={24} aria-hidden="true"/></span>
        <span><b>PROMETHEUS</b><small>Prompt Evaluation Lab</small></span></Link>
      <nav aria-label="Workspace">
        <p className="nav-caption">WORKSPACE</p>
        {nav.map(({id, label, icon: Icon}) => <Link key={id} href={location(id, projectId, runId)}
          aria-current={view === id ? "page" : undefined} className={view === id ? "nav-link current" : "nav-link"}>
          <Icon size={18} aria-hidden="true"/><span>{label}</span>{view === id && <ChevronRight size={14} className="nav-arrow"/>}
        </Link>)}
      </nav>
      <div className="sidebar-bottom">
        <button className="nav-link help-link" onClick={() => setHelp(true)}><CircleHelp size={18}/> Evaluation protocol</button>
        <div className="local"><span className={error ? "dot offline" : "dot"}/>
          <div><strong>{error ? "API unavailable" : loading ? "Connecting" : "Local workspace"}</strong>
            <small>{error ? "Check the local service" : "Team 8 · Prompt Engineering"}</small></div></div>
      </div>
    </aside>
    <div className="main-shell">
      <div className="topbar"><div className="breadcrumb"><span>Workspace</span><ChevronRight size={13}/><b>{pageName}</b>
        {project && <><ChevronRight size={13}/><span className="crumb-project">{project.name}</span></>}</div>
        <span className="top-tag"><Database size={14}/> Local environment</span></div>
      <main id="main" className="main">
        {error && <><ErrorNotice message={error}/><button className="button secondary" onClick={() => void refresh()}>Retry connection</button></>}
        {loading && <p className="muted" role="status">Loading workspace…</p>}
        {!loading && !error && (view === "projects" ?
          <Projects projects={projects} tasks={tasks} create={showCreate}/> :
          !project || !task ? <><Heading label="WORKSPACE" title={pageName ?? "Workspace"} subtitle="Select a project to continue."/>
            <Empty title="No project selected" action={<Link href="/" className="button primary">Browse projects <Forward/></Link>}>
              Open a project from the workspace to access its task and experiments.
            </Empty></> :
          view === "lab" ? <Lab key={project.id} project={project} task={task} providers={providers}
            onStart={async id => {await refresh(); router.push(location("arena", project.id, id));}}/> :
          runId ? <Arena key={runId} runId={runId} view={view} project={project}
            link={target => location(target, project.id, runId)}/> :
          <><Heading label={project.name} title={pageName ?? "Experiment"} subtitle="Start an experiment from Task Lab."/>
            <Empty title="No experiment yet" action={<Link className="button primary" href={location("lab", project.id)}>Open Task Lab <Forward/></Link>}>
              Choose a dataset and provider to evaluate a baseline.
            </Empty></>)}
      </main>
    </div>
    {creating && <ProjectDialog tasks={tasks} initialTask={initialTask} onClose={() => setCreating(false)}
      onCreate={async item => {setCreating(false); await refresh(); router.push(location("lab", item.id));}}/>}
    {help && <Dialog title="Evaluation protocol" close={() => setHelp(false)}>
      <ol className="protocol"><li><b>Train · 12 cases</b><p>The generator receives a bounded sample of training failures.</p></li>
        <li><b>Validation · 6 cases</b><p>Aggregate strict pass counts select eligible candidates. A challenger must improve by at least one case.</p></li>
        <li><b>Holdout · 6 cases</b><p>Lock a finalist before verifying both prompts on the same unseen cases.</p></li></ol>
      <p className="muted">Fixture mode simulates model responses. The fictional benchmark labels await team review.</p>
    </Dialog>}
  </div>;
}

function Projects({tasks, projects, create}: {tasks: Task[]; projects: Project[]; create: (task?: string) => void}) {
  return <>
    <Heading label="PROMPT EVALUATION LAB" title="Projects"
      subtitle="Evaluate a baseline, evolve candidates, and verify a finalist with case-level evidence."
      action={<button className="button primary" onClick={() => create()}><Plus size={18}/> New project</button>}/>
    <section className="project-section" aria-labelledby="your-projects">
      <div className="section-heading"><div><h2 id="your-projects">Your projects</h2><p>Open a project to configure a task or review its runs.</p></div>
        <span className="count">{projects.length} {projects.length === 1 ? "project" : "projects"}</span></div>
      {projects.length === 0 ? <Empty title="Create your first project"
        action={<button className="button primary" onClick={() => create()}>Create project <Forward/></button>}>
        Start with one of the three benchmark tasks and a baseline prompt.
      </Empty> : <div className="panel project-list">{projects.map(project => {
        const task = tasks.find(item => item.id === project.task_id);
        const last = project.experiments[0];
        return <Link key={project.id} href={location("lab", project.id)} className="project-row">
          <span className="tile-icon"><TaskIcon type={project.task_id}/></span>
          <div className="grow"><strong>{project.name}</strong><small>{task?.title}</small></div>
          {last && <Status state={last.state}/>}<span className="runs-count">{project.experiments.length} {project.experiments.length === 1 ? "run" : "runs"}</span>
          <ArrowRight size={17}/>
        </Link>;
      })}</div>}
    </section>
    <section aria-labelledby="benchmarks">
      <div className="section-heading"><div><h2 id="benchmarks">Available benchmarks</h2><p>Draft synthetic datasets with deterministic scoring.</p></div>
        <BookOpenText size={20} className="muted" aria-hidden="true"/></div>
      <div className="benchmark-grid">{tasks.map(task => <button key={task.id} className="panel benchmark" onClick={() => create(task.id)}>
        <span className="tile-icon"><TaskIcon type={task.id}/></span>
        <h3>{task.title}</h3><p>{task.description}</p>
        <span className="benchmark-footer"><span>24 cases · Train / Validation / Holdout</span><ArrowDownRight size={16}/></span>
      </button>)}</div>
    </section>
  </>;
}

function Dialog({title, close, children}: {title: string; close: () => void; children: React.ReactNode}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {ref.current?.showModal();}, []);
  return <dialog ref={ref} onCancel={close} aria-labelledby="dialog-title">
    <div className="dialog-top"><h2 id="dialog-title">{title}</h2><button className="button quiet" onClick={close}>Close</button></div>
    {children}
  </dialog>;
}

function ProjectDialog({tasks, initialTask, onClose, onCreate}: {
  tasks: Task[]; initialTask: string; onClose: () => void; onCreate: (item: Project) => Promise<void>;
}) {
  const [name, setName] = useState("");
  const [task, setTask] = useState(initialTask || tasks[0]?.id || "");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(""); setPending(true);
    try {await onCreate(await api<Project>("/projects", {name, task_id: task}));}
    catch (failure) {setError((failure as Error).message);}
    finally {setPending(false);}
  }
  return <Dialog title="New project" close={onClose}><form onSubmit={submit} className="form">
    {error && <ErrorNotice message={error}/>}
    <label>Project name<input autoFocus required maxLength={100} value={name} onChange={event => setName(event.target.value)} placeholder="e.g. Support routing study"/></label>
    <label>Benchmark task<select value={task} onChange={event => setTask(event.target.value)}>{tasks.map(item =>
      <option key={item.id} value={item.id}>{item.title}</option>)}</select></label>
    <button className="button primary" disabled={pending} type="submit">{pending ? "Creating…" : "Create project"} <Forward/></button>
  </form></Dialog>;
}

function Lab({project, task, providers, onStart}: {
  project: Project; task: Task; providers: Provider[]; onStart: (id: string) => Promise<void>;
}) {
  const [dataset, setDataset] = useState<Dataset>();
  const [prompts, setPrompts] = useState<Prompt[]>([]);
  const [selected, setSelected] = useState<Prompt>();
  const [instruction, setInstruction] = useState("");
  const [model, setModel] = useState("fixture:fixture-standard");
  const [rounds, setRounds] = useState(2), [candidates, setCandidates] = useState(2), [budget, setBudget] = useState(120);
  const [confirm, setConfirm] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const requestKey = useRef<{payload: string; key: string} | null>(null);
  const [provider, modelId] = model.split(":");
  function choose(prompt: Prompt) {setSelected(prompt); setInstruction(prompt.instruction);}
  useEffect(() => {
    let active = true;
    Promise.all([api<Dataset[]>(`/datasets?task_id=${task.id}`), api<Prompt[]>(`/projects/${project.id}/prompts`)])
      .then(([datasets, versions]) => {
        if (!active) return;
        setDataset(datasets[0]); setPrompts(versions);
        const latestManual = versions.filter(item => ["baseline", "manual_edit"].includes(item.strategy)).at(-1);
        if (latestManual) choose(latestManual);
      }).catch(failure => {if (active) setError(failure.message);});
    return () => {active = false;};
  }, [project.id, task.id]);
  async function save() {
    if (!selected) throw new Error("Choose a prompt version.");
    if (selected.instruction === instruction.trim()) return selected;
    const version = await api<Prompt>(`/projects/${project.id}/prompts`, {parent_id: selected.id, instruction});
    setPrompts(items => items.some(item => item.id === version.id) ? items : [...items, version]);
    choose(version);
    return version;
  }
  async function perform(start: boolean) {
    setPending(true); setError(""); setNotice("");
    try {
      const version = await save();
      if (!start) {setNotice("Prompt version saved."); return;}
      if (!dataset) return;
      const body = {
        project_id: project.id, baseline_prompt_id: version.id, dataset_id: dataset.id,
        inference: {provider, model: modelId, temperature: 0, max_output_tokens: 256},
        evolution: {max_rounds: rounds, candidates_per_round: candidates},
        budget: {max_provider_attempts: budget}, confirm_live: confirm,
      };
      const payload = JSON.stringify(body);
      if (requestKey.current?.payload !== payload) requestKey.current = {key: crypto.randomUUID(), payload};
      const run = await api<StartResult>("/experiments", body, requestKey.current.key);
      await onStart(run.experiment_id);
    } catch (failure) {setError((failure as Error).message);}
    finally {setPending(false);}
  }
  return <>
    <Heading label={project.name} title="Task Lab" subtitle={task.description}/>
    {error && <ErrorNotice message={error}/>}
    <div className="lab-grid">
      <div className="stack">
        <section className="panel padded"><div className="section-heading"><div><h2>Baseline prompt</h2><p>Choose a version or save the edited instruction as a child.</p></div><TaskIcon type={task.id}/></div>
          <div className="form"><label>Prompt version
            <select disabled={!prompts.length || pending} value={selected?.id ?? ""} onChange={event => {
              const version = prompts.find(item => item.id === event.target.value);
              if (version) choose(version);
            }}>{prompts.map((prompt, index) => <option key={prompt.id} value={prompt.id}>Version {index + 1} · {prompt.strategy.replaceAll("_", " ")}</option>)}</select>
          </label>
            <label>Editable instruction<textarea rows={6} maxLength={4000} value={instruction} onChange={event => setInstruction(event.target.value)}/></label>
            <div className="editor-footer"><span className="muted">{instruction.length.toLocaleString()} / 4,000 characters</span>
              <button className="button secondary" disabled={pending || !instruction.trim() || instruction.trim() === selected?.instruction}
                onClick={() => void perform(false)}>Save version</button></div>
            {notice && <p role="status" className="muted">{notice}</p>}
          </div>
        </section>
        <section className="panel padded"><div className="section-heading"><div><h2>Benchmark contract</h2><p>{task.title} · Task v{task.version}</p></div></div>
          {dataset && <><div className="split-grid">{Object.entries(dataset.splits).map(([split, count]) =>
            <div key={split}><strong>{count}</strong><span>{split}</span></div>)}</div>
          <p className="muted small">Dataset v{dataset.version} · Draft synthetic labels</p>
          <details><summary>Training example</summary><Code value={dataset.train_example}/></details>
          <details><summary>Dataset manifest</summary><Code value={dataset.manifest_hash}/></details></>}
          <details><summary>Input schema</summary><Code value={task.input_schema}/></details>
          <details><summary>Output schema</summary><Code value={task.output_schema}/></details>
        </section>
      </div>
      <section className="panel padded settings"><div className="section-heading"><div><h2>Run configuration</h2><p>Settings are frozen when the experiment starts.</p></div></div>
        <form className="form" onSubmit={event => {event.preventDefault(); void perform(true);}}>
          <label>Provider and model<select value={model} onChange={event => {setModel(event.target.value); setConfirm(false);}}>
            {providers.map(option => <optgroup key={option.id} label={option.mode}>
              {option.models.map(item => <option key={item} value={option.id + ":" + item}>{item}</option>)}
              {!option.models.length && <option value={option.id + ":unavailable"} disabled>Gemini unavailable</option>}
            </optgroup>)}</select></label>
          <Mode mode={provider === "gemini" ? "LIVE" : "FIXTURE / SIMULATED"}/>
          {provider === "gemini" && <label className="check"><input type="checkbox" checked={confirm} required onChange={event => setConfirm(event.target.checked)}/>
            Send the prompt and synthetic benchmark inputs to Gemini.</label>}
          <div className="field-grid"><label>Rounds<input type="number" min={1} max={3} value={rounds || ""} required onChange={event => setRounds(Number(event.target.value))}/></label>
            <label>Candidates / round<input type="number" min={1} max={3} value={candidates || ""} required onChange={event => setCandidates(Number(event.target.value))}/></label></div>
          <label>Attempt limit<input type="number" min={31} max={200} value={budget || ""} required onChange={event => setBudget(Number(event.target.value))}/></label>
          <div className="estimate"><span>Full workflow before retries</span><strong>≤ {maxCalls(rounds, candidates)} calls</strong>
            <small>Includes up to 12 reserved holdout calls. The attempt cap and earlier stops can shorten the run.</small></div>
          <button className="button primary" type="submit" disabled={pending || !dataset || !instruction.trim()}>{pending ? "Working…" : "Start experiment"} <Forward/></button>
        </form>
      </section>
    </div>
    {project.experiments.length > 0 && <section className="history"><div className="section-heading"><div><h2>Experiment history</h2></div></div>
      <div className="panel">{project.experiments.map(run => <Link className="project-row" key={run.id} href={location("arena", project.id, run.id)}>
        <div className="grow"><strong>{new Date(run.created_at).toLocaleString()}</strong><small>{run.id.slice(0, 8)}</small></div>
        <Mode mode={run.mode}/><Status state={run.state}/><Forward/></Link>)}</div></section>}
  </>;
}
