import { jsonBody, request } from "./client";

export type PipelineStageDetail = {
  status?: string;
  error?: string;
  updated_at?: string;
};

export type PipelineStatus = {
  job_id: number;
  video_id: number;
  status: string;
  current_stage: string;
  progress_percent: number;
  stage_details?: Record<string, PipelineStageDetail>;
  error_message: string | null;
};

export type ImportRequest = {
  source_url: string;
  source_name: string;
  commercial_rights_confirmed: boolean;
};

type StartedJob = Omit<PipelineStatus, "stage_details" | "error_message">;

export function importVideo(body: ImportRequest): Promise<StartedJob> {
  return request(
    "/api/videos/ingest-url",
    "Could not import this video.",
    jsonBody("POST", body)
  );
}

/** Continue a stopped job. Finished stages are reused. */
export function startPipeline(videoId: number): Promise<StartedJob> {
  return request(`/api/videos/${videoId}/pipeline/start`, "Could not start processing.", {
    method: "POST",
  });
}

export function fetchPipelineStatus(videoId: number): Promise<PipelineStatus> {
  return request(
    `/api/videos/${videoId}/pipeline/status`,
    "Could not retrieve pipeline progress."
  );
}
