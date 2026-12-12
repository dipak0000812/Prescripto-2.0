import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import vm from "node:vm";
import ts from "typescript";

const micSource = await readFile(new URL("../src/mic.ts", import.meta.url), "utf8");
const micJavaScript = ts.transpile(micSource, {
  module: ts.ModuleKind.CommonJS,
  target: ts.ScriptTarget.ES2022,
});

function createMicModule({ recognitionError, mediaDevices, supported = true } = {}) {
  const module = { exports: {} };
  class SpeechRecognition {
    start() {
      if (recognitionError) {
        queueMicrotask(() => this.onerror?.({ error: recognitionError }));
      }
    }

    abort() {
      queueMicrotask(() => this.onerror?.({ error: "aborted" }));
    }
  }
  vm.runInNewContext(micJavaScript, {
    exports: module.exports,
    module,
    navigator: { mediaDevices },
    window: supported ? { SpeechRecognition } : {},
  });
  return module.exports;
}

test("microphone permission errors explain how to recover", async () => {
  const { listenForSpeech } = createMicModule({ recognitionError: "not-allowed" });
  await assert.rejects(
    listenForSpeech(),
    /Microphone access was blocked.*browser settings/,
  );
});

test("speech recognition network errors offer text input as a fallback", async () => {
  const { listenForSpeech } = createMicModule({ recognitionError: "network" });
  await assert.rejects(
    listenForSpeech(),
    /Speech recognition is unavailable.*use text input/,
  );
});

test("permission grant stops the temporary microphone stream", async () => {
  let stopped = 0;
  const { requestMicAccess } = createMicModule({
    mediaDevices: {
      getUserMedia: async () => ({ getTracks: () => [{ stop: () => stopped++ }] }),
    },
  });

  await requestMicAccess();
  assert.equal(stopped, 1);
});

test("permission denial and unavailable microphones have distinct messages", async () => {
  const denied = createMicModule({
    mediaDevices: {
      getUserMedia: async () => {
        throw { name: "NotAllowedError" };
      },
    },
  });
  await assert.rejects(
    denied.requestMicAccess(),
    /Microphone permission was denied/,
  );

  const unavailable = createMicModule({
    mediaDevices: {
      getUserMedia: async () => {
        throw { name: "NotFoundError" };
      },
    },
  });
  await assert.rejects(
    unavailable.requestMicAccess(),
    /No microphone is available/,
  );
});

test("stopping while listening rejects with a clear stopped message", async () => {
  const { listenForSpeech, abortListening } = createMicModule();
  const listening = listenForSpeech();
  abortListening();
  await assert.rejects(listening, /Microphone listening was stopped/);
});

test("unsupported browsers receive a text-input fallback", async () => {
  const { isMicSupported, listenForSpeech, requestMicAccess } = createMicModule({
    supported: false,
  });
  assert.equal(isMicSupported(), false);
  await assert.rejects(listenForSpeech(), /not supported in this browser/);
  await assert.rejects(requestMicAccess(), /cannot verify microphone access/);
});
