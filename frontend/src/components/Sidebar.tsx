import { SECTIONS, type Section } from "../hooks/useSection";

const ICONS: Record<Section, string> = {
  home: "⌂",
  import: "✧",
  library: "▤",
  shorts: "▣",
  scenes: "▦",
};

type Props = {
  active: Section;
  /** Runs on every click, even when that page is already open. */
  onNavigate: (section: Section) => void;
};

export function Sidebar({ active, onNavigate }: Props) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-icon">S</div>
        <div>
          <h1>SatisfyingAI</h1>
          <span>LOCAL VIDEO STUDIO</span>
        </div>
      </div>

      <nav className="navigation">
        <div className="nav-label">WORKSPACE</div>
        {(Object.keys(SECTIONS) as Section[]).map((section) => (
          <a
            key={section}
            href={`#${section}`}
            className={section === active ? "nav-item active" : "nav-item"}
            aria-current={section === active ? "page" : undefined}
            onClick={() => onNavigate(section)}
          >
            <span>{ICONS[section]}</span> {SECTIONS[section]}
          </a>
        ))}
      </nav>

      <div className="sidebar-bottom">
        <div className="local-status">
          <span className="status-dot" />
          <div>
            <strong>Local processing</strong>
            <small>Your files stay on this Mac</small>
          </div>
        </div>
        <div className="sidebar-version">SATISFYINGAI · v0.4.0</div>
      </div>
    </aside>
  );
}
