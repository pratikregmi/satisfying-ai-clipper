import { request } from "./client";

export const SCENES_PER_PAGE = 50;

export type Scene = {
  scene_id: number;
  scene_number: number;
  start_time: number;
  end_time: number;
  duration: number;
  thumbnail_url: string | null;
  transcript_segments: { id: number; start_time: number; text: string }[];
};

export type ScenePage = {
  total_scenes: number;
  scenes: Scene[];
};

export function fetchScenes(videoId: number, offset: number): Promise<ScenePage> {
  return request(
    `/api/videos/${videoId}/scene-transcripts?limit=${SCENES_PER_PAGE}&offset=${offset}`,
    "Could not load scenes and transcripts."
  );
}
