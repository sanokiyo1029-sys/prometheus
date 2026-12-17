import {ArrowRight, CircleAlert, FlaskConical, FolderOpen, Layers3, MessagesSquare, ScanText} from "lucide-react";
import type {ReactNode} from "react";
import {human, stateName} from "../lib/display";

export const taskIcons = {ticket_classification: MessagesSquare, order_extraction: ScanText, grounded_qa: Layers3};
export function TaskIcon({type, size = 19}: {type: string; size?: number}) {
  const Icon = taskIcons[type as keyof typeof taskIcons] ?? FlaskConical;
  return <Icon size={size} aria-hidden="true"/>;
}

export function ErrorNotice({message}: {message: string}) {
  return <div className="notice error" role="alert"><CircleAlert size={18}/><span>{message}</span></div>;
}

export function Mode({mode}: {mode: string}) {
  return <span className={mode === "LIVE" ? "mode live" : "mode"}><span className="dot"/>{mode}</span>;
}

export function Status({state}: {state: string}) {
  return <span className={`status ${state}`}><span className="dot"/>{stateName[state] ?? human(state)}</span>;
}

export function Heading({label, title, subtitle, action}: {label: string; title: string; subtitle: string; action?: ReactNode}) {
  return <header className="page-heading">
    <div><p className="eyebrow">{label}</p><h1>{title}</h1><p className="page-subtitle">{subtitle}</p></div>{action}
  </header>;
}

export function Empty({title, children, action}: {title: string; children: ReactNode; action?: ReactNode}) {
  return <div className="empty"><div className="empty-icon"><FolderOpen size={22}/></div>
    <h3>{title}</h3><p>{children}</p>{action}</div>;
}

export function Code({value}: {value: unknown}) {
  return <pre className="code">{typeof value === "string" ? value : JSON.stringify(value, null, 2)}</pre>;
}

export function Forward() {
  return <ArrowRight size={16} aria-hidden="true"/>;
}
