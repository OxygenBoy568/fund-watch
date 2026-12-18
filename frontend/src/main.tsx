import { createRoot } from "react-dom/client";
import { useState, useEffect } from "react";
import { Market } from "./Market";
import { Watch } from "./Watch";
import { Research } from "./Jobs";
import { DetailHost } from "./Detail";
import { page, Fault } from "./ui";
import { startWatch, useWatch } from "./watchlist";

function App() {
  const [offline, set] = useState(!navigator.onLine);
  const store = useWatch();
  useEffect(() => {
    function sync() {
      set(!navigator.onLine);
    }
    window.addEventListener("offline", sync);
    window.addEventListener("online", sync);
    return () => {
      window.removeEventListener("offline", sync);
      window.removeEventListener("online", sync);
    };
  }, []);
  return (
    <div className={"app " + page}>
      {(offline || store.error) && (
        <div className="alert">
          <Fault error={store.error || "网络离线，部分数据无法更新"} />
        </div>
      )}
      {page === "overview" ? (
        <Market />
      ) : page === "watch" ? (
        <Watch />
      ) : (
        <Research />
      )}
      <DetailHost />
    </div>
  );
}
startWatch();
createRoot(document.getElementById("root")!).render(<App />);
