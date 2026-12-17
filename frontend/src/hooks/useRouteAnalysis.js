import { useCallback, useEffect, useRef, useState } from 'react';
import { analyzeRoutes } from '../services/api';

/**
 * Manage route weather analysis requests with AbortController cancellation
 * of stale requests, route selection state, and retry support.
 */
export function useRouteAnalysis() {
  const [data, setData] = useState(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState(null);
  const [selectedRouteId, setSelectedRouteId] = useState(null);

  const abortControllerRef = useRef(null);
  const lastParamsRef = useRef(null);

  useEffect(() => {
    return () => {
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
    };
  }, []);

  const analyze = useCallback(async (params) => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }

    const controller = new AbortController();
    abortControllerRef.current = controller;
    lastParamsRef.current = params;

    setIsLoading(true);
    setError(null);

    try {
      const result = await analyzeRoutes(params, { signal: controller.signal });

      // Only apply state if this request is still the active one
      if (abortControllerRef.current !== controller) {
        return null;
      }

      const defaultRouteId =
        result?.recommendation?.recommended_route_id ||
        result?.routes?.[0]?.route_id ||
        null;

      setData(result);
      setSelectedRouteId(defaultRouteId);
      setIsLoading(false);
      return result;
    } catch (err) {
      if (err?.name === 'AbortError') {
        return null;
      }

      if (abortControllerRef.current !== controller) {
        return null;
      }

      setError({
        message: err?.message || 'An unexpected error occurred while analyzing routes.',
        status: err?.status || 0,
      });
      setIsLoading(false);
      return null;
    }
  }, []);

  const retry = useCallback(() => {
    if (lastParamsRef.current) {
      return analyze(lastParamsRef.current);
    }
    return Promise.resolve(null);
  }, [analyze]);

  const clearError = useCallback(() => {
    setError(null);
  }, []);

  return {
    data,
    isLoading,
    error,
    selectedRouteId,
    setSelectedRouteId,
    analyze,
    retry,
    clearError,
  };
}
