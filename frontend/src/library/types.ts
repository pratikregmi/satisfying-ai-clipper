export type ClipFile = {
  filename: string;
  url: string;
  size_bytes: number;
};

export type ClipMetadata = {
  id: number;
  candidate_id: number;
  title: string;
  description: string;
  hashtags: string[];
  status: "pending" | "generating" | "completed" | "failed";
  model_name: string | null;
  error_message: string | null;
  created_at: string | null;
  updated_at: string | null;
};

export type ClipMoment = {
  title: string;
  start_time: number;
  end_time: number;
  duration: number;
  viral_score: number | null;
  hook_score: number | null;
  /** funny, tense, surprising, emotional or satisfying; null for older Shorts. */
  feeling: string | null;
  explanation: string | null;
};

export type LibraryClip = {
  candidate_id: number;
  review: ClipFile | null;
  shorts: ClipFile | null;
  full: ClipFile | null;
  metadata: ClipMetadata | null;
  moment: ClipMoment | null;
};

export type LibraryPipeline = {
  job_id: number;
  status: string;
  current_stage: string;
  progress_percent: number;
  error_message: string | null;
};

export type LibraryVideo = {
  id: number;
  original_filename: string;
  duration: number;
  width: number;
  height: number;
  frame_rate: string;
  has_audio: boolean;
  file_size: number;
  created_at: string;
  shorts_count: number;
  /** Older or lower-scoring Shorts kept on disk but not shown. */
  hidden_shorts_count: number;
  clips: LibraryClip[];
  pipeline: LibraryPipeline | null;
};

/** One playable Short, with enough context to label it anywhere. */
export type ShortItem = {
  video: LibraryVideo;
  clip: LibraryClip;
  file: ClipFile;
  /** 1-based position among this video's Shorts. */
  number: number;
};

/** Shorts of one video, best first (highest viral score, then oldest). */
export function shortsForVideo(video: LibraryVideo): ShortItem[] {
  const playable = video.clips
    .map((clip) => ({ clip, file: clip.shorts ?? clip.full }))
    .filter((item): item is { clip: LibraryClip; file: ClipFile } => item.file !== null);

  playable.sort(
    (a, b) =>
      (b.clip.moment?.viral_score ?? -1) - (a.clip.moment?.viral_score ?? -1) ||
      a.clip.candidate_id - b.clip.candidate_id
  );

  return playable.map((item, index) => ({
    video,
    clip: item.clip,
    file: item.file,
    number: index + 1,
  }));
}

export function shortTitle(item: ShortItem): string {
  const title = item.clip.metadata?.title?.trim();
  return title || `Short ${item.number}`;
}

/** YouTube fills in the title from the filename, so name the file after it. */
export function downloadName(item: ShortItem): string {
  const title = item.clip.metadata?.title?.replace(/[\\/:*?"<>|]/g, "").trim();
  return title ? `${title}.mp4` : item.file.filename;
}

/** Description with hashtags, ready to paste into YouTube. */
export function youtubeDescription(description: string, hashtags: string): string {
  const tags = parseHashtags(hashtags).map((tag) => `#${tag}`).join(" ");
  return [description.trim(), tags].filter(Boolean).join("\n\n");
}

export function formatClock(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds));
  const h = Math.floor(safe / 3600);
  const m = Math.floor((safe % 3600) / 60);
  const s = safe % 60;
  const mm = h > 0 ? m.toString().padStart(2, "0") : m.toString();
  return `${h > 0 ? `${h}:` : ""}${mm}:${s.toString().padStart(2, "0")}`;
}

export function isProcessing(video: LibraryVideo): boolean {
  return video.pipeline?.status === "pending" || video.pipeline?.status === "running";
}

/** Split user-typed hashtags on whitespace or commas, without '#'. */
export function parseHashtags(value: string): string[] {
  return value
    .split(/[\s,]+/)
    .map((tag) => tag.trim().replace(/^#+/, ""))
    .filter(Boolean);
}
