import { useState } from "react";

import "./App.css";
import "./library/library.css";
import { Sidebar } from "./components/Sidebar";
import { useLibrary } from "./hooks/useLibrary";
import { usePipeline } from "./hooks/usePipeline";
import { goTo, SECTIONS, useSection } from "./hooks/useSection";
import { LibraryView } from "./library/LibraryView";
import { ShortPlayer } from "./library/ShortPlayer";
import { ShortsFeed } from "./library/ShortsFeed";
import type { ClipMetadata, ShortItem } from "./library/types";
import { HomePage } from "./pages/HomePage";
import { ImportPage, type ImportForm } from "./pages/ImportPage";
import { ScenesPage } from "./pages/ScenesPage";

function App() {
  const section = useSection();
  const library = useLibrary();
  const pipeline = usePipeline(library.videos, library.reload);

  const [openVideoId, setOpenVideoId] = useState<number | null>(null);
  const [player, setPlayer] = useState<{ items: ShortItem[]; index: number } | null>(null);
  // Kept here so a half-filled form survives switching pages.
  const [importForm, setImportForm] = useState<ImportForm>({
    url: "",
    name: "",
    rightsConfirmed: false,
  });

  // Show live progress on the video that is being processed.
  const { status } = pipeline;
  const videos = library.videos.map((video) =>
    status?.video_id === video.id ? { ...video, pipeline: status } : video
  );

  const openLibrary = (videoId: number | null) => {
    setOpenVideoId(videoId);
    goTo("library");
  };
  const playShorts = (items: ShortItem[], index: number) => setPlayer({ items, index });

  const handleMetadataSaved = (
    videoId: number,
    candidateId: number,
    metadata: ClipMetadata
  ) => {
    library.updateMetadata(videoId, candidateId, metadata);
    setPlayer(
      (current) =>
        current && {
          ...current,
          items: current.items.map((item) =>
            item.video.id === videoId && item.clip.candidate_id === candidateId
              ? { ...item, clip: { ...item.clip, metadata } }
              : item
          ),
        }
    );
  };

  return (
    <main className="app-shell">
      <Sidebar active={section} onNavigate={() => setOpenVideoId(null)} />

      <section className="main-content">
        <header className="topbar">
          <div>
            <div className="breadcrumb">Workspace / {SECTIONS[section]}</div>
            <h2>{SECTIONS[section]}</h2>
          </div>
        </header>

        {library.error && <div className="error-banner">{library.error}</div>}

        {section === "home" && (
          <HomePage
            videos={videos}
            loading={library.loading}
            status={status}
            onPlay={playShorts}
            onBrowseLibrary={() => openLibrary(null)}
          />
        )}

        {section === "import" && (
          <ImportPage pipeline={pipeline} form={importForm} onFormChange={setImportForm} />
        )}

        {section === "library" && (
          <>
            {pipeline.error && <div className="error-banner">{pipeline.error}</div>}
            <LibraryView
              videos={videos}
              loading={library.loading}
              openVideoId={openVideoId}
              onOpenVideo={setOpenVideoId}
              onPlay={playShorts}
              onMakeShorts={(videoId) => void pipeline.resume(videoId)}
              makeShortsBusy={pipeline.busy}
              onImport={() => goTo("import")}
            />
          </>
        )}

        {section === "shorts" && (
          <ShortsFeed
            videos={videos}
            loading={library.loading}
            onPlay={playShorts}
            onBrowseLibrary={() => openLibrary(null)}
          />
        )}

        {section === "scenes" && <ScenesPage videos={library.videos} />}

        <footer className="footer">
          <span>SatisfyingAI · Local AI Video Studio</span>
          <span>Built for private, local-first video workflows.</span>
        </footer>
      </section>

      {player && (
        <ShortPlayer
          items={player.items}
          index={player.index}
          onIndexChange={(index) => setPlayer((current) => current && { ...current, index })}
          onClose={() => setPlayer(null)}
          onOpenSource={(videoId) => {
            setPlayer(null);
            openLibrary(videoId);
          }}
          onMetadataSaved={handleMetadataSaved}
        />
      )}
    </main>
  );
}

export default App;
