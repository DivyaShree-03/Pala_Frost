export function LocationHeroIllustration() {
  return (
    <svg
      viewBox="0 0 220 124"
      className="hero-illustration"
      role="img"
      aria-label="Agricultural field and location pin illustration"
    >
      <rect x="8" y="8" width="204" height="108" rx="18" fill="#F4EDE0" />
      <path d="M8 86 Q64 66 122 82 T212 78 L212 116 L8 116 Z" fill="#DDE9D9" />
      <path d="M8 96 Q78 82 142 94 T212 92 L212 116 L8 116 Z" fill="#C2DBC0" />
      <circle cx="174" cy="34" r="14" fill="#F1CF76" />
      {/* Mustard blooms */}
      <circle cx="44" cy="84" r="4" fill="#D49B1A" />
      <circle cx="54" cy="80" r="3.5" fill="#D49B1A" />
      <circle cx="164" cy="84" r="4" fill="#D49B1A" />
      <circle cx="175" cy="88" r="3.5" fill="#D49B1A" />
      {/* Pin */}
      <path
        d="M110 24 C95 24 84 35 84 49 C84 67 110 92 110 92 C110 92 136 67 136 49 C136 35 125 24 110 24 Z"
        fill="#1B5E36"
      />
      <circle cx="110" cy="49" r="9.5" fill="#FFFDF8" />
      <circle cx="110" cy="49" r="4.5" fill="#D49B1A" />
    </svg>
  );
}

interface StationMapProps {
  selectedName: string;
  latitude: number;
  longitude: number;
  isHistoricalDemo: boolean;
}

export function StationMapCard({
  selectedName,
  latitude,
  longitude,
  isHistoricalDemo,
}: StationMapProps) {
  return (
    <div className="map-card">
      <div className="map-card-header">
        <span className="map-title">
          {selectedName} ({latitude.toFixed(2)}°N, {longitude.toFixed(2)}°E)
        </span>
        <span className="map-badge">
          {isHistoricalDemo ? 'Station map · Jan 12' : 'Illustrative station map'}
        </span>
      </div>
      <svg
        viewBox="0 0 320 120"
        className="map-svg"
        role="img"
        aria-label={`Illustrative Rajasthan station map centered on ${selectedName}`}
      >
        <rect x="0" y="0" width="320" height="120" rx="12" fill="#EEF3EA" />
        {/* Grid lines */}
        <line x1="0" y1="40" x2="320" y2="40" stroke="#DCE5D5" strokeWidth="1" />
        <line x1="0" y1="80" x2="320" y2="80" stroke="#DCE5D5" strokeWidth="1" />
        <line x1="80" y1="0" x2="80" y2="120" stroke="#DCE5D5" strokeWidth="1" />
        <line x1="160" y1="0" x2="160" y2="120" stroke="#DCE5D5" strokeWidth="1" />
        <line x1="240" y1="0" x2="240" y2="120" stroke="#DCE5D5" strokeWidth="1" />

        {/* Stylized northern Rajasthan pilot corridor */}
        <path
          d="M52,92 L134,34 L170,48 L194,38 L272,82"
          fill="none"
          stroke="#C8D6BF"
          strokeWidth="2"
          strokeDasharray="4 4"
        />

        {/* Other pilot points */}
        <circle cx="52" cy="92" r="4" fill="#8EA291" />
        <text x="52" y="106" fontSize="8.5" fill="#526054" textAnchor="middle">
          Nagaur
        </text>
        <circle cx="152" cy="54" r="4" fill="#8EA291" />
        <text x="152" y="68" fontSize="8.5" fill="#526054" textAnchor="middle">
          Fatehpur
        </text>
        <circle cx="196" cy="40" r="4" fill="#8EA291" />
        <text x="200" y="30" fontSize="8.5" fill="#526054" textAnchor="middle">
          Jhunjhunu
        </text>
        <circle cx="272" cy="82" r="4" fill="#8EA291" />
        <text x="272" y="96" fontSize="8.5" fill="#526054" textAnchor="middle">
          Bharatpur
        </text>

        {/* Highlighted selected/Churu area */}
        <circle cx="134" cy="34" r="18" fill="rgba(27,94,54,0.14)" stroke="#1B5E36" strokeWidth="1" />
        <circle cx="134" cy="34" r="6" fill="#1B5E36" />
        <circle cx="134" cy="34" r="2.4" fill="#FDF4DC" />
        <text x="116" y="22" fontSize="10" fontWeight="700" fill="#1B5E36">
          {selectedName}
        </text>
      </svg>
      <p className="map-caption">
        Illustrative Rajasthan pilot corridor (not live satellite imagery or farm-level boundary).
      </p>
    </div>
  );
}

export function MustardCropIllustration() {
  return (
    <svg viewBox="0 0 48 48" className="crop-icon" aria-hidden="true">
      <rect x="2" y="2" width="44" height="44" rx="12" fill="#FDF4DC" />
      <path d="M24 38 V15" stroke="#1B5E36" strokeWidth="2.4" strokeLinecap="round" />
      <path d="M24 28 C18 26 15 21 15 21" stroke="#1B5E36" strokeWidth="2" strokeLinecap="round" />
      <path d="M24 24 C30 22 33 17 33 17" stroke="#1B5E36" strokeWidth="2" strokeLinecap="round" />
      <circle cx="24" cy="13" r="4" fill="#D49B1A" />
      <circle cx="15" cy="20" r="3.2" fill="#D49B1A" />
      <circle cx="33" cy="17" r="3.2" fill="#D49B1A" />
    </svg>
  );
}
