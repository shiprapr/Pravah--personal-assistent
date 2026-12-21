import { createContext, useCallback, useContext, useState, type ReactNode } from 'react';

type Toast = { id: number; title: string; body?: string; kind?: 'error' | 'info' };
type Push = (t: Omit<Toast, 'id'>) => void;

const ToastContext = createContext<Push>(() => {});

/** Small notification bubbles at the top of the screen (errors, device problems). */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const dismiss = (id: number) => setToasts((all) => all.filter((t) => t.id !== id));
  const push = useCallback<Push>((t) => {
    const id = Date.now() + Math.random();
    setToasts((all) => [...all.slice(-2), { ...t, id }]);
    setTimeout(() => dismiss(id), 9000);
  }, []);

  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => (
          <button key={t.id} className={`toast glass ${t.kind ?? 'info'}`} onClick={() => dismiss(t.id)}>
            <strong>{t.title}</strong>
            {t.body && <span>{t.body}</span>}
          </button>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export const useToast = () => useContext(ToastContext);
