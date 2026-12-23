import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { openBridge } from "./bridge";
import { connectSpeech } from "./speech";
import { createDeskStore } from "./store";
import { watchSwipes } from "./swipe";
import "./index.css";

// Open the bridge before the first render, so `ready` goes out as early as possible.
const bridge = openBridge();
connectSpeech(bridge);
const store = createDeskStore(bridge);
watchSwipes(store);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App store={store} />
  </StrictMode>,
);
