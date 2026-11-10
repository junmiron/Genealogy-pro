import { createRoot } from "react-dom/client";

import "./styles.css";
import { Dashboard } from "./views/dashboard";
import { PersonPageView } from "./views/person-page";
import { ReviewQueue } from "./views/review-queue";

createRoot(document.getElementById("root")!).render(
  <div className="shell">
    <header>
      <h1>Genealogy Pro</h1>
      <p>Local-first research. Every conclusion cites its source.</p>
    </header>
    <Dashboard />
    <PersonPageView />
    <ReviewQueue />
  </div>
);
