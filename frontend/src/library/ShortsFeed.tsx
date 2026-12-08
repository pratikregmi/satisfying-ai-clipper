import { useMemo } from "react";
import { ShortCard } from "./ShortCard";
import { shortsForVideo, type LibraryVideo, type ShortItem } from "./types";

type Props = {
  videos: LibraryVideo[];
  loading: boolean;
  onPlay: (items: ShortItem[], index: number) => void;
  onBrowseLibrary: () => void;
  /** Show only the first N Shorts (e.g. on Home). */
  limit?: number;
};

/** Every Short in one place, grouped by source video (newest video first). */
export function ShortsFeed({ videos, loading, onPlay, onBrowseLibrary, limit }: Props) {
  const all = useMemo(
    () => videos.flatMap(shortsForVideo).slice(0, limit ?? Infinity),
    [videos, limit]
  );

  if (loading && videos.length === 0) {
    return <div className="loading-state">Loading your Shorts...</div>;
  }

  if (all.length === 0) {
    return (
      <div className="lib-empty">
        <strong>No Shorts yet</strong>
        <p>Open a video in your library and choose “Make Shorts”.</p>
        <button type="button" className="lib-button primary" onClick={onBrowseLibrary}>
          Go to library
        </button>
      </div>
    );
  }

  return (
    <section className="lib-section">
      <div className="lib-shorts-grid">
        {all.map((item, index) => (
          <ShortCard
            key={`${item.video.id}-${item.clip.candidate_id}`}
            item={item}
            showSource
            onPlay={() => onPlay(all, index)}
          />
        ))}
      </div>
    </section>
  );
}
