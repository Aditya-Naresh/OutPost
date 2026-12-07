export const colors = {
  bg: '#F6F7F9',
  card: '#FFFFFF',
  text: '#14171F',
  muted: '#5C6370',
  border: '#E2E5EA',
  primary: '#1F6FEB',
  primaryText: '#FFFFFF',
  danger: '#C62828',
  pending: '#B26A00',
  synced: '#1B7F3B',
  conflict: '#C62828',
  offline: '#5C6370',
};

export const space = (n: number) => n * 4;

export const STATUS_LABEL: Record<string, string> = {
  todo: 'To do',
  in_progress: 'In progress',
  review: 'Review',
  done: 'Done',
};

export const PRIORITY_LABEL: Record<string, string> = {
  low: 'Low',
  medium: 'Medium',
  high: 'High',
  critical: 'Critical',
};
