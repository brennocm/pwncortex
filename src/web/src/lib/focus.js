import { createContext, useContext, useEffect } from "react";

/** What the operator is looking at; sent to the AI assistant as context. */
export const FocusContext = createContext({ focus: null, setFocus: () => {} });

export function useAIFocus(text) {
  const { setFocus } = useContext(FocusContext);
  useEffect(() => {
    setFocus(text || null);
    return () => setFocus(null);
  }, [text, setFocus]);
}
