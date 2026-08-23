/**
 * Data-fetching primitives.
 *
 * One place decides how a request becomes loading / success / empty / error
 * state, so no screen has to reimplement it and none can forget a state
 * (docs/11_FRONTEND_UI.md sections 47, 48, 49, 64).
 *
 * Reads use `useQuery`; writes use `useMutation`. The split matters: a read
 * runs on its own when its inputs change, while a write must only ever run
 * because a person asked for it.
 */

import { useCallback, useEffect, useRef, useState } from 'react';

export interface QueryState<T> {
  data: T | null;
  /** True on the first load only; a refresh keeps the previous data visible. */
  isLoading: boolean;
  /** True while any request is in flight, including a background refresh. */
  isFetching: boolean;
  error: unknown;
  refetch: () => void;
}

/**
 * Run an async read and track its state.
 *
 * `deps` behaves like a useEffect dependency list: change one and the read
 * runs again. The previous result stays on screen during the refetch so the
 * layout does not collapse to a skeleton on every filter keystroke.
 *
 * An in-flight request is aborted when the inputs change or the component
 * unmounts, so a slow earlier response can never overwrite a newer one.
 */
export function useQuery<T>(
  fetcher: (signal: AbortSignal) => Promise<T>,
  deps: readonly unknown[],
  options: { enabled?: boolean } = {},
): QueryState<T> {
  const enabled = options.enabled ?? true;

  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [isFetching, setIsFetching] = useState(enabled);
  const [hasLoaded, setHasLoaded] = useState(false);
  const [reloadToken, setReloadToken] = useState(0);

  // Held in a ref so changing the fetcher identity on every render (the
  // normal case for an inline arrow function) does not retrigger the read.
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  useEffect(() => {
    if (!enabled) {
      setIsFetching(false);
      return;
    }
    const controller = new AbortController();
    let active = true;
    setIsFetching(true);

    fetcherRef
      .current(controller.signal)
      .then((result) => {
        if (!active) return;
        setData(result);
        setError(null);
      })
      .catch((cause: unknown) => {
        // An aborted request was withdrawn deliberately; reporting it as a
        // failure would show an error the user did not cause.
        if (!active || controller.signal.aborted) return;
        setError(cause);
      })
      .finally(() => {
        if (!active) return;
        setIsFetching(false);
        setHasLoaded(true);
      });

    return () => {
      active = false;
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, reloadToken, ...deps]);

  const refetch = useCallback(() => setReloadToken((token) => token + 1), []);

  return {
    data,
    isLoading: enabled && !hasLoaded && isFetching,
    isFetching,
    error,
    refetch,
  };
}

export interface MutationState<TArgs extends unknown[], TResult> {
  run: (...args: TArgs) => Promise<TResult>;
  isPending: boolean;
  error: unknown;
  reset: () => void;
}

/**
 * Run a write on demand.
 *
 * The returned promise rejects on failure and callers must let it: success UI
 * may only appear after the backend confirmed success
 * (docs/11_FRONTEND_UI.md section 67).
 */
export function useMutation<TArgs extends unknown[], TResult>(
  action: (...args: TArgs) => Promise<TResult>,
): MutationState<TArgs, TResult> {
  const [isPending, setIsPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const actionRef = useRef(action);
  actionRef.current = action;

  const run = useCallback(async (...args: TArgs): Promise<TResult> => {
    setIsPending(true);
    setError(null);
    try {
      const result = await actionRef.current(...args);
      return result;
    } catch (cause) {
      if (mounted.current) setError(cause);
      throw cause;
    } finally {
      if (mounted.current) setIsPending(false);
    }
  }, []);

  const reset = useCallback(() => setError(null), []);

  return { run, isPending, error, reset };
}
