export type Lang = 'en' | 'hi';

export const COPY = {
  en: {
    brand: 'Pala',
    alertsLabel: 'Alerts',
    settingsLabel: 'Settings',
    navHome: 'Home',
    navInsights: 'Insights',
    navMarket: 'Market',
    listen: 'Listen',
    stopAudio: 'Stop',
    historicalExample: 'Historical example',
    liveTonight: 'Live tonight',

    // Screen 1: Initial Home
    initialTitle: 'Check tonight’s cold risk for your fields',
    initialSubtitle:
      'Allow location access to check if you are near our verified Churu station, or choose a Rajasthan pilot area manually.',
    useMyLocation: 'Use my location',
    checkingGps: 'Checking GPS...',
    manualSelectLabel: 'Or select area manually',
    manualPlaceholder: 'Choose a Rajasthan area...',
    confirmChuruBtn: 'Confirm Churu',
    chooseManuallyBtn: 'Choose manually',
    historicalEntryTitle: 'Explore a real cold night',
    historicalEntryDesc:
      'Inspect the verified January 12, 2026 Churu cold-night example (2.0 °C observed) without selecting a live region.',
    openHistoricalDemo: 'View Jan 12 Historical Example',

    // Screen 2: Location Confirmed
    changeLocation: 'Change location',
    historicalBanner: 'Historical Example — Jan 12, 2026 (Not today’s forecast)',
    liveNightLabel: 'Predicted overnight minimum (6 PM – 8 AM)',
    historicalNightLabel: 'Historical predicted overnight min (Jan 12)',
    observedMinLabel: 'Observed station minimum',
    lastUpdated: 'Updated',
    nextStepTitle: 'What to do next',
    forecastDetails: 'Forecast details',
    refreshForecast: 'Refresh',
    loadingWeather: 'Loading weather...',
    offlineNotice: 'Cannot reach weather service right now. Check connection and try again.',
    unvalidatedTitle: 'Local weather check not ready here',
    unvalidatedBody:
      'Station observations are not verified for this area yet, and Churu data does not represent other towns. Watch official IMD Jaipur advisories.',

    // Assessment states
    coldAgreementHeadline: 'Cold night likely — protect sensitive mustard plots',
    coldDisagreeHeadline: 'Cold night possible — forecasts disagree',
    splitColdHeadline: 'Forecast uncertain — some models show cold night',
    noColdHeadline: 'No strong cold signal below 5 °C',
    staleHeadline: 'Forecast uncertain — complete data unavailable',
    coldAgreementNote:
      'All 7 forecast models indicate overnight air temperatures may reach 5.0 °C or lower.',
    coldDisagreeNote:
      'Primary guidance shows <= 5.0 °C while warmer models disagree. Cold caution is retained.',
    splitColdNote:
      'Main forecasts stay above 5.0 °C, though at least one model signals colder conditions.',
    noColdNote:
      'Available forecasts stay above 5.0 °C, though ground frost in open fields cannot be ruled out.',
    staleNote:
      'Fresh complete forecast data is missing or outdated. Never treat missing data as safe.',
    nextStepCold:
      'Check official IMD Jaipur and local KVK advisories today; inspect low-lying mustard plots before evening.',
    nextStepUncertain:
      'Re-check the forecast before sunset and watch official IMD Jaipur updates.',
    nextStepRoutine:
      'Continue normal field care and monitor IMD Jaipur updates on clear calm nights.',
    nextStepStale:
      'Reconnect and refresh, or check official IMD Jaipur advisories directly.',

    // TTS messages
    hindiVoiceMissing:
      'Hindi voice data is missing on this device. Install Hindi (India) in Android Settings > Language > Text-to-speech output. Another language was not substituted.',
    englishVoiceMissing: 'English Text-to-Speech voice is unavailable on this device.',

    // Screen 3: Research
    researchEyebrow: 'RESEARCH · शोध',
    researchHeading: 'How we assess cold conditions',
    researchSubheading: 'ठंड का अंदाज़ा कैसे लगता है',
    researchEmpty: 'Historical research data has not been generated locally yet.',
    methodologyTitle: 'Methodology & limitations',

    // Screen 4: Market
    marketTitle: 'Market Prices',
    marketCropName: 'Mustard (Rapeseed / सरसों)',
    marketUnavailableTitle: 'Live mandi prices currently unavailable',
    marketUnavailableBody:
      'Genuine dated AGMARKNET price records could not be retrieved automatically without an authorized price feed. No prices or markets are invented.',
    viewMorePrices: 'View more prices on AGMARKNET',

    // Screen 5: Alerts
    alertsTitle: 'Alert Inbox',
    currentWarningsHeading: 'Current Live Warnings',
    noLiveWarnings:
      'No live warnings. Actionable live frost warnings remain disabled pending full validation.',
    historicalTestHeading: 'Historical & Test Entries (Non-Actionable)',
    noReplayAlerts: 'No historical or test entries recorded yet.',
    loadJan12Alert: 'Load Jan 12 Historical Entry',
    createTestAlert: 'Add Test Entry',
    markRead: 'Mark read',
    markUnread: 'Mark unread',
    backBtn: 'Back',

    // Settings
    settingsTitle: 'Connection Settings',
    serviceUrlLabel: 'Local Service URL',
    saveTestBtn: 'Save & Check',
    resetBtn: 'Reset Default',
  },
  hi: {
    brand: 'पाला',
    alertsLabel: 'चेतावनी',
    settingsLabel: 'सेटिंग्स',
    navHome: 'होम',
    navInsights: 'जांच',
    navMarket: 'बाज़ार',
    listen: 'सुनें',
    stopAudio: 'रोकें',
    historicalExample: 'पुराने मौसम का उदाहरण',
    liveTonight: 'आज रात (लाइव)',

    // Screen 1: Initial Home
    initialTitle: 'अपने खेत के लिए रात की ठंड जांचें',
    initialSubtitle:
      'सत्यापित चूरू केंद्र से दूरी जांचने के लिए लोकेशन अनुमति दें, या राजस्थान क्षेत्र सूची से चुनें।',
    useMyLocation: 'मेरा स्थान जांचें',
    checkingGps: 'GPS जांचा जा रहा है...',
    manualSelectLabel: 'या सूची से अपना क्षेत्र चुनें',
    manualPlaceholder: 'राजस्थान का क्षेत्र चुनें...',
    confirmChuruBtn: 'चूरू की पुष्टि करें',
    chooseManuallyBtn: 'सूची से चुनें',
    historicalEntryTitle: 'पुराने ठंडे दिन का उदाहरण देखें',
    historicalEntryDesc:
      'बिना लाइव क्षेत्र चुने 12 जनवरी 2026 की सत्यापित चूरू ठंडी रात (2.0 °C दर्ज) देखें।',
    openHistoricalDemo: '12 जनवरी उदाहरण देखें',

    // Screen 2: Location Confirmed
    changeLocation: 'क्षेत्र बदलें',
    historicalBanner: 'पुराने मौसम का उदाहरण — 12 जनवरी 2026 (आज का पूर्वानुमान नहीं)',
    liveNightLabel: 'अनुमानित रात का न्यूनतम (शाम 6 – सुबह 8)',
    historicalNightLabel: 'पुराना अनुमानित न्यूनतम (12 जन)',
    observedMinLabel: 'दर्ज न्यूनतम तापमान',
    lastUpdated: 'अपडेट समय',
    nextStepTitle: 'अगला कदम',
    forecastDetails: 'पूर्वानुमान विवरण',
    refreshForecast: 'ताज़ा करें',
    loadingWeather: 'मौसम लोड हो रहा है...',
    offlineNotice: 'अभी मौसम सेवा उपलब्ध नहीं है। इंटरनेट जांचें और फिर प्रयास करें।',
    unvalidatedTitle: 'इस क्षेत्र की जांच अभी तैयार नहीं है',
    unvalidatedBody:
      'इस क्षेत्र के लिए स्थानीय स्टेशन जांच अभी सत्यापित नहीं है, और चूरू के आंकड़े यहां लागू नहीं होते। आधिकारिक IMD जयपुर सलाह देखें।',

    // Assessment states
    coldAgreementHeadline: 'रात में अधिक ठंड पड़ सकती है — खेतों की जांच करें',
    coldDisagreeHeadline: 'रात में अधिक ठंड पड़ सकती है — अनुमान अलग-अलग हैं',
    splitColdHeadline: 'मौसम का अनुमान अभी स्पष्ट नहीं है',
    noColdHeadline: '5 °C से नीचे ठंड का स्पष्ट संकेत नहीं',
    staleHeadline: 'मौसम का अनुमान अभी स्पष्ट नहीं है — डेटा अधूरा है',
    coldAgreementNote:
      'सभी 7 मौसम मॉडल रात का तापमान 5.0 °C या उससे कम दिखा रहे हैं।',
    coldDisagreeNote:
      'मुख्य अनुमान 5.0 °C या कम दिखा रहा है जबकि कुछ मॉडल गर्म हैं। ठंड की सावधानी रखी गई है।',
    splitColdNote:
      'मुख्य अनुमान 5.0 °C से ऊपर हैं, लेकिन कुछ मॉडल ठंड दिखा रहे हैं।',
    noColdNote:
      'उपलब्ध पूर्वानुमान 5.0 °C से ऊपर हैं, पर खुले खेतों में पाला असंभव नहीं है।',
    staleNote:
      'ताज़ा या पूरा मौसम डेटा उपलब्ध नहीं है। अधूरे डेटा को सुरक्षित न मानें।',
    nextStepCold:
      'आज आधिकारिक IMD जयपुर और KVK की सलाह देखें; शाम से पहले निचले सरसों खेतों की जांच करें।',
    nextStepUncertain:
      'शाम से पहले पूर्वानुमान दोबारा जांचें और आधिकारिक IMD जयपुर अपडेट देखें।',
    nextStepRoutine:
      'सामान्य देखभाल जारी रखें और साफ शांत रातों में IMD जयपुर की सलाह देखते रहें।',
    nextStepStale:
      'इंटरनेट जोड़कर ताज़ा करें या सीधे आधिकारिक IMD जयपुर सलाह देखें।',

    // TTS messages
    hindiVoiceMissing:
      'इस फ़ोन में हिंदी आवाज़ (TTS) डेटा इंस्टॉल नहीं है। कृपया Android Settings > Language > Text-to-speech में Hindi (India) इंस्टॉल करें। अन्य भाषा की आवाज़ नहीं चलाई गई।',
    englishVoiceMissing: 'इस फ़ोन पर अंग्रेज़ी आवाज़ (TTS) उपलब्ध नहीं है।',

    // Screen 3: Research
    researchEyebrow: 'RESEARCH · शोध',
    researchHeading: 'How we assess cold conditions',
    researchSubheading: 'ठंड का अंदाज़ा कैसे लगता है',
    researchEmpty: 'ऐतिहासिक शोध डेटा अभी स्थानीय रूप से उपलब्ध नहीं है।',
    methodologyTitle: 'पद्धति और सीमाएं',

    // Screen 4: Market
    marketTitle: 'मंडी भाव',
    marketCropName: 'सरसों (Mustard)',
    marketUnavailableTitle: 'लाइव मंडी भाव अभी उपलब्ध नहीं हैं',
    marketUnavailableBody:
      'बिना अधिकृत डेटा फ़ीड के AGMARKNET से ताज़ा भाव स्वतः नहीं लाए जा सके। कोई नकली भाव या मंडी नहीं दिखाई गई है।',
    viewMorePrices: 'AGMARKNET पर अधिक भाव देखें',

    // Screen 5: Alerts
    alertsTitle: 'चेतावनी इनबॉक्स',
    currentWarningsHeading: 'वर्तमान लाइव चेतावनी',
    noLiveWarnings:
      'कोई लाइव चेतावनी नहीं। पूर्ण सत्यापन होने तक लाइव पाला चेतावनी बंद रखी गई है।',
    historicalTestHeading: 'पुराने और परीक्षण संदेश (गैर-कार्रवाई)',
    noReplayAlerts: 'अभी कोई पुराना या परीक्षण संदेश नहीं है।',
    loadJan12Alert: '12 जनवरी उदाहरण जोड़ें',
    createTestAlert: 'परीक्षण संदेश जोड़ें',
    markRead: 'पढ़ा गया',
    markUnread: 'अपठित करें',
    backBtn: 'वापस',

    // Settings
    settingsTitle: 'कनेक्शन सेटिंग्स',
    serviceUrlLabel: 'स्थानीय सेवा URL',
    saveTestBtn: 'सहेजें और जांचें',
    resetBtn: 'डिफ़ॉल्ट रीसेट',
  },
} as const;

export function stateHeadline(state: string, lang: Lang): string {
  const t = COPY[lang];
  switch (state) {
    case 'COLD_SIGNAL_STRONG_AGREEMENT':
      return t.coldAgreementHeadline;
    case 'COLD_SIGNAL_WITH_DISAGREEMENT':
      return t.coldDisagreeHeadline;
    case 'POSSIBLE_COLD_SPLIT_MODELS':
      return t.splitColdHeadline;
    case 'NO_COLD_SIGNAL_ABOVE_5C':
      return t.noColdHeadline;
    default:
      return t.staleHeadline;
  }
}

export function stateSummaryNote(state: string, lang: Lang): string {
  const t = COPY[lang];
  switch (state) {
    case 'COLD_SIGNAL_STRONG_AGREEMENT':
      return t.coldAgreementNote;
    case 'COLD_SIGNAL_WITH_DISAGREEMENT':
      return t.coldDisagreeNote;
    case 'POSSIBLE_COLD_SPLIT_MODELS':
      return t.splitColdNote;
    case 'NO_COLD_SIGNAL_ABOVE_5C':
      return t.noColdNote;
    default:
      return t.staleNote;
  }
}

export function stateNextStep(state: string, lang: Lang): string {
  const t = COPY[lang];
  switch (state) {
    case 'COLD_SIGNAL_STRONG_AGREEMENT':
    case 'COLD_SIGNAL_WITH_DISAGREEMENT':
      return t.nextStepCold;
    case 'POSSIBLE_COLD_SPLIT_MODELS':
      return t.nextStepUncertain;
    case 'NO_COLD_SIGNAL_ABOVE_5C':
      return t.nextStepRoutine;
    default:
      return t.nextStepStale;
  }
}
