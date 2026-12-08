import type { PipelineStatus } from "../api/pipeline";

const PIPELINE_STAGES = [
  {
    key: "transcription",
    label: "Transcribing audio",
    description: "Converting spoken audio into searchable text.",
  },
  {
    key: "scene_detection",
    label: "Detecting scenes",
    description: "Finding scene changes and meaningful visual sections.",
  },
  {
    key: "thumbnail_generation",
    label: "Creating thumbnails",
    description: "Preparing preview images for detected scenes.",
  },
  {
    key: "scene_transcript_matching",
    label: "Matching scenes with speech",
    description: "Connecting scene timings with the transcript.",
  },
  {
    key: "moment_discovery",
    label: "Finding possible moments",
    description: "AI reads the transcript for funny, tense, surprising, emotional and satisfying moments.",
  },
  {
    key: "preliminary_ranking",
    label: "Shortlisting the top moments",
    description: "Keeping only the most promising moments for the AI.",
  },
  {
    key: "visual_analysis",
    label: "Looking closely at the best moments",
    description: "Checking a few frames from each shortlisted moment with AI.",
  },
  {
    key: "ai_evaluation",
    label: "Scoring viral potential",
    description: "AI rates each moment's hook, payoff and rewatch value.",
  },
  {
    key: "final_ranking",
    label: "Picking the best Shorts",
    description: "Keeping only moments that clear the viral bar (up to 5 by default).",
  },
  {
    key: "metadata_generation",
    label: "Writing titles and descriptions",
    description: "AI writes the YouTube title, description and hashtags.",
  },
  {
    key: "clip_generation",
    label: "Review clips (optional)",
    description: "Skipped unless horizontal review clips are turned on.",
  },
  {
    key: "output_generation",
    label: "Preparing Shorts",
    description: "Producing the final vertical video outputs.",
  },
  {
    key: "results_export",
    label: "Saving results",
    description: "Exporting the completed processing results.",
  },
];

const HEADINGS: Record<string, string> = {
  completed: "Your video is ready",
  completed_with_warnings: "Processing finished with warnings",
  failed: "Processing needs attention",
};

const STAGE_STATES: Record<string, { label: string; marker: string }> = {
  completed: { label: "Complete", marker: "✓" },
  reused: { label: "Reused", marker: "✓" },
  completed_with_warnings: { label: "Warnings", marker: "✓" },
  skipped: { label: "Skipped", marker: "✓" },
  failed: { label: "Failed", marker: "!" },
  running: { label: "In progress", marker: "•" },
};

type Props = {
  status: PipelineStatus;
  resuming: boolean;
  busy: boolean;
  onResume: () => void;
};

export function PipelineProgress({ status, resuming, busy, onResume }: Props) {
  const inProgress = status.status === "pending" || status.status === "running";
  const percent = Math.max(0, Math.min(100, status.progress_percent));

  const stageStatus = (key: string) =>
    status.stage_details?.[key]?.status ??
    (inProgress && status.current_stage === key ? "running" : "pending");

  const finishedCount = PIPELINE_STAGES.filter(
    (stage) => !["pending", "running"].includes(stageStatus(stage.key))
  ).length;

  return (
    <div className="pipeline-progress" aria-live="polite">
      <div className="pipeline-progress-heading">
        <div>
          <strong>{HEADINGS[status.status] ?? "Your video is being processed"}</strong>
          <span>
            Job #{status.job_id} ·{" "}
            {status.current_stage === "completed"
              ? "All steps finished"
              : status.current_stage.replace(/_/g, " ")}
          </span>
        </div>
        <strong className="pipeline-percent">{percent}%</strong>
      </div>

      <div
        className="progress-track"
        role="progressbar"
        aria-label="Video processing progress"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
      >
        <span style={{ width: `${percent}%` }} />
      </div>

      <div className="pipeline-timeline">
        <div className="pipeline-timeline-heading">
          <div>
            <strong>Processing activity</strong>
            <span>Live updates from your video processing job</span>
          </div>
          <span>
            {finishedCount} / {PIPELINE_STAGES.length} steps finished
          </span>
        </div>

        <div className="pipeline-stage-list">
          {PIPELINE_STAGES.map((stage) => {
            const detail = status.stage_details?.[stage.key];
            const state = stageStatus(stage.key);
            const { label, marker } = STAGE_STATES[state] ?? {
              label: inProgress ? "Waiting" : "Not run",
              marker: "·",
            };
            // A reused stage looks the same as a completed one.
            const className = state === "reused" ? "completed" : state;

            return (
              <div className={`pipeline-stage pipeline-stage-${className}`} key={stage.key}>
                <span className="pipeline-stage-marker">{marker}</span>
                <div className="pipeline-stage-copy">
                  <strong>{stage.label}</strong>
                  <span>{stage.description}</span>
                  {detail?.error && <span className="pipeline-stage-error">{detail.error}</span>}
                </div>
                <span className="pipeline-stage-state">{label}</span>
              </div>
            );
          })}
        </div>
      </div>

      {status.status === "failed" && (
        <div className="pipeline-failed-actions">
          {status.error_message && <p className="pipeline-error">{status.error_message}</p>}
          <button type="button" className="ingest-submit" disabled={busy} onClick={onResume}>
            {resuming ? "Resuming..." : "Resume processing"}
          </button>
        </div>
      )}

      {status.status.startsWith("completed") && (
        <p className="pipeline-success">
          {status.status === "completed"
            ? "Your Shorts are ready in the Library."
            : "Processing finished. Check the steps marked Warnings, then review the results in the Library."}
        </p>
      )}
    </div>
  );
}
