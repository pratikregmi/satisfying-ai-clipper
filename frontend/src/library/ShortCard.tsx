import { formatClock, shortTitle, type ShortItem } from "./types";

type Props = {
  item: ShortItem;
  showSource?: boolean;
  onPlay: () => void;
};

/** Vertical 9:16 preview card. The first frame is the poster. */
export function ShortCard({ item, showSource = false, onPlay }: Props) {
  const score = item.clip.moment?.viral_score;
  const duration = item.clip.moment?.duration;

  return (
    <button type="button" className="lib-short-card" onClick={onPlay}>
      <div className="lib-short-frame">
        {/* #t=0.5 makes browsers show a real frame instead of black. */}
        <video src={`${item.file.url}#t=0.5`} preload="metadata" muted playsInline />
        <span className="lib-short-play" aria-hidden="true">▶</span>
        {duration ? <span className="lib-short-duration">{formatClock(duration)}</span> : null}
        {item.number === 1 && score != null ? (
          <span className="lib-short-badge">Top pick</span>
        ) : null}
      </div>
      <div className="lib-short-info">
        <strong title={shortTitle(item)}>{shortTitle(item)}</strong>
        <span>
          {showSource ? item.video.original_filename : null}
          {showSource && score != null ? " · " : null}
          {score != null ? `Viral score ${Math.round(score)}` : null}
        </span>
      </div>
    </button>
  );
}
