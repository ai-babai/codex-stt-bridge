import { execFile, spawn, type ChildProcess } from "node:child_process";
import { constants } from "node:fs";
import { access, mkdtemp, readFile, rm, stat, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { extname, isAbsolute, join } from "node:path";
import type { BbPluginApi } from "@get-bb/plugin-sdk";

const MAX_AUDIO_BYTES = 25 * 1024 * 1024;
const CLI_TIMEOUT_SECONDS = 60;
const PROCESS_TIMEOUT_MS = 65_000;
const WINDOWS = process.platform === "win32";
const MAX_TRANSCRIPT_BYTES = 1024 * 1024;
const AUDIO_SUFFIXES: Record<string, string> = {
  "audio/aac": ".aac",
  "audio/flac": ".flac",
  "audio/x-flac": ".flac",
  "audio/mp4": ".m4a",
  "audio/x-m4a": ".m4a",
  "audio/mpeg": ".mp3",
  "audio/ogg": ".ogg",
  "audio/opus": ".opus",
  "audio/wav": ".wav",
  "audio/wave": ".wav",
  "audio/x-wav": ".wav",
  "audio/webm": ".webm",
  "video/mp4": ".mp4",
  "video/webm": ".webm",
};

const CLI_ERRORS: Record<string, string> = {
  auth: "Codex login needs attention. Check the Codex account on the BB server.",
  timeout: "Codex transcription timed out. Retry the recording.",
  network: "Could not reach Codex transcription. Check the connection and retry.",
  unsupported_audio: "Codex transcription did not accept the audio format.",
  too_large: "The recording exceeds the transcription size limit.",
  rate_limit: "Codex transcription is rate limited. Try again later.",
  input: "Codex STT Bridge could not read or write the recording files.",
};

function stopProcessTree(child: ChildProcess): Promise<void> {
  const pid = child.pid;
  if (pid === undefined) return Promise.resolve();
  if (WINDOWS) {
    const taskkill = join(process.env.SystemRoot ?? "C:\\Windows", "System32", "taskkill.exe");
    return new Promise((resolve) => {
      execFile(taskkill, ["/PID", String(pid), "/T", "/F"], {
        windowsHide: true,
        timeout: 2_000,
      }, (error) => {
        if (error) child.kill();
        resolve();
      });
    });
  }
  try {
    process.kill(-pid, "SIGKILL");
  } catch {
    // The process group may exit before the cancellation arrives.
    child.kill("SIGKILL");
  }
  return Promise.resolve();
}

async function runCli(command: string, input: string, output: string, signal: AbortSignal) {
  signal.throwIfAborted();
  const child = spawn(command, [
    "--input", input, "--output", output, "--timeout", String(CLI_TIMEOUT_SECONDS),
  ], {
    detached: !WINDOWS,
    stdio: ["ignore", "ignore", "pipe"],
    windowsHide: true,
  });
  let stderr = "";
  const result = new Promise<number | null>((resolve) => {
    child.stderr.on("data", (chunk: Buffer) => {
      if (stderr.length < 256) stderr += chunk.subarray(0, 256 - stderr.length).toString("utf8");
    });
    // Node reports launch failure through both error and close. Wait for close.
    child.on("error", () => {});
    child.once("close", resolve);
  });

  let stopped: { reason: string; done: Promise<void> } | undefined;
  const stop = (reason: string) => {
    stopped ??= { reason, done: stopProcessTree(child) };
  };
  const cancel = () => stop("Codex STT Bridge transcription was cancelled.");
  const timer = setTimeout(() => stop(CLI_ERRORS.timeout), PROCESS_TIMEOUT_MS);
  signal.addEventListener("abort", cancel, { once: true });
  try {
    const code = await result;
    if (stopped) {
      await stopped.done;
      throw new Error(stopped.reason);
    }
    if (code !== 0) {
      // Only our fixed error categories cross the child-process boundary.
      const kind = /^codex-stt: \[([a-z_]+)\]/.exec(stderr)?.[1];
      throw new Error(kind && Object.hasOwn(CLI_ERRORS, kind)
        ? CLI_ERRORS[kind]
        : "Codex STT Bridge failed. Check the CLI on the BB server.");
    }
  } finally {
    clearTimeout(timer);
    signal.removeEventListener("abort", cancel);
  }
}

export default function plugin(bb: BbPluginApi) {
  const settings = bb.settings.define({
    executablePath: {
      type: "string",
      label: "codex-stt executable",
      description: "Absolute CLI path on the computer running the BB server.",
      default: "",
    },
  });

  async function executable(): Promise<string> {
    const { executablePath } = await settings.get();
    if (!isAbsolute(executablePath)) {
      throw new Error("Set the absolute codex-stt executable path in plugin settings.");
    }
    if (WINDOWS && extname(executablePath).toLowerCase() !== ".exe") {
      throw new Error("Set the path to codex-stt.exe on Windows.");
    }
    if (!(await stat(executablePath)).isFile()) {
      throw new Error("The configured codex-stt path must be a file.");
    }
    await access(executablePath, constants.X_OK);
    return executablePath;
  }

  bb.experimental_aiServices.register({
    id: "codex-stt-bridge",
    displayName: "Codex STT Bridge",
    async status() {
      try {
        await executable();
        return { ready: true };
      } catch {
        return {
          ready: false,
          message: "Install codex-stt on the BB server and set its absolute executable path.",
        };
      }
    },
    async transcribe(audio, { signal }) {
      const command = await executable();
      const mime = audio.type.split(";", 1)[0].trim().toLowerCase();
      if (!Object.hasOwn(AUDIO_SUFFIXES, mime)) {
        throw new Error("Codex STT Bridge does not support this audio MIME type.");
      }
      const suffix = AUDIO_SUFFIXES[mime];
      if (audio.size === 0 || audio.size > MAX_AUDIO_BYTES) {
        throw new Error("Recording must contain audio and be at most 25 MiB.");
      }
      signal.throwIfAborted();
      // mkdtemp provides a unique directory. Use a fixed filename for the recording.
      const directory = await mkdtemp(join(tmpdir(), "bb-codex-stt-"));
      try {
        const input = join(directory, `audio${suffix}`);
        const output = join(directory, "transcript.txt");
        await writeFile(input, Buffer.from(await audio.arrayBuffer()), { mode: 0o600 });
        await runCli(command, input, output, signal);
        if ((await stat(output)).size > MAX_TRANSCRIPT_BYTES) {
          throw new Error("Codex STT Bridge returned an oversized transcript.");
        }
        const text = (await readFile(output, "utf8")).trim();
        if (!text) throw new Error("Codex STT Bridge returned an empty transcript.");
        return text;
      } finally {
        // Both audio and transcript are temporary, including on failure/cancellation.
        await rm(directory, { recursive: true, force: true });
      }
    },
  });
}
