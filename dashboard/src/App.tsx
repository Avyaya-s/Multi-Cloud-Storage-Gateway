import { ToastProvider } from "./components/Bits";
import { Dashboard } from "./pages/Dashboard";
import { Landing } from "./pages/Landing";
import { useRoute } from "./router";

export default function App() {
  const route = useRoute();
  return (
    <ToastProvider>
      {route.startsWith("/app") ? <Dashboard route={route} /> : <Landing />}
    </ToastProvider>
  );
}
