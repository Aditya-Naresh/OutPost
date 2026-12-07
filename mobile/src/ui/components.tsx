import type { ReactNode } from 'react';
import {
  ActivityIndicator,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
  type TextInputProps,
  type ViewStyle,
} from 'react-native';

import type { SyncState } from '@/db/repos';
import { useSyncStatus } from '@/sync/store';

import { colors, space } from './theme';

export function Screen({ children, style }: { children: ReactNode; style?: ViewStyle }) {
  return <View style={[styles.screen, style]}>{children}</View>;
}

export function Button({
  title,
  onPress,
  kind = 'primary',
  disabled,
  busy,
}: {
  title: string;
  onPress: () => void;
  kind?: 'primary' | 'secondary' | 'danger';
  disabled?: boolean;
  busy?: boolean;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      onPress={onPress}
      disabled={disabled || busy}
      style={({ pressed }) => [
        styles.button,
        kind === 'secondary' && styles.buttonSecondary,
        kind === 'danger' && styles.buttonDanger,
        (pressed || disabled) && { opacity: 0.6 },
      ]}
    >
      {busy ? (
        <ActivityIndicator color={kind === 'secondary' ? colors.primary : colors.primaryText} />
      ) : (
        <Text style={[styles.buttonText, kind === 'secondary' && { color: colors.primary }]}>{title}</Text>
      )}
    </Pressable>
  );
}

export function Field(props: TextInputProps & { label: string }) {
  const { label, ...rest } = props;
  return (
    <View style={{ gap: space(1) }}>
      <Text style={styles.label}>{label}</Text>
      <TextInput placeholderTextColor={colors.muted} style={styles.input} {...rest} />
    </View>
  );
}

export function ErrorText({ children }: { children: ReactNode }) {
  if (!children) return null;
  return <Text style={{ color: colors.danger }}>{children}</Text>;
}

export function EmptyState({ title, body, action }: { title: string; body: string; action?: ReactNode }) {
  return (
    <View style={styles.empty}>
      <Text style={styles.emptyTitle}>{title}</Text>
      <Text style={styles.emptyBody}>{body}</Text>
      {action}
    </View>
  );
}

/** Per-item sync marker: pending, synced, conflict or failed. */
export function StateMarker({ state }: { state: SyncState }) {
  const map = {
    synced: { label: 'Synced', color: colors.synced },
    pending: { label: 'Pending', color: colors.pending },
    conflict: { label: 'Conflict', color: colors.conflict },
    error: { label: 'Failed', color: colors.danger },
  } as const;
  const { label, color } = map[state];
  return (
    <View style={[styles.pill, { borderColor: color }]} accessibilityLabel={`Sync state: ${label}`}>
      <Text style={{ color, fontSize: 12, fontWeight: '600' }}>{label}</Text>
    </View>
  );
}

/** Global connectivity and outbox indicator. */
export function SyncBadge() {
  const { online, syncing, pendingCount } = useSyncStatus();
  const color = !online ? colors.offline : pendingCount ? colors.pending : colors.synced;
  const label = !online
    ? `Offline · ${pendingCount} pending`
    : syncing
      ? 'Syncing…'
      : pendingCount
        ? `${pendingCount} pending`
        : 'All synced';
  return (
    <View style={[styles.pill, { borderColor: color }]} accessibilityLabel={label}>
      <Text style={{ color, fontSize: 12, fontWeight: '600' }}>{label}</Text>
    </View>
  );
}

export function Card({ children, onPress }: { children: ReactNode; onPress?: () => void }) {
  return (
    <Pressable onPress={onPress} disabled={!onPress} style={({ pressed }) => [styles.card, pressed && { opacity: 0.8 }]}>
      {children}
    </Pressable>
  );
}

export function Chips<T extends string>({
  options,
  value,
  onChange,
  labels,
}: {
  options: readonly T[];
  value: T | null;
  onChange: (v: T) => void;
  labels?: Record<string, string>;
}) {
  return (
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(2) }}>
      {options.map((option) => (
        <Pressable
          key={option}
          onPress={() => onChange(option)}
          style={[styles.chip, value === option && styles.chipActive]}
          accessibilityState={{ selected: value === option }}
        >
          <Text style={{ color: value === option ? colors.primaryText : colors.text }}>
            {labels?.[option] ?? option}
          </Text>
        </Pressable>
      ))}
    </View>
  );
}

export const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg, padding: space(4), gap: space(3) },
  button: {
    backgroundColor: colors.primary,
    paddingVertical: space(3),
    paddingHorizontal: space(4),
    borderRadius: 8,
    alignItems: 'center',
  },
  buttonSecondary: { backgroundColor: 'transparent', borderWidth: 1, borderColor: colors.primary },
  buttonDanger: { backgroundColor: colors.danger },
  buttonText: { color: colors.primaryText, fontWeight: '600', fontSize: 16 },
  label: { color: colors.muted, fontSize: 13, fontWeight: '600' },
  input: {
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 8,
    padding: space(3),
    fontSize: 16,
    color: colors.text,
  },
  empty: { alignItems: 'center', padding: space(8), gap: space(3) },
  emptyTitle: { fontSize: 18, fontWeight: '600', color: colors.text },
  emptyBody: { color: colors.muted, textAlign: 'center' },
  pill: { borderWidth: 1, borderRadius: 999, paddingHorizontal: space(2), paddingVertical: 2, alignSelf: 'flex-start' },
  card: {
    backgroundColor: colors.card,
    borderRadius: 10,
    padding: space(4),
    borderWidth: 1,
    borderColor: colors.border,
    gap: space(1),
  },
  chip: {
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 999,
    paddingVertical: space(1.5),
    paddingHorizontal: space(3),
    backgroundColor: colors.card,
  },
  chipActive: { backgroundColor: colors.primary, borderColor: colors.primary },
  title: { fontSize: 22, fontWeight: '700', color: colors.text },
  subtle: { color: colors.muted },
});
