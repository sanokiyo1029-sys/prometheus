export type Task = {
  id: string; title: string; description: string; baseline: string;
  version: string; input_schema: object; output_schema: object;
};
export type Dataset = {
  id: string; version: string; manifest_hash: string; source: string;
  splits: Record<string, number>; train_example: {case_key: string; input: object; reference: object};
};
export type Provider = {id: string; available: boolean; models: string[]; mode: string};
export type RunListItem = {id: string; state: string; mode: string; created_at: string};
export type Project = {id: string; name: string; task_id: string; experiments: RunListItem[]};
export type Prompt = {id: string; parent_id: string | null; instruction: string; strategy: string; rationale: string};
export type Run = RunListItem & {
  project_id: string; baseline_id: string; finalist_id: string | null; locked_at: string | null;
  config_hash: string; attempt_count: number; stop_reason: string | null; last_error: string | null;
  config: {mode: string; manifest_hash: string; inference: {model: string; provider: string; temperature: number};
    budget: {max_provider_attempts: number}; policy: string; dataset_version: string};
  jobs: {id: string; kind: string; status: string; progress: {cases_recorded?: number}; last_error: string | null}[];
};
export type Metrics = {
  complete: boolean; received: number; scheduled: number; passed: number; strict_rate: number | null;
  schema_valid: number; format_rate: number | null; failure_counts: Record<string, number>;
  provider_errors: number; refusals: number; attempt_count: number;
  field_matches: {matched: number; total: number}; challenge: {passed: number; received: number};
  latency_ms: {median: number | null; samples: number};
  tokens: Record<"input" | "output", {total: number | null; reported_calls: number}>;
};
export type Evaluation = {id: string; prompt_id: string; split: string; metrics: Metrics};
export type Round = {
  id: string; ordinal: number; previous_champion_id: string; chosen_prompt_id: string | null;
  decision: {tie_break?: string; validation_size?: number};
  candidates: {id: string; prompt_id: string | null; ordinal: number; status: string; reason: string | null; targeted_codes: string[]}[];
};
export type Case = {
  id: string; case_key: string; status: string; tags: string[]; input: object; reference: object;
  response_text: string | null; parsed: object | null; failure_codes: string[];
  score: {passed?: boolean; schema_valid?: boolean};
  attempts: {ordinal: number; status: string; error_code: string | null; latency_ms: number | null;
    request_hash: string; usage: object | null; metadata_json: object | null}[];
};
export type CasePage = {mode: string; split: string; items: Case[]};
type PairedCase = {
  case_key: string; baseline_passed: boolean; finalist_passed: boolean;
  outcome: "both_pass" | "baseline_only" | "finalist_only" | "both_fail";
};
export type Report = {
  experiment: Run; mode: string; baseline: Evaluation; finalist: Evaluation; tested_prompt: Prompt;
  paired: Record<PairedCase["outcome"], number>; paired_cases: PairedCase[];
  same_prompt: boolean; delta_percentage_points: number; limitations: string;
};
export type StartResult = {experiment_id: string; job_id: string; state: string};

export function apiUrl(path: string) {
  return (process.env.NEXT_PUBLIC_API_ORIGIN ?? "http://localhost:8001") + "/api/v1" + path;
}

export async function api<T>(path: string, body?: object, key?: string): Promise<T> {
  const headers: Record<string, string> = {};
  if (body) headers["Content-Type"] = "application/json";
  if (key) headers["Idempotency-Key"] = key;
  let response;
  try {
    response = await fetch(apiUrl(path), {method: body ? "POST" : "GET", headers,
      body: body ? JSON.stringify(body) : undefined, cache: "no-store"});
  } catch {
    throw new Error("The API could not be reached. Check that the local backend is running.");
  }
  const data = await response.json();
  if (!response.ok) throw new Error(data.error?.message ?? "The request failed.");
  return data as T;
}
