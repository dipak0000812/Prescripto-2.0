interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  readonly [index: number]: SpeechRecognitionAlternativeLike;
  isFinal: boolean;
}

interface SpeechRecognitionResultsLike {
  readonly length: number;
  readonly [index: number]: SpeechRecognitionResultLike;
}

interface SpeechRecognitionEventLike {
  results: SpeechRecognitionResultsLike;
  resultIndex: number;
}

interface SpeechRecognitionErrorEventLike {
  error: string;
}

interface SpeechRecognitionInstance {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onstart: (() => void) | null;
  onend: (() => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

type SpeechRecognitionConstructor = new () => SpeechRecognitionInstance;

declare global {
  interface Window {
    webkitSpeechRecognition?: SpeechRecognitionConstructor;
    SpeechRecognition?: SpeechRecognitionConstructor;
  }
}

export type SpeechListenOptions = {
  onTranscript?: (text: string, isFinal: boolean) => void;
};

export function isMicSupported(): boolean {
  return Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
}

function createRecognition(): SpeechRecognitionInstance | null {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  return Recognition ? new Recognition() : null;
}

let activeRecognition: SpeechRecognitionInstance | null = null;
let rejectActiveRecognition: ((reason: Error) => void) | null = null;

export function abortListening(): void {
  const recognition = activeRecognition;
  if (!recognition) {
    return;
  }
  activeRecognition = null;
  const reject = rejectActiveRecognition;
  rejectActiveRecognition = null;
  try {
    recognition.abort();
  } catch {
    // The pending listener is still rejected below if the browser is already idle.
  }
  reject?.(new Error(getRecognitionErrorMessage("aborted")));
}

function getRecognitionErrorMessage(error: string): string {
  switch (error) {
    case "not-allowed":
    case "service-not-allowed":
      return "Microphone access was blocked. Allow microphone permission in your browser settings, then try again.";
    case "audio-capture":
      return "No microphone is available. Connect or enable a microphone, then try again.";
    case "network":
      return "Speech recognition is unavailable. Check your internet connection or use text input.";
    case "no-speech":
      return "No speech was detected. Try again and speak after listening starts.";
    case "aborted":
      return "Microphone listening was stopped. Try again when you are ready.";
    default:
      return `Microphone input failed (${error || "unknown browser error"}). Check microphone permissions or use text input.`;
  }
}

function getErrorName(error: unknown): string {
  if (typeof error !== "object" || error === null || !("name" in error)) {
    return "";
  }
  return typeof error.name === "string" ? error.name : "";
}

export async function requestMicAccess(): Promise<void> {
  const mediaDevices = navigator.mediaDevices;
  if (!mediaDevices?.getUserMedia) {
    throw new Error(
      "This browser cannot verify microphone access. Use text input or try a supported browser over HTTPS.",
    );
  }

  let stream: MediaStream;
  try {
    stream = await mediaDevices.getUserMedia({ audio: true });
  } catch (error) {
    const name = getErrorName(error);
    if (name === "NotAllowedError" || name === "PermissionDeniedError") {
      throw new Error(
        "Microphone permission was denied. Allow microphone access in your browser settings, then try again.",
      );
    }
    if (name === "NotFoundError" || name === "DevicesNotFoundError") {
      throw new Error("No microphone is available. Connect or enable a microphone, then try again.");
    }
    if (name === "NotReadableError" || name === "TrackStartError") {
      throw new Error("The microphone is unavailable or in use by another app. Close that app and try again.");
    }
    throw new Error("Unable to access the microphone. Check browser permissions or use text input.");
  }
  for (const track of stream.getTracks()) {
    track.stop();
  }
}

export function listenForSpeech(options?: SpeechListenOptions): Promise<string> {
  const recognition = createRecognition();
  if (!recognition) {
    return Promise.reject(new Error("Microphone input is not supported in this browser"));
  }

  abortListening();
  activeRecognition = recognition;

  return new Promise((resolve, reject) => {
    let settled = false;
    let latestTranscript = "";

    const finish = (handler: () => void) => {
      if (settled) {
        return;
      }
      settled = true;
      if (activeRecognition === recognition) {
        activeRecognition = null;
        rejectActiveRecognition = null;
      }
      handler();
    };
    rejectActiveRecognition = (reason) => finish(() => reject(reason));

    recognition.lang = "en-US";
    recognition.interimResults = true;
    recognition.continuous = false;
    recognition.onresult = (event: SpeechRecognitionEventLike) => {
      let interim = "";
      let final = "";
      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        const result = event.results[index];
        const part = result?.[0]?.transcript ?? "";
        if (result?.isFinal) {
          final += part;
        } else {
          interim += part;
        }
      }
      latestTranscript = `${final}${interim}`.trim();
      options?.onTranscript?.(latestTranscript, final.trim().length > 0);
    };
    recognition.onerror = (event) => {
      finish(() => reject(new Error(getRecognitionErrorMessage(event.error))));
    };
    recognition.onend = () => {
      finish(() => resolve(latestTranscript.trim()));
    };

    try {
      recognition.start();
    } catch {
      finish(() => reject(new Error("Unable to start microphone input")));
    }
  });
}
