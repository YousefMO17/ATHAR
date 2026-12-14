import { createRoot } from "react-dom/client";
import "uplot/dist/uPlot.min.css";
import "./styles.css";
import { App } from "./App";
import { connect } from "./store";

connect();
createRoot(document.getElementById("root")!).render(<App />);
