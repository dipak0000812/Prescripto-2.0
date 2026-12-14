import { useCallback, useEffect, useRef, useState } from "react";

import { streamLiveEvents, type GetAccessToken, type LiveEvent } from "./api";

export type LiveConnectionState = "connecting" | "live" | "reconnecting" | "offline";

export function useLiveEvents({
  enabled,
  getAccessToken,
  onEvent,
  onPoll,
  pollIntervalMs = 5000,
}: {
  enabled: boolean;
  getAccessToken: GetAccessToken;
  onEvent: (event: LiveEvent) => void;
  onPoll: () => Promise<void> | void;
  pollIntervalMs?: number;
}) {
  const [liveStatus, setLiveStatus] = useState<LiveConnectionState>(
    enabled ? "connecting" : "offline",
  );
  const [lastUpdated, setLastUpdated] = useState<string | null>(null);
  const onEventRef = useRef(onEvent);
  const onPollRef = useRef(onPoll);
  onEventRef.current = onEvent;
  onPollRef.current = onPoll;

  const markUpdated = useCallback(() => {
    setLastUpdated(new Date().toISOString());
  }, []);

  useEffect(() => {
    if (!enabled) {
      setLiveStatus("offline");
      return;
    }

    let cancelled = false;
    let activeController: AbortController | null = null;
    let reconnectTimer: number | null = null;
    let hasConnectedOnce = false;

    const connect = () => {
      if (cancelled) {
        return;
      }
      activeController = new AbortController();
      setLiveStatus((prev) => (prev === "live" ? "live" : "connecting"));
      void streamLiveEvents(
        getAccessToken,
        (event) => {
          setLiveStatus("live");
          setLastUpdated(new Date().toISOString());
          onEventRef.current(event);
        },
        activeController.signal,
        () => {
          if (!cancelled) {
            setLiveStatus("live");
            if (hasConnectedOnce) {
              void Promise.resolve(onPollRef.current()).catch(() => {});
            }
            hasConnectedOnce = true;
          }
        },
      ).catch(() => {
        if (cancelled) {
          return;
        }
        setLiveStatus("reconnecting");
        reconnectTimer = window.setTimeout(connect, 2500);
      });
    };

    connect();
    const pollTimer = window.setInterval(() => {
      if (!cancelled) {
        void Promise.resolve(onPollRef.current())
          .then(() => {
            if (!cancelled) {
              setLastUpdated(new Date().toISOString());
            }
          })
          .catch(() => {
            // Component handlers surface fetch errors via UI state; avoid unhandled rejections.
          });
      }
    }, pollIntervalMs);

    return () => {
      cancelled = true;
      activeController?.abort();
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer);
      }
      window.clearInterval(pollTimer);
    };
  }, [enabled, getAccessToken, pollIntervalMs]);

  return { liveStatus, lastUpdated, markUpdated };
}
