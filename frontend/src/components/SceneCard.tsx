import type { Scene } from "../api/scenes";
import { formatClock } from "../library/types";

type Props = {
  scene: Scene;
  active: boolean;
  onPreview: () => void;
};

export function SceneCard({ scene, active, onPreview }: Props) {
  return (
    <article className={active ? "scene-card current" : "scene-card"}>
      <button
        className="scene-preview"
        onClick={onPreview}
        title={`Preview scene ${scene.scene_number}`}
      >
        {scene.thumbnail_url ? (
          <img
            src={scene.thumbnail_url}
            alt={`Scene ${scene.scene_number}`}
            loading="lazy"
          />
        ) : (
          <div className="thumbnail-placeholder">
            Thumbnail unavailable
          </div>
        )}

        <span className="scene-play">▶</span>
        <span className="scene-number">
          #{scene.scene_number}
        </span>
      </button>

      <div className="scene-details">
        <div>
          <strong>Scene {scene.scene_number}</strong>
          <span>{formatClock(scene.start_time)}</span>
        </div>
      </div>

      <div className="scene-duration">
        Duration: {scene.duration.toFixed(2)} sec
      </div>

      <div className="scene-transcript">
        <div className="transcript-heading">
          <span>DETECTED DIALOGUE</span>
          <span>
            {scene.transcript_segments.length} segments
          </span>
        </div>

        {scene.transcript_segments.length > 0 ? (
          <div className="transcript-list">
            {scene.transcript_segments.map((segment) => (
              <div
                className="transcript-segment"
                key={segment.id}
              >
                <span className="transcript-time">
                  {formatClock(segment.start_time)}
                </span>

                <p>{segment.text}</p>
              </div>
            ))}
          </div>
        ) : (
          <p className="no-transcript">
            No dialogue detected in this scene.
          </p>
        )}
      </div>
    </article>
  );
}
