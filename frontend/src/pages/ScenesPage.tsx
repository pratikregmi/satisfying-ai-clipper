import { useEffect, useRef, useState } from "react";
import { fetchScenes, SCENES_PER_PAGE, type Scene, type ScenePage } from "../api/scenes";
import { SceneCard } from "../components/SceneCard";
import type { LibraryVideo } from "../library/types";

type Result = { key: string; page?: ScenePage; error?: string };

/** Browse the detected scenes and transcript of any video. */
export function ScenesPage({ videos }: { videos: LibraryVideo[] }) {
  const [chosenId, setChosenId] = useState<number | null>(null);
  const [offset, setOffset] = useState(0);
  const [preview, setPreview] = useState<Scene | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const playerRef = useRef<HTMLVideoElement>(null);

  const videoId = chosenId ?? videos[0]?.id;
  const key = `${videoId}:${offset}`;

  // `videos` changes when processing finishes, which may add new scenes.
  useEffect(() => {
    if (videoId === undefined) return;
    let cancelled = false;
    const requestKey = `${videoId}:${offset}`;

    fetchScenes(videoId, offset)
      .then((page) => {
        if (!cancelled) setResult({ key: requestKey, page });
      })
      .catch((err: unknown) => {
        const error = err instanceof Error ? err.message : "Could not load scenes.";
        if (!cancelled) setResult({ key: requestKey, error });
      });

    return () => {
      cancelled = true;
    };
  }, [videoId, offset, videos]);

  useEffect(() => {
    const player = playerRef.current;
    if (!player || !preview) return;
    player.currentTime = preview.start_time;
    player.scrollIntoView({ behavior: "smooth", block: "center" });
    player.play().catch(() => {
      // Some browsers only allow playback from the video controls.
    });
  }, [preview]);

  if (videoId === undefined) {
    return <div className="loading-state">Import a video to see its scenes.</div>;
  }

  const current = result?.key === key ? result : null;
  const scenes = current?.page?.scenes ?? [];
  const total = current?.page?.total_scenes ?? 0;
  const pageNumber = Math.floor(offset / SCENES_PER_PAGE) + 1;
  const pageCount = Math.max(1, Math.ceil(total / SCENES_PER_PAGE));

  return (
    <section className="scenes-section">
      <div className="scenes-heading">
        <div>
          <div className="eyebrow">VIDEO BREAKDOWN</div>
          <h3>Detected scenes</h3>
          <p>Choose a video, then click a scene to play it.</p>
        </div>
        <select
          className="lib-select"
          aria-label="Video"
          value={videoId}
          onChange={(event) => {
            setChosenId(Number(event.target.value));
            setOffset(0);
            setPreview(null);
          }}
        >
          {videos.map((video) => (
            <option key={video.id} value={video.id}>
              {video.original_filename}
            </option>
          ))}
        </select>
      </div>

      {preview && (
        <div className="lib-original-player">
          <video ref={playerRef} controls src={`/api/videos/${videoId}/stream`} />
        </div>
      )}

      <div className="scene-toolbar">
        <span>
          Showing {scenes.length ? offset + 1 : 0}–{offset + scenes.length} of {total} scenes
        </span>
        <span>{SCENES_PER_PAGE} scenes per page</span>
      </div>

      {current?.error ? (
        <div className="error-banner">{current.error}</div>
      ) : !current ? (
        <div className="loading-state">Loading scenes...</div>
      ) : scenes.length === 0 ? (
        <div className="loading-state">No scenes have been detected in this video yet.</div>
      ) : (
        <div className="scene-grid">
          {scenes.map((scene) => (
            <SceneCard
              key={scene.scene_id}
              scene={scene}
              active={preview?.scene_id === scene.scene_id}
              onPreview={() => setPreview(scene)}
            />
          ))}
        </div>
      )}

      <div className="pagination">
        <button
          type="button"
          disabled={pageNumber <= 1}
          onClick={() => setOffset(offset - SCENES_PER_PAGE)}
        >
          ← Previous
        </button>
        <span>
          Page <strong>{pageNumber}</strong> of {pageCount}
        </span>
        <button
          type="button"
          disabled={pageNumber >= pageCount}
          onClick={() => setOffset(offset + SCENES_PER_PAGE)}
        >
          Next →
        </button>
      </div>
    </section>
  );
}
