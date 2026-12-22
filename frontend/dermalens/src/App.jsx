import { useEffect, useState } from "react";
import Home from "./pages/Home";
import Evaluation from "./pages/Evaluation";
import Milestones from "./pages/Milestones";
import MetricsPage from "./components/MetricsPage";
import Architecture from "./pages/Architecture";

function getPage() {
  const path = window.location.pathname.replace(/\/$/, "") || "/";

  if (path === "/evaluation") {
    return "evaluation";
  }

  if (path === "/milestones") {
    return "milestones";
  }

  if (path === "/architecture") {
    return "architecture";
  }

  if (path === "/metrics") {
    return "metrics";
  }

  return "home";
}

function App() {
  const [page, setPage] = useState(getPage);

  useEffect(() => {
    const handleNavigation = () => {
      setPage(getPage());
      window.scrollTo(0, 0);
    };

    window.addEventListener("popstate", handleNavigation);

    return () => {
      window.removeEventListener("popstate", handleNavigation);
    };
  }, []);

  useEffect(() => {
    if (page === "evaluation") {
      document.title = "DermaLens | Evaluation";
    } else if (page === "milestones") {
      document.title = "DermaLens | Milestones";
    } else if (page === "architecture") {
      document.title = "DermaLens | System Architecture";
    } else if (page === "metrics") {
      document.title = "DermaLens | Reliability Metrics";
    } else {
      document.title = "DermaLens";
    }
  }, [page]);

  if (page === "evaluation") {
    return <Evaluation />;
  }

  if (page === "milestones") {
    return <Milestones />;
  }

  if (page === "architecture") {
    return <Architecture />;
  }

  if (page === "metrics") {
    return <MetricsPage />;
  }

  return <Home />;
}

export default App;
