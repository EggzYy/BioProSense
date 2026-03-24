import { useState, useCallback } from 'react';

/**
 * Persists state to localStorage with type safety.
 * Falls back to initialValue if the key doesn't exist or parsing fails.
 *
 * @param key - The localStorage key
 * @param initialValue - Default value when key is absent
 * @returns A stateful value and a setter, mirroring useState
 */
export function useLocalStorage<T>(
  key: string,
  initialValue: T,
): [T, (value: T | ((prev: T) => T)) => void] {
  const [storedValue, setStoredValue] = useState<T>(() => {
    try {
      const item = window.localStorage.getItem(key);
      return item !== null ? (JSON.parse(item) as T) : initialValue;
    } catch {
      return initialValue;
    }
  });

  const setValue = useCallback(
    (value: T | ((prev: T) => T)) => {
      setStoredValue((prev) => {
        const nextValue = value instanceof Function ? value(prev) : value;
        try {
          window.localStorage.setItem(key, JSON.stringify(nextValue));
        } catch {
          // Quota exceeded or other storage error — state still updates in memory
        }
        return nextValue;
      });
    },
    [key],
  );

  return [storedValue, setValue];
}
