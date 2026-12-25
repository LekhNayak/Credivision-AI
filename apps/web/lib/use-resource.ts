"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "./api/client";

export type Resource<T> = {
  data: T | undefined;
  error: ApiError | undefined;
  loading: boolean;
  reload: () => Promise<void>;
  setData: (data: T) => void;
};

/** Loads data once, and again every `pollMs` while the tab is visible. Keeps old data on error. */
export function useResource<T>(load: () => Promise<T>, pollMs?: number): Resource<T> {
  const [state, setState] = useState<{ data?: T; error?: ApiError; loading: boolean }>({
    loading: true,
  });
  const latest = useRef(load);
  useEffect(() => {
    latest.current = load;
  });

  const reload = useCallback(async () => {
    try {
      const data = await latest.current();
      setState({ data, loading: false });
    } catch (error) {
      const known =
        error instanceof ApiError ? error : new ApiError("INTERNAL_ERROR", String(error), 500);
      setState((old) => ({ data: old.data, error: known, loading: false }));
    }
  }, []);

  useEffect(() => {
    // The first load after mount. State changes only when the request ends.
    void reload();
    const timer = pollMs
      ? setInterval(() => document.visibilityState === "visible" && void reload(), pollMs)
      : undefined;
    const online = () => void reload();
    window.addEventListener("online", online);
    return () => {
      clearInterval(timer);
      window.removeEventListener("online", online);
    };
  }, [reload, pollMs]);

  const setData = useCallback((data: T) => setState({ data, loading: false }), []);
  return { data: state.data, error: state.error, loading: state.loading, reload, setData };
}
