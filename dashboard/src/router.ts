import { useEffect, useState } from "react";

// Hash routing: works under the gateway's /ui/ mount without any server configuration.
const read = () => window.location.hash.replace(/^#/, "") || "/";

export function useRoute(): string {
  const [route, setRoute] = useState(read);
  useEffect(() => {
    const on = () => {
      setRoute(read());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}

export const go = (route: string) => {
  window.location.hash = route;
};
