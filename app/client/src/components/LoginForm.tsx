import { useRef, useState, type FormEvent } from 'react';
import { login } from '../lib/api';

export function LoginForm({ onSuccess }: { onSuccess: () => void }) {
  const field = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event: FormEvent) {
    event.preventDefault();
    const input = field.current;
    if (busy || !input?.value) return;
    setBusy(true);
    setError('');
    try {
      await login(input.value);
      input.value = '';
      onSuccess();
    } catch (err) {
      setError(err instanceof Error && !(err instanceof TypeError)
        ? err.message : '暂时无法登录，请稍后重试。');
      setBusy(false);
      input.select();
    }
  }

  return (
    <main className="login">
      <form onSubmit={submit}>
        <label htmlFor="passphrase">访问口令</label>
        <div>
          <input id="passphrase" ref={field} type="password" autoComplete="current-password"
            required autoFocus readOnly={busy} aria-describedby="login-error" />
          <button type="submit" disabled={busy}>{busy ? '验证中' : '进入'}</button>
        </div>
        <p id="login-error" role="alert">{error}</p>
      </form>
    </main>
  );
}
