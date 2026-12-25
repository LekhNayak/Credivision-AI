export const MAX_FILE_BYTES = 10 * 1024 * 1024;
const MAX_FRAMES = 8;
const MAX_FRAME_BYTES = 5 * 1024 * 1024;

/** The API takes up to 8 extra selfie frames, about 5 MB in total. */
export function limitFrames<T extends { size: number }>(frames: T[]): T[] {
  let total = 0;
  return frames.slice(0, MAX_FRAMES).filter((frame) => (total += frame.size) <= MAX_FRAME_BYTES);
}

export type Position = { lat: number; lng: number; accuracy_m: number };

/** One reading, never a watch (LOC-01). Null if refused or not available. */
export function readPosition(): Promise<Position | null> {
  return new Promise((resolve) => {
    if (!navigator.geolocation) return resolve(null);
    navigator.geolocation.getCurrentPosition(
      ({ coords }) =>
        resolve({ lat: coords.latitude, lng: coords.longitude, accuracy_m: coords.accuracy }),
      () => resolve(null),
      { timeout: 15_000, maximumAge: 0 },
    );
  });
}

export type CameraProblem = "denied" | "missing" | "failed";

export function cameraProblem(error: unknown): CameraProblem {
  const name = error instanceof DOMException ? error.name : "";
  if (name === "NotAllowedError") return "denied";
  return name === "NotFoundError" ? "missing" : "failed";
}

export function stopStream(stream: MediaStream | null | undefined): void {
  stream?.getTracks().forEach((track) => track.stop());
}

/** What the camera shows now. Encoding is a separate step, because it can wait for idle time. */
export function drawFrame(video: HTMLVideoElement, width: number): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  canvas.width = Math.min(width, video.videoWidth);
  canvas.height = Math.round((canvas.width * video.videoHeight) / video.videoWidth);
  canvas.getContext("2d")?.drawImage(video, 0, 0, canvas.width, canvas.height);
  return canvas;
}

export function toJpeg(canvas: HTMLCanvasElement, quality: number): Promise<Blob> {
  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error("The camera gave no picture"))),
      "image/jpeg",
      quality,
    ),
  );
}
