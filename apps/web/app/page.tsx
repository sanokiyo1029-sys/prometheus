import {Suspense} from "react";
import {Workspace} from "../components/workspace";

export default function Home() {
  return <Suspense fallback={<main className="splash">Loading PROMETHEUS…</main>}><Workspace /></Suspense>;
}
