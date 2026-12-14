import { useEffect, useState } from "react";

import {
  getNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  streamNotifications,
  type InAppNotification,
} from "./api";
import { useAuthSession } from "./authContext";
import "./NotificationBell.css";

export default function NotificationBell() {
  const auth = useAuthSession();
  const [items, setItems] = useState<InAppNotification[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setItems([]);
    setUnreadCount(0);
    setOpen(false);
    setError(null);
    if (!auth.authenticated || !auth.permissions.includes("read:notifications")) {
      return;
    }

    let active = true;
    let streamController: AbortController | null = null;
    let reconnectTimer: number | null = null;
    const knownIds = new Set<string>();

    const applyNotification = (notification: InAppNotification) => {
      if (!active || knownIds.has(notification.id)) {
        return;
      }
      knownIds.add(notification.id);
      setItems((current) => [notification, ...current].slice(0, 50));
      if (!notification.read_at) {
        setUnreadCount((current) => current + 1);
      }
    };

    const refresh = async () => {
      try {
        const result = await getNotifications(auth.getAccessToken);
        if (active) {
          setItems(result.items);
          setUnreadCount(result.unread_count);
          result.items.forEach((item) => knownIds.add(item.id));
          setError(null);
        }
      } catch (cause) {
        if (cause instanceof DOMException && cause.name === "AbortError") {
          return;
        }
        if (active) {
          setError(cause instanceof Error ? cause.message : "Unable to load notifications");
        }
      }
    };

    const connectStream = () => {
      if (!active) {
        return;
      }
      streamController = new AbortController();
      const currentSignal = streamController.signal;
      void streamNotifications(auth.getAccessToken, applyNotification, currentSignal).catch(
        (cause: unknown) => {
          if (cause instanceof DOMException && cause.name === "AbortError") {
            return;
          }
          if (active && !currentSignal.aborted) {
            setError(cause instanceof Error ? cause.message : "Live notifications are unavailable");
            reconnectTimer = window.setTimeout(() => {
              void refresh();
              connectStream();
            }, 3500);
          }
        },
      );
    };

    void refresh();
    connectStream();
    const pollingTimer = window.setInterval(() => void refresh(), 15000);

    return () => {
      active = false;
      streamController?.abort();
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer);
      }
      window.clearInterval(pollingTimer);
    };
  }, [auth.authenticated, auth.subject, auth.getAccessToken, auth.permissions]);

  async function markRead(notification: InAppNotification) {
    if (notification.read_at) {
      return;
    }
    try {
      const updated = await markNotificationRead(notification.id, auth.getAccessToken);
      setItems((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );
      setUnreadCount((current) => Math.max(0, current - 1));
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to update notification");
    }
  }

  async function markAllRead() {
    if (unreadCount === 0) {
      return;
    }
    try {
      await markAllNotificationsRead(auth.getAccessToken);
      const nowIso = new Date().toISOString();
      setItems((current) => current.map((item) => ({ ...item, read_at: item.read_at ?? nowIso })));
      setUnreadCount(0);
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to mark notifications read");
    }
  }

  if (!auth.authenticated || !auth.permissions.includes("read:notifications")) {
    return null;
  }

  return (
    <div className="notification-bell">
      <button
        type="button"
        aria-expanded={open}
        aria-label={`Notifications, ${unreadCount} unread`}
        onClick={() => setOpen((current) => !current)}
      >
        Notifications {unreadCount > 0 ? <span>{unreadCount}</span> : null}
      </button>
      {open ? (
        <section className="notification-panel" aria-label="Notifications">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <h2>Notifications</h2>
            {unreadCount > 0 ? (
              <button type="button" className="portal-secondary-button" onClick={() => void markAllRead()}>
                Mark all read
              </button>
            ) : null}
          </div>
          {error ? <p role="alert">{error}</p> : null}
          {items.length === 0 ? <p>No notifications yet.</p> : null}
          {items.map((item) => (
            <button
              type="button"
              className={item.read_at ? "notification-item" : "notification-item is-unread"}
              key={item.id}
              onClick={() => void markRead(item)}
            >
              <strong>{item.title}</strong>
              <span>{item.body}</span>
              <time dateTime={item.created_at}>
                {new Date(item.created_at).toLocaleString()}
              </time>
            </button>
          ))}
        </section>
      ) : null}
    </div>
  );
}
