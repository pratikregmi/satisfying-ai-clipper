import { PipelineProgress } from "../components/PipelineProgress";
import type { Pipeline } from "../hooks/usePipeline";

export type ImportForm = { url: string; name: string; rightsConfirmed: boolean };

type Props = {
  pipeline: Pipeline;
  form: ImportForm;
  onFormChange: (form: ImportForm) => void;
};

export function ImportPage({ pipeline, form, onFormChange }: Props) {
  const { status, busy, importing } = pipeline;
  const ready = form.url.trim() && form.name.trim() && form.rightsConfirmed;

  const submit = async () => {
    const started = await pipeline.importFromUrl({
      source_url: form.url.trim(),
      source_name: form.name.trim(),
      commercial_rights_confirmed: form.rightsConfirmed,
    });
    if (started) onFormChange({ url: "", name: "", rightsConfirmed: false });
  };

  return (
    <section className="ingest-section">
      <div className="ingest-heading">
        <div>
          <div className="eyebrow">NEW SOURCE</div>
          <h3>Import a video</h3>
          <p>
            Paste a YouTube link. The AI finds the strongest moments and makes a few vertical
            Shorts, best first.
          </p>
        </div>
        <span className="video-tag">SOURCE UP TO 1440P</span>
      </div>

      <form
        className="ingest-form"
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        <label className="ingest-field">
          <span>YouTube video URL</span>
          <input
            type="url"
            value={form.url}
            onChange={(event) => onFormChange({ ...form, url: event.target.value })}
            placeholder="https://www.youtube.com/watch?v=..."
            maxLength={2048}
            required
            disabled={busy}
          />
        </label>

        <label className="ingest-field">
          <span>Video name</span>
          <input
            type="text"
            value={form.name}
            onChange={(event) => onFormChange({ ...form, name: event.target.value })}
            placeholder="Give this video a name"
            maxLength={255}
            required
            disabled={busy}
          />
        </label>

        <label className="rights-confirmation">
          <input
            type="checkbox"
            checked={form.rightsConfirmed}
            onChange={(event) => onFormChange({ ...form, rightsConfirmed: event.target.checked })}
            required
            disabled={busy}
          />

          <span>
            I confirm that I have the necessary commercial rights or
            permissions to use this video.
          </span>
        </label>

        <button className="ingest-submit" type="submit" disabled={busy || !ready}>
          {importing ? "Importing video..." : "Import and process video"}
        </button>
      </form>

      {importing && (
        <div className="ingest-message" role="status">
          Downloading the video. Larger videos may take some time.
        </div>
      )}

      {pipeline.error && (
        <div className="ingest-error" role="alert">
          {pipeline.error}
        </div>
      )}

      {status && (
        <PipelineProgress
          status={status}
          resuming={pipeline.resuming}
          busy={busy}
          onResume={() => void pipeline.resume(status.video_id)}
        />
      )}
    </section>
  );
}
