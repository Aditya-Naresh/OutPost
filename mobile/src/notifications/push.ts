/**
 * Push registration and notification deep links.
 *
 * The backend sends through FCM. On Android getDevicePushTokenAsync returns the FCM token.
 * On iOS it returns an APNs token, which FCM cannot address directly, so iOS registration
 * is skipped until the Firebase iOS SDK is added (see docs/mobile.md).
 * Remote push needs a development build; Expo Go on Android does not support it.
 */
import * as Device from 'expo-device';
import * as Notifications from 'expo-notifications';
import { router } from 'expo-router';
import { useEffect } from 'react';
import { Platform } from 'react-native';

import { api } from '@/api/endpoints';
import { syncEngine } from '@/sync/engine';

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldShowList: true,
    shouldPlaySound: false,
    shouldSetBadge: false,
  }),
});

export async function registerForPush(): Promise<void> {
  if (!Device.isDevice || Platform.OS !== 'android') return;
  await Notifications.setNotificationChannelAsync('tasks', {
    name: 'Task assignments',
    importance: Notifications.AndroidImportance.DEFAULT,
  });
  const { status } = await Notifications.requestPermissionsAsync();
  if (status !== 'granted') return;
  try {
    const token = await Notifications.getDevicePushTokenAsync();
    const device = await api.registerDevice(String(token.data), 'android');
    syncEngine.setDeviceId(device.id);
  } catch {
    // No Firebase config in this build, or offline. Push is optional for the app to work.
  }
}

function openFromNotification(response: Notifications.NotificationResponse | null) {
  const taskId = response?.notification.request.content.data?.task_id;
  if (typeof taskId === 'string') router.push(`/task/${taskId}`);
}

/** Opens the linked task when a notification is tapped, including from a cold start. */
export function useNotificationDeepLinks(enabled: boolean): void {
  useEffect(() => {
    if (!enabled) return;
    let mounted = true;
    Notifications.getLastNotificationResponseAsync().then((response) => {
      if (mounted) openFromNotification(response);
    });
    const subscription = Notifications.addNotificationResponseReceivedListener(openFromNotification);
    return () => {
      mounted = false;
      subscription.remove();
    };
  }, [enabled]);
}
