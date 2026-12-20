import { COPY, type Lang } from '../i18n';

export type PrimaryTab = 'home' | 'insights' | 'market';

interface Props {
  activeTab: PrimaryTab;
  showSubView: boolean;
  lang: Lang;
  isSpeaking: boolean;
  onSelectTab: (tab: PrimaryTab) => void;
  onListen: () => void;
}

export function BottomNav({
  activeTab,
  showSubView,
  lang,
  isSpeaking,
  onSelectTab,
  onListen,
}: Props) {
  const t = COPY[lang];

  return (
    <nav className="curved-nav-wrap" aria-label="Primary navigation">
      {/* Smooth convex upward curve centered above Insights and cradling the Listen button */}
      <svg
        className="curved-nav-bg"
        viewBox="0 0 360 96"
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        <path
          d="M 0,34 L 96,34 C 128,34 136,4 180,4 C 224,4 232,34 264,34 L 360,34 L 360,96 L 0,96 Z"
          fill="#FFFDF8"
        />
        <path
          d="M 0,34 L 96,34 C 128,34 136,4 180,4 C 224,4 232,34 264,34 L 360,34"
          fill="none"
          stroke="#DFD6C3"
          strokeWidth="1.4"
        />
      </svg>

      {/* Independent circular Listen action directly above Insights */}
      <button
        type="button"
        className={`listen-fab ${isSpeaking ? 'speaking' : ''}`}
        onClick={onListen}
        aria-label={isSpeaking ? t.stopAudio : t.listen}
      >
        <svg viewBox="0 0 24 24" className="listen-icon" aria-hidden="true">
          {isSpeaking ? (
            <rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" />
          ) : (
            <path
              d="M3 10v4h4l5 5V5L7 10H3zm13.5 2c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02zM14 3.23v2.06c2.89.86 5 3.54 5 6.71s-2.11 5.85-5 6.71v2.06c4.01-.91 7-4.49 7-8.77s-2.99-7.86-7-8.77z"
              fill="currentColor"
            />
          )}
        </svg>
        <span className="listen-fab-label">{isSpeaking ? t.stopAudio : t.listen}</span>
      </button>

      {/* Three equally spaced tabs: Home, Insights (directly under Listen), Market */}
      <div className="curved-nav-tabs">
        <button
          type="button"
          className={`curved-tab ${!showSubView && activeTab === 'home' ? 'active' : ''}`}
          aria-current={!showSubView && activeTab === 'home' ? 'page' : undefined}
          onClick={() => onSelectTab('home')}
        >
          <svg viewBox="0 0 24 24" className="tab-icon" aria-hidden="true">
            <path
              d="M12 3L3 10.5V21h6v-6h6v6h6V10.5L12 3z"
              fill="currentColor"
            />
          </svg>
          <span>{t.navHome}</span>
        </button>

        <button
          type="button"
          className={`curved-tab curved-tab-center ${
            !showSubView && activeTab === 'insights' ? 'active' : ''
          }`}
          aria-current={!showSubView && activeTab === 'insights' ? 'page' : undefined}
          onClick={() => onSelectTab('insights')}
        >
          <svg viewBox="0 0 24 24" className="tab-icon" aria-hidden="true">
            <path
              d="M4 19h16v2H4v-2zm2-4h3v3H6v-3zm4.5-4h3v7h-3v-7zM15 7h3v11h-3V7z"
              fill="currentColor"
            />
          </svg>
          <span>{t.navInsights}</span>
        </button>

        <button
          type="button"
          className={`curved-tab ${!showSubView && activeTab === 'market' ? 'active' : ''}`}
          aria-current={!showSubView && activeTab === 'market' ? 'page' : undefined}
          onClick={() => onSelectTab('market')}
        >
          <svg viewBox="0 0 24 24" className="tab-icon" aria-hidden="true">
            <path
              d="M4 6h16l-1.5 5H5.5L4 6zm1 7h14v7H5v-7zm4 2v3h6v-3H9z"
              fill="currentColor"
            />
          </svg>
          <span>{t.navMarket}</span>
        </button>
      </div>
    </nav>
  );
}
