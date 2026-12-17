import type {Metadata} from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "PROMETHEUS | Prompt Evaluation Lab",
  description: "Test, evolve, and verify prompts with labeled evidence.",
};

export default function RootLayout({children}: Readonly<{children: React.ReactNode}>) {
  return <html lang="en"><body>{children}</body></html>;
}
