import { useMemo, useState } from "react";
import { ShortCard } from "./ShortCard";
import {
  formatClock,
  isProcessing,
  shortsForVideo,
  type LibraryVideo,
  type ShortItem,
} from "./types";

type Sort = "newest" | "most-shorts" | "name";

type Props = {
  videos: LibraryVideo[];
  loading: boolean;
  openVideoId: number | null;
  onOpenVideo: (videoId: number | null) => void;
  onPlay: (items: ShortItem[], index: number) => void;
  onMakeShorts: (videoId: number) => void;
  makeShortsBusy: boolean;
  onImport: () => void;
};

export function LibraryView(props: Props) {
  const openVideo = props.videos.find((video) => video.id === props.openVideoId);

  if (openVideo) {
    return (
      <VideoPage
        video={openVideo}
        onBack={() => props.onOpenVideo(null)}
        onPlay={props.onPlay}
        onMakeShorts={props.onMakeShorts}
        makeShortsBusy={props.makeShortsBusy}
      />
    );
  }
  return <VideoGrid {...props} />;
}

function StatusBadge({ video }: { video: LibraryVideo }) {
  if (isProcessing(video)) {
    return <span className="lib-badge working">Processing {video.pipeline?.progress_percent}%</span>;
  }
  if (video.shorts_count > 0) {
    return (
      <span className="lib-badge ready">
        {video.shorts_count} {video.shorts_count === 1 ? "Short" : "Shorts"}
      </span>
    );
  }
  if (video.pipeline?.status === "failed") {
    return <span className="lib-badge failed">Stopped</span>;
  }
  return <span className="lib-badge">No Shorts yet</span>;
}

function VideoGrid({ videos, loading, onOpenVideo, onImport }: Props) {
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<Sort>("newest");

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    const filtered = q
      ? videos.filter((video) => video.original_filename.toLowerCase().includes(q))
      : [...videos];
    if (sort === "most-shorts") filtered.sort((a, b) => b.shorts_count - a.shorts_count);
    if (sort === "name") {
      filtered.sort((a, b) => a.original_filename.localeCompare(b.original_filename));
    }
    return filtered;
  }, [videos, query, sort]);

  if (loading && videos.length === 0) {
    return <div className="loading-state">Loading your library...</div>;
  }

  if (videos.length === 0) {
    return (
      <div className="lib-empty">
        <strong>No videos yet</strong>
        <p>Import a video and the best moments become Shorts automatically.</p>
        <button type="button" className="lib-button primary" onClick={onImport}>
          Import a video
        </button>
      </div>
    );
  }

  return (
    <section className="lib-section">
      <div className="lib-toolbar">
        <input
          type="search"
          className="lib-search"
          placeholder="Search your videos"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        <select
          className="lib-select"
          value={sort}
          onChange={(event) => setSort(event.target.value as Sort)}
          aria-label="Sort videos"
        >
          <option value="newest">Newest first</option>
          <option value="most-shorts">Most Shorts</option>
          <option value="name">Name A–Z</option>
        </select>
      </div>

      {visible.length === 0 ? (
        <div className="loading-state">No videos match “{query}”.</div>
      ) : (
        <div className="lib-video-grid">
          {visible.map((video) => (
            <button
              type="button"
              key={video.id}
              className="lib-video-card"
              onClick={() => onOpenVideo(video.id)}
            >
              <div className="lib-video-thumb">
                <img
                  src={`/api/videos/${video.id}/thumbnail`}
                  alt=""
                  loading="lazy"
                  onError={(event) => {
                    event.currentTarget.style.visibility = "hidden";
                  }}
                />
                <span className="lib-video-duration">{formatClock(video.duration)}</span>
              </div>
              <div className="lib-video-info">
                <strong title={video.original_filename}>{video.original_filename}</strong>
                <StatusBadge video={video} />
              </div>
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

function VideoPage({
  video,
  onBack,
  onPlay,
  onMakeShorts,
  makeShortsBusy,
}: {
  video: LibraryVideo;
  onBack: () => void;
  onPlay: (items: ShortItem[], index: number) => void;
  onMakeShorts: (videoId: number) => void;
  makeShortsBusy: boolean;
}) {
  const shorts = shortsForVideo(video);
  const processing = isProcessing(video);

  return (
    <section className="lib-section">
      <button type="button" className="lib-link lib-back" onClick={onBack}>
        ← All videos
      </button>

      <div className="lib-video-page-head">
        <h3 title={video.original_filename}>{video.original_filename}</h3>
        <StatusBadge video={video} />
      </div>

      <div className="lib-shorts-block">
        <div className="lib-block-title">
          <h4>Shorts from this video</h4>
          {shorts.length > 0 ? (
            <span>
              Top {shorts.length} · best first · click to play
              {video.hidden_shorts_count > 0
                ? ` · ${video.hidden_shorts_count} weaker ${video.hidden_shorts_count === 1 ? "clip" : "clips"} hidden`
                : ""}
            </span>
          ) : null}
        </div>

        {shorts.length > 0 ? (
          <div className="lib-shorts-row">
            {shorts.map((item, index) => (
              <ShortCard key={item.clip.candidate_id} item={item} onPlay={() => onPlay(shorts, index)} />
            ))}
          </div>
        ) : processing ? (
          <div className="loading-state">
            Finding the best moments… {video.pipeline?.progress_percent}% done. Shorts appear here
            when ready.
          </div>
        ) : (
          <div className="lib-empty compact">
            <p>
              {video.pipeline?.status === "failed"
                ? "Processing stopped before any Shorts were made. Finished work is kept."
                : "No Shorts have been made from this video yet."}
            </p>
            <button
              type="button"
              className="lib-button primary"
              disabled={makeShortsBusy}
              onClick={() => onMakeShorts(video.id)}
            >
              {makeShortsBusy
                ? "Starting..."
                : video.pipeline?.status === "failed"
                  ? "Resume and make Shorts"
                  : "Make Shorts"}
            </button>
          </div>
        )}
      </div>

      <div className="lib-original-block">
        <div className="lib-block-title">
          <h4>Original video</h4>
          <span>
            {formatClock(video.duration)} · {video.width}×{video.height}
          </span>
        </div>
        <div className="lib-original-player">
          <video controls preload="metadata" src={`/api/videos/${video.id}/stream`} />
        </div>
      </div>
    </section>
  );
}
