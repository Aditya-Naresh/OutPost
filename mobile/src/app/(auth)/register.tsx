import { useState } from 'react';

import { ApiError } from '@/api/client';
import { useSession } from '@/auth/session';
import { Button, ErrorText, Field, Screen } from '@/ui/components';

function describe(err: unknown): string {
  if (!(err instanceof ApiError)) return 'Cannot reach the server. Check your connection.';
  if (err.code === 'EMAIL_TAKEN') return 'An account with this email already exists.';
  const details = Object.values(err.details ?? {}).flat().join(' ');
  return details || err.message;
}

export default function Register() {
  const register = useSession((s) => s.register);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await register(email, password, name);
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Screen>
      <Field label="Display name" value={name} onChangeText={setName} autoComplete="name" />
      <Field label="Email" value={email} onChangeText={setEmail} autoCapitalize="none" keyboardType="email-address" />
      <Field label="Password (12+ characters)" value={password} onChangeText={setPassword} secureTextEntry autoComplete="new-password" />
      <ErrorText>{error}</ErrorText>
      <Button title="Create account" onPress={submit} busy={busy} disabled={!name || !email || password.length < 12} />
    </Screen>
  );
}
