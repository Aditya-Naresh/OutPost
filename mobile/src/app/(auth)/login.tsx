import { Link } from 'expo-router';
import { useState } from 'react';
import { Text } from 'react-native';

import { ApiError } from '@/api/client';
import { useSession } from '@/auth/session';
import { Button, ErrorText, Field, Screen, styles } from '@/ui/components';
import { colors } from '@/ui/theme';

export default function Login() {
  const signIn = useSession((s) => s.signIn);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await signIn(email, password);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.code === 'RATE_LIMITED'
            ? 'Too many attempts. Wait a minute and try again.'
            : err.message
          : 'Cannot reach the server. Check your connection.',
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <Screen style={{ justifyContent: 'center' }}>
      <Text style={styles.title}>Outpost</Text>
      <Text style={styles.subtle}>Coordinate your field team, online or off.</Text>
      <Field label="Email" value={email} onChangeText={setEmail} autoCapitalize="none" keyboardType="email-address" autoComplete="email" />
      <Field label="Password" value={password} onChangeText={setPassword} secureTextEntry autoComplete="password" />
      <ErrorText>{error}</ErrorText>
      <Button title="Sign in" onPress={submit} busy={busy} disabled={!email || !password} />
      <Link href="/register" style={{ color: colors.primary, textAlign: 'center' }}>
        New here? Create an account
      </Link>
    </Screen>
  );
}
