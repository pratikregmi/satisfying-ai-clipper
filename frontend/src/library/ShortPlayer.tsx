import { useEffect, useState } from "react";
import { generateMetadata, saveMetadata } from "./api";
import {
  downloadName,
  formatClock,
  parseHashtags,
  shortTitle,
  youtubeDescription,
  type ClipMetadata,
  type ShortItem,
} from "./types";

type Props = {
  items: ShortItem[];
  index: number;
  onIndexChange: (index: number) => void;
  onClose: () => void;
  onOpenSource: (videoId: number) => void;
  onMetadataSaved: (videoId: number, candidateId: number, metadata: ClipMetadata) => void;
};

/** Full-screen 9:16 player. ←/→ switch Shorts, Esc closes. */
export function ShortPlayer({
  items,
  index,
  onIndexChange,
  onClose,
  onOpenSource,
  onMetadataSaved,
}: Props) {
  const item = items[index];
  const hasPrev = index > 0;
  const hasNext = index < items.length - 1;

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && ["INPUT", "TEXTAREA"].includes(target.tagName)) return;
      if (event.key === "Escape") onClose();
      if (event.key === "ArrowLeft" && hasPrev) onIndexChange(index - 1);
      if (event.key === "ArrowRight" && hasNext) onIndexChange(index + 1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [index, hasPrev, hasNext, onClose, onIndexChange]);

  if (!item) return null;

  const moment = item.clip.moment;

  return (
    <div className="lib-player-backdrop" role="dialog" aria-modal="true" onClick={onClose}>
      <div className="lib-player" onClick={(event) => event.stopPropagation()}>
        <button type="button" className="lib-player-close" onClick={onClose} aria-label="Close">
          ✕
        </button>

        <div className="lib-player-stage">
          <button
            type="button"
            className="lib-player-nav"
            disabled={!hasPrev}
            onClick={() => onIndexChange(index - 1)}
            aria-label="Previous Short"
          >
            ‹
          </button>
          <div className="lib-player-video">
            <video key={item.file.url} src={item.file.url} controls autoPlay playsInline />
          </div>
          <button
            type="button"
            className="lib-player-nav"
            disabled={!hasNext}
            onClick={() => onIndexChange(index + 1)}
            aria-label="Next Short"
          >
            ›
          </button>
        </div>

        <aside className="lib-player-side">
          <div className="lib-player-count">
            Short {index + 1} of {items.length}
          </div>
          <h3>{shortTitle(item)}</h3>
          <button
            type="button"
            className="lib-link"
            onClick={() => onOpenSource(item.video.id)}
          >
            From: {item.video.original_filename}
          </button>

          {moment ? (
            <div className="lib-player-facts">
              {moment.feeling ? <span className="lib-feeling">{moment.feeling}</span> : null}
              {moment.viral_score != null ? (
                <span>Viral score <b>{Math.round(moment.viral_score)}</b></span>
              ) : null}
              <span>
                {formatClock(moment.start_time)}–{formatClock(moment.end_time)} in original
              </span>
            </div>
          ) : null}
          {moment?.explanation ? (
            <Explanation key={`why-${item.clip.candidate_id}`} text={moment.explanation} />
          ) : null}

          <a className="lib-button primary" href={item.file.url} download={downloadName(item)}>
            Download Short ↓
          </a>
          {item.clip.review ? (
            <a className="lib-link" href={item.clip.review.url} download={item.clip.review.filename}>
              Download horizontal version
            </a>
          ) : null}

          <DetailsEditor
            key={item.clip.candidate_id}
            item={item}
            onSaved={(metadata) =>
              onMetadataSaved(item.video.id, item.clip.candidate_id, metadata)
            }
          />
        </aside>
      </div>
    </div>
  );
}

function Explanation({ text }: { text: string }) {
  const [expanded, setExpanded] = useState(false);
  const long = text.length > 220;
  return (
    <div className="lib-player-why-block">
      <p className={`lib-player-why${long && !expanded ? " clamped" : ""}`}>
        <b>Why AI picked it: </b>
        {text}
      </p>
      {long ? (
        <button type="button" className="lib-link" onClick={() => setExpanded((v) => !v)}>
          {expanded ? "Show less" : "Show more"}
        </button>
      ) : null}
    </div>
  );
}

function DetailsEditor({
  item,
  onSaved,
}: {
  item: ShortItem;
  onSaved: (metadata: ClipMetadata) => void;
}) {
  const saved = item.clip.metadata;
  const [title, setTitle] = useState(saved?.title ?? "");
  const [description, setDescription] = useState(saved?.description ?? "");
  const [hashtags, setHashtags] = useState(saved?.hashtags.join(" ") ?? "");
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<"generate" | "save" | null>(null);
  const [message, setMessage] = useState("");

  const apply = (metadata: ClipMetadata) => {
    setTitle(metadata.title);
    setDescription(metadata.description);
    setHashtags(metadata.hashtags.join(" "));
    onSaved(metadata);
  };

  const copy = async (label: string, value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setMessage(`${label} copied.`);
    } catch {
      setMessage("Could not copy. Select the text and copy it manually.");
    }
  };

  const run = async (kind: "generate" | "save") => {
    setBusy(kind);
    setMessage(kind === "generate" ? "Writing title and hashtags with AI..." : "Saving...");
    try {
      if (kind === "generate") {
        apply(await generateMetadata(item.video.id, item.clip.candidate_id));
        setOpen(true);
        setMessage("Done. Review, then save if you edit anything.");
      } else {
        const tags = parseHashtags(hashtags);
        if (!title.trim() || !description.trim()) throw new Error("Add a title and description.");
        if (tags.length < 3 || tags.length > 8) throw new Error("Use 3 to 8 hashtags.");
        apply(
          await saveMetadata(item.video.id, item.clip.candidate_id, {
            title: title.trim(),
            description: description.trim(),
            hashtags: tags,
          })
        );
        setMessage("Saved.");
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Something went wrong.");
    } finally {
      setBusy(null);
    }
  };

  const fullDescription = youtubeDescription(description, hashtags);

  return (
    <div className="lib-details">
      <strong className="lib-details-heading">For your YouTube upload</strong>
      <div className="lib-details-actions">
        <button type="button" className="lib-button" disabled={busy !== null} onClick={() => run("generate")}>
          {busy === "generate" ? "Writing..." : saved ? "Rewrite with AI" : "Write title & hashtags with AI"}
        </button>
        {title ? (
          <button type="button" className="lib-button" onClick={() => copy("Title", title)}>
            Copy title
          </button>
        ) : null}
        {fullDescription ? (
          <button
            type="button"
            className="lib-button"
            onClick={() => copy("Description with hashtags", fullDescription)}
          >
            Copy description
          </button>
        ) : null}
      </div>

      {fullDescription && !open ? <p className="lib-details-text">{fullDescription}</p> : null}

      <button type="button" className="lib-link" onClick={() => setOpen((value) => !value)}>
        {open ? "Hide details" : "Edit title, description & hashtags"}
      </button>

      {open ? (
        <div className="lib-details-form">
          <label>
            Title
            <input value={title} maxLength={100} onChange={(e) => setTitle(e.target.value)} />
          </label>
          <label>
            Description
            <textarea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />
          </label>
          <label>
            Hashtags <span>(3–8, separated by spaces)</span>
            <input value={hashtags} onChange={(e) => setHashtags(e.target.value)} />
          </label>
          <div className="lib-details-actions">
            <button type="button" className="lib-button primary" disabled={busy !== null} onClick={() => run("save")}>
              {busy === "save" ? "Saving..." : "Save"}
            </button>
          </div>
        </div>
      ) : null}

      {message ? <p className="lib-details-message" role="status">{message}</p> : null}
    </div>
  );
}
