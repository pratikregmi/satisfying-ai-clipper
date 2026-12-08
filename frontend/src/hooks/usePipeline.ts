import { useEffect, useRef, useState } from "react";
import {
  fetchPipelineStatus,
  importVideo,
  startPipeline,
  type ImportRequest,
  type PipelineStatus,
} from "../api/pipeline";
import { isProcessing, type LibraryVideo } from "../library/types";

const POLL_INTERVAL_MS = 2000;
const MAX_POLL_FAILURES = 5;

function messageFrom(err: unknown) {
  return err instanceof Error ? err.message : "Something went wrong.";
}

/** Starts, resumes and follows the processing job shown in the dashboard. */
export function usePipeline(videos: LibraryVideo[], reloadLibrary: () => Promise<void>) {
  const [status, setStatus] = useState<PipelineStatus | null>(null);
  const [activeVideoId, setActiveVideoId] = useState<number | null>(null);
  const [pending, setPending] = useState<"import" | "resume" | null>(null);
  const [error, setError] = useState("");
  const recovered = useRef(false);

  // After a page refresh, pick up the newest running job, or else show the
  // newest stopped one so it can be resumed.
  useEffect(() => {
    if (recovered.current || videos.length === 0) return;
    recovered.current = true;

    const video =
      videos.find(isProcessing) ?? videos.find((item) => item.pipeline?.status === "failed");
    if (!video) return;

    fetchPipelineStatus(video.id)
      .then((data) => {
        setStatus((current) => current ?? data);
        if (isProcessing(video)) setActiveVideoId((current) => current ?? video.id);
      })
      .catch((err: unknown) => setError(messageFrom(err)));
  }, [videos]);

  useEffect(() => {
    if (activeVideoId === null) return;

    let cancelled = false;
    let timer: number | undefined;
    let failures = 0;

    const poll = async () => {
      try {
        const data = await fetchPipelineStatus(activeVideoId);
        if (cancelled) return;

        failures = 0;
        setStatus(data);

        if (data.status === "pending" || data.status === "running") {
          timer = window.setTimeout(poll, POLL_INTERVAL_MS);
          return;
        }
        setActiveVideoId(null);
        await reloadLibrary();
      } catch (err) {
        if (cancelled) return;

        // The backend may be restarting, so retry a few times first.
        failures += 1;
        if (failures < MAX_POLL_FAILURES) {
          timer = window.setTimeout(poll, POLL_INTERVAL_MS * failures);
          return;
        }
        setError(messageFrom(err));
        setActiveVideoId(null);
      }
    };

    void poll();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [activeVideoId, reloadLibrary]);

  /** Returns true if the import started. */
  const importFromUrl = async (body: ImportRequest): Promise<boolean> => {
    setPending("import");
    setError("");
    setStatus(null);
    try {
      const job = await importVideo(body);
      setStatus({ ...job, error_message: null });
      setActiveVideoId(job.video_id);
      await reloadLibrary();
      return true;
    } catch (err) {
      setError(messageFrom(err));
      return false;
    } finally {
      setPending(null);
    }
  };

  const resume = async (videoId: number) => {
    setPending("resume");
    setError("");
    try {
      const job = await startPipeline(videoId);
      setStatus({ ...job, video_id: videoId, error_message: null });
      setActiveVideoId(videoId);
    } catch (err) {
      setError(messageFrom(err));
    } finally {
      setPending(null);
    }
  };

  return {
    status,
    error,
    importing: pending === "import",
    resuming: pending === "resume",
    busy: pending !== null || activeVideoId !== null,
    importFromUrl,
    resume,
  };
}

export type Pipeline = ReturnType<typeof usePipeline>;
