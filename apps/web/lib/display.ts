export const ACTIVE = new Set(["queued", "evaluating_baseline", "evolving", "verifying_holdout", "canceling"]);
export const stateName: Record<string, string> = {
  queued: "Queued", evaluating_baseline: "Evaluating baseline", evolving: "Evolving prompts",
  awaiting_lock: "Awaiting lock", locked: "Finalist locked", verifying_holdout: "Verifying holdout",
  completed: "Completed", failed: "Failed", canceling: "Canceling", canceled: "Canceled",
};

export function human(value: string) {
  return value.replaceAll("_", " ").replace(/^./, first => first.toUpperCase());
}

export function percentage(rate: number | null) {
  return rate === null ? "—" : new Intl.NumberFormat("en", {style: "percent", maximumFractionDigits: 1}).format(rate);
}

export function maxCalls(rounds: number, candidates: number) {
  return 18 + rounds * (18 * candidates + 1) + 12;
}

// LCS keeps unchanged lines visible around inserted and removed lines.
export function textDiff(before: string, after: string) {
  const a = before.split("\n"), b = after.split("\n");
  const table = Array.from({length: a.length + 1}, () => new Uint16Array(b.length + 1));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      table[i][j] = a[i] === b[j] ? 1 + table[i + 1][j + 1] : Math.max(table[i + 1][j], table[i][j + 1]);
    }
  }
  const lines: {kind: "same" | "added" | "removed"; text: string}[] = [];
  let i = 0, j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) {
      lines.push({kind: "same", text: a[i++]});
      j++;
    } else if (j < b.length && (i === a.length || table[i][j + 1] > table[i + 1][j])) {
      lines.push({kind: "added", text: b[j++]});
    } else {
      lines.push({kind: "removed", text: a[i++]});
    }
  }
  return lines;
}
