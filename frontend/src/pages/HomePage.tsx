import type { PipelineStatus } from "../api/pipeline";
import { ShortsFeed } from "../library/ShortsFeed";
import { isProcessing, type LibraryVideo, type ShortItem } from "../library/types";

type Props = {
  videos: LibraryVideo[];
  loading: boolean;
  status: PipelineStatus | null;
  onPlay: (items: ShortItem[], index: number) => void;
  onBrowseLibrary: () => void;
};

export function HomePage({ videos, loading, status, onPlay, onBrowseLibrary }: Props) {
  const stats = [
    { label: "Original videos", value: videos.length },
    { label: "Shorts ready", value: videos.reduce((sum, video) => sum + video.shorts_count, 0) },
    { label: "Processing now", value: videos.filter(isProcessing).length },
  ];

  return (
    <>
      <section className="dashboard-welcome">
        <div className="eyebrow">YOUR CREATIVE WORKSPACE</div>
        <h3>Turn your videos into engaging Shorts.</h3>
        <p>
          Import a video and your local AI picks only the few strongest moments, ready to post as
          YouTube Shorts.
        </p>

        <div className="dashboard-actions">
          <a href="#import" className="welcome-primary">
            Import a video <span>→</span>
          </a>
          <a href="#library" className="welcome-secondary" onClick={onBrowseLibrary}>
            Browse video library
          </a>
        </div>

        {status && !status.status.startsWith("completed") && (
          <a
            href="#import"
            className={
              status.status === "failed" ? "home-pipeline-notice failed" : "home-pipeline-notice"
            }
          >
            {status.status === "failed"
              ? `Processing for video #${status.video_id} stopped. Review and resume`
              : `Video #${status.video_id} is processing (${status.progress_percent}%). View progress`}
            <span>→</span>
          </a>
        )}

        <div className="dashboard-stats">
          {stats.map((stat) => (
            <div className="dashboard-stat" key={stat.label}>
              <strong>{stat.value.toLocaleString()}</strong>
              <span>{stat.label}</span>
            </div>
          ))}
        </div>
      </section>

      <section className="home-library" id="home-latest-shorts">
        <div className="section-heading">
          <div>
            <div className="eyebrow">READY TO POST</div>
            <h3>Latest Shorts</h3>
            <p>Your newest Shorts. Click one to play, download or copy its title.</p>
          </div>
          <a href="#shorts" className="home-video-open">
            See all Shorts <span>→</span>
          </a>
        </div>
        <ShortsFeed
          videos={videos}
          loading={loading}
          limit={6}
          onPlay={onPlay}
          onBrowseLibrary={onBrowseLibrary}
        />
      </section>
    </>
  );
}
