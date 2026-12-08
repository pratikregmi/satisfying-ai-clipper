import { useCallback, useEffect, useState } from "react";
import { fetchLibrary } from "../library/api";
import type { ClipMetadata, LibraryVideo } from "../library/types";

export function useLibrary() {
  const [videos, setVideos] = useState<LibraryVideo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const reload = useCallback(
    () =>
      fetchLibrary()
        .then((data) => {
          setVideos(data);
          setError("");
        })
        .catch((err: unknown) => {
          setError(err instanceof Error ? err.message : "Could not load your library.");
        })
        .finally(() => setLoading(false)),
    []
  );

  useEffect(() => {
    void reload();
  }, [reload]);

  const updateMetadata = (videoId: number, candidateId: number, metadata: ClipMetadata) =>
    setVideos((current) =>
      current.map((video) =>
        video.id !== videoId
          ? video
          : {
              ...video,
              clips: video.clips.map((clip) =>
                clip.candidate_id === candidateId ? { ...clip, metadata } : clip
              ),
            }
      )
    );

  return { videos, loading, error, reload, updateMetadata };
}
