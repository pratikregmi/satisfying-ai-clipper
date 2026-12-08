import { jsonBody, request } from "../api/client";
import type { ClipMetadata, LibraryVideo } from "./types";

export async function fetchLibrary(): Promise<LibraryVideo[]> {
  const data = await request<{ videos: LibraryVideo[] }>(
    "/api/library",
    "Could not load your library."
  );
  return data.videos;
}

export async function generateMetadata(
  videoId: number,
  candidateId: number
): Promise<ClipMetadata> {
  const fallback = "AI could not write the details.";
  const metadata = await request<ClipMetadata>(
    `/api/videos/${videoId}/clips/${candidateId}/metadata/generate`,
    fallback,
    { method: "POST" }
  );
  if (metadata.status !== "completed") {
    throw new Error(metadata.error_message || fallback);
  }
  return metadata;
}

export function saveMetadata(
  videoId: number,
  candidateId: number,
  body: { title: string; description: string; hashtags: string[] }
): Promise<ClipMetadata> {
  return request(
    `/api/videos/${videoId}/clips/${candidateId}/metadata`,
    "Could not save the details.",
    jsonBody("PATCH", body)
  );
}
