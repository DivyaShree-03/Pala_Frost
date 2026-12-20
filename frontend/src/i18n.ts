export type Lang = 'en' | 'hi';

const LOCATION_HI: Record<string, { name: string; district: string }> = {
  churu_wmo_42170: { name: 'चूरू', district: 'चूरू' },
  bharatpur_demo: { name: 'भरतपुर', district: 'भरतपुर' },
  fatehpur_sikar_demo: { name: 'फतेहपुर', district: 'सीकर' },
  harsawa_bara_sikar_demo: { name: 'हरसावा बड़ा', district: 'सीकर' },
  jhunjhunu_demo: { name: 'झुंझुनू', district: 'झुंझुनू' },
  nagaur_demo: { name: 'नागौर', district: 'नागौर' },
};

const CROP_HI: Record<string, string> = {
  mustard: 'सरसों',
  rapeseed: 'तोरिया / सरसों',
  wheat: 'गेहूं',
  gram: 'चना',
  bengal: 'चना',
  barley: 'जौ',
  bajra: 'बाजरा',
  guar: 'ग्वार',
  cumin: 'जीरा',
  jeera: 'जीरा',
  groundnut: 'मूंगफली',
  soyabean: 'सोयाबीन',
  moong: 'मूंग',
  moth: 'मोठ',
  cotton: 'कपास',
  onion: 'प्याज',
  potato: 'आलू',
  tomato: 'टमाटर',
  coriander: 'धनिया',
  fenugreek: 'मेथी',
  sesamum: 'तिल',
};

export function localizeLocationName(locationId: string | null, enName: string, lang: Lang): string {
  if (lang === 'hi' && locationId && LOCATION_HI[locationId]) {
    return LOCATION_HI[locationId].name;
  }
  return enName;
}

const DISTRICT_HI: Record<string, string> = {
  churu: 'चूरू',
  bharatpur: 'भरतपुर',
  sikar: 'सीकर',
  jhunjhunu: 'झुंझुनू',
  jhunjhunun: 'झुंझुनू',
  nagaur: 'नागौर',
  jaipur: 'जयपुर',
  bikaner: 'बीकानेर',
  alwar: 'अलवर',
  ajmer: 'अजमेर',
  jodhpur: 'जोधपुर',
  kota: 'कोटा',
  ganganagar: 'श्रीगंगानगर',
  hanumangarh: 'हनुमानगढ़',
  tonk: 'टोंक',
  barmer: 'बाड़मेर',
  pali: 'पाली',
  dausa: 'दौसा',
  karauli: 'करौली',
  dholpur: 'धौलपुर',
  bhilwara: 'भीलवाड़ा',
  udaipur: 'उदयपुर',
  jaisalmer: 'जैसलमेर',
  jalore: 'जालौर',
  sirohi: 'सिरोही',
  bundi: 'बूंदी',
  baran: 'बारां',
  jhalawar: 'झालावाड़',
  chittorgarh: 'चित्तौड़गढ़',
};

export function localizeDistrictName(locationId: string | null, enDistrict: string, lang: Lang): string {
  if (lang === 'hi') {
    if (locationId && LOCATION_HI[locationId]) {
      return LOCATION_HI[locationId].district;
    }
    const key = enDistrict.trim().toLowerCase();
    if (DISTRICT_HI[key]) {
      return DISTRICT_HI[key];
    }
  }
  return enDistrict;
}

export function localizeCropName(crop: string, lang: Lang): string {
  if (lang !== 'hi') {
    return crop;
  }
  const low = crop.toLowerCase();
  for (const [k, hi] of Object.entries(CROP_HI)) {
    if (low.includes(k)) {
      return hi;
    }
  }
  return crop;
}

export const COPY = {
  en: {
    brand: 'Pala',
    alertsLabel: 'Alerts',
    navHome: 'Home',
    navInsights: 'Insights',
    navMarket: 'Market',
    listen: 'Listen',
    stopAudio: 'Stop',

    // Screen 1: Initial Home
    initialTitle: 'Check tonight’s cold risk for your fields',
    initialSubtitle:
      'Allow location access to fetch live local weather and check Churu coverage, or choose a Rajasthan area manually.',
    useMyLocation: 'Use my location',
    checkingGps: 'Checking GPS...',
    manualSelectLabel: 'Or select area manually',
    manualPlaceholder: 'Choose a Rajasthan area...',
    confirmChuruBtn: 'Confirm Churu',
    chooseManuallyBtn: 'Choose manually',
    gpsDenied: 'Location permission was denied. Please choose your area manually or try again.',
    gpsDisabled: 'Device GPS is turned off. Turn on location services or choose your area manually.',
    gpsTimeout: 'GPS request timed out. Please try again or choose your area manually.',
    gpsUnavailable: 'Unable to obtain GPS coordinates. Please choose your area manually.',
    gpsUnsupported: 'Location access is not supported here. Please select your area manually.',

    // Screen 2: Location Confirmed
    changeLocation: 'Change location',
    currentTempLabel: 'Current temperature',
    forecastTempLabel: 'Tonight’s forecast minimum',
    tonightMinLabel: 'Tonight’s forecast minimum',
    lastUpdated: 'Last updated',
    nextStepTitle: 'What to do next',
    loadingWeather: 'Fetching live weather...',
    offlineNotice: 'Cannot reach weather service right now. Check your connection and try again.',
    unsupportedAssessmentTitle: 'Frost assessment unavailable',
    unsupportedAssessmentBody:
      'Live temperatures are shown for your area, but frost risk screening is validated only near Churu station. Watch official IMD advisories.',
    pilotOutsideBanner: 'Showing live local weather; Churu frost screening does not apply here.',
    uncertaintyBadge: 'Models disagree — uncertainty remains',
    mapIllustrativeLabel: 'Station map',
    mapCaption: 'Illustrative Rajasthan region map (not live satellite imagery).',

    // Assessment states
    coldAgreementHeadline: 'Cold night likely — protect sensitive mustard plots',
    coldDisagreeHeadline: 'Cold night possible — forecasts disagree',
    splitColdHeadline: 'Forecast uncertain — some models show cold night',
    noColdHeadline: 'No strong cold signal below 5 °C',
    staleHeadline: 'Forecast uncertain — complete data unavailable',
    coldAgreementNote: 'Forecast models indicate tonight may drop to 5 °C or lower.',
    coldDisagreeNote: 'Primary forecast reaches 5 °C or lower while warmer models disagree.',
    splitColdNote: 'Main forecasts stay above 5 °C, though colder runs exist.',
    noColdNote: 'Forecasts stay above 5 °C, though frost in open fields cannot be ruled out.',
    staleNote: 'Fresh forecast data is incomplete or outdated. Do not treat missing data as safe.',
    nextStepCold:
      'Check official IMD Jaipur and local KVK advisories today and inspect open mustard fields before evening.',
    nextStepUncertain:
      'Check the forecast again before sunset and follow official IMD Jaipur updates.',
    nextStepRoutine:
      'Continue routine field care and watch IMD Jaipur updates on clear calm nights.',
    nextStepStale: 'Reconnect and refresh weather, or check official IMD Jaipur advisories.',

    // TTS messages
    hindiVoiceMissing:
      'Hindi voice data is missing on this device. Install Hindi (India) in Android Settings > Language > Text-to-speech output.',
    englishVoiceMissing: 'English Text-to-Speech voice is unavailable on this device.',

    // Screen 3: Research / Insights
    researchEmpty: 'Historical validation summary is not loaded locally yet.',
    insightsLoading: 'Loading Churu validation evidence...',
    insightsOfflineNotice: 'Showing bundled verified Churu Phase 1B archive.',
    researchUnavailableTitle: 'Historical validation unavailable',
    researchUnavailableBody: (name: string) =>
      `No verified weather-station archive is available for ${name}. Churu station validation must not be assumed to apply here.`,
    researchNoLocationBody:
      'Historical station validation is available only for Churu (WMO 42170). Select a location on Home or view the Churu case study below.',
    viewChuruCaseStudy: 'View Churu research case study (WMO 42170)',
    churuCaseHeading: 'Churu (WMO 42170) · Case Study',
    jan12CompareTitle: 'Churu Jan 12 Cold-Night Case',
    observedLabel: 'Observed (GHCNh)',
    ecmwfLabel: 'ECMWF Forecast',
    medianLabel: '7-Model Median',
    janChartTitle: (n: number) => `January Validation (${n} nights)`,
    janTableTitle: (n: number) => `January Performance (${n} nights)`,
    decChartTitle: (n: number) => `December Validation (${n} nights)`,
    decTableTitle: (n: number) => `December Performance (${n} nights)`,
    colStrategy: 'Forecast',
    colMae: 'MAE',
    colRmse: 'RMSE',
    colBias: 'Bias',
    insightsSourceNote:
      'Sources: Open-Meteo archives, NOAA GHCN-Hourly (INM00042170), and Ogimet SYNOP (WMO 42170), Jan & Dec 2026. Station air-temperature validation is not field-level frost validation; December runs use assumed publication delays.',

    // Screen 4: Market
    marketTitle: 'Market Prices',
    marketCropDefault: 'Mustard',
    marketHighestBadge: 'Highest comparable modal price',
    marketComparableNote: (crop: string, variety: string, grade: string, dateStr: string, mandi: string, price: number, unit: string, count: number) =>
      `Highest reported modal price across ${count} markets for ${crop} (${variety}, ${grade}, ${dateStr}): ${mandi} at ${price} ${unit}. Not a guaranteed selling price.`,
    marketScopeDistrict: (d: string) => `District records: ${d}, Rajasthan`,
    marketScopeRajasthan: 'Showing Rajasthan-wide AGMARKNET prices (local district records unavailable)',
    marketUnitQuintal: 'quintal',
    marketUnavailableTitle: 'Live mandi prices currently unavailable',
    marketUnavailableBody:
      'Genuine dated AGMARKNET records are unavailable right now. Open the official portal below; no prices are invented.',
    marketMissingKeyTitle: 'Market API credentials not configured',
    marketNoRecordsTitle: 'No matching mandi records found',
    marketTimeoutTitle: 'Market request timed out',
    marketUpstreamErrorTitle: 'AGMARKNET service error',
    marketBackendUnreachableTitle: 'Cannot reach Pala backend',
    marketTimeoutBody:
      'The request timed out before receiving mandi records. Tap Retry or open the official AGMARKNET portal.',
    marketBackendUnreachableBody:
      'Check that the local Pala backend is running and tap Retry.',
    retryMarketBtn: 'Retry',
    viewMorePrices: 'View more prices',
    unitQuintal: 'INR/Quintal',

    // Screen 5: Alerts
    alertsTitle: 'Alerts',
    liveUpdateBadge: 'Informational update · Live warnings disabled',
    selectedLocationLabel: 'Location',
    noLocationSelected: 'No location selected',
    lastForecastCheckLabel: 'Last forecast check',
    selectLocationPrompt: 'Select your location on Home to check live updates.',
    pastNightAlertsHeading: 'Past-Night Alerts',
    noReplayAlerts: 'No past-night alerts recorded.',
    markRead: 'Mark read',
    markUnread: 'Mark unread',
    badgeHistorical: 'HISTORICAL · NON-ACTIONABLE',
    badgeLive: 'INFORMATIONAL',
    backBtn: 'Back',
    historicalAlertHeadline: 'Churu Jan 12, 2026 — Cold night signal',
    coldAlertToggleLabel: 'Cold-night alerts',
    toggleOn: 'On',
    toggleOff: 'Off',
    notifScopeChuru: 'Background checks run for Churu cold signals.',
    notifScopeOther: 'Alerts apply only when Churu is confirmed.',
    notifPermissionDenied: 'Notification permission was denied. Enable it in Android Settings.',
  },
  hi: {
    brand: 'पाला',
    alertsLabel: 'चेतावनी',
    navHome: 'होम',
    navInsights: 'जांच',
    navMarket: 'बाज़ार',
    listen: 'सुनें',
    stopAudio: 'रोकें',

    // Screen 1: Initial Home
    initialTitle: 'अपने खेत के लिए रात की ठंड जांचें',
    initialSubtitle:
      'स्थानीय लाइव मौसम देखने और चूरू क्षेत्र जांचने के लिए लोकेशन अनुमति दें, या सूची से अपना क्षेत्र चुनें।',
    useMyLocation: 'मेरा स्थान जांचें',
    checkingGps: 'GPS जांचा जा रहा है...',
    manualSelectLabel: 'या सूची से अपना क्षेत्र चुनें',
    manualPlaceholder: 'राजस्थान का क्षेत्र चुनें...',
    confirmChuruBtn: 'चूरू की पुष्टि करें',
    chooseManuallyBtn: 'सूची से चुनें',
    gpsDenied: 'लोकेशन अनुमति अस्वीकृत हुई। कृपया सूची से अपना क्षेत्र चुनें या पुनः प्रयास करें।',
    gpsDisabled: 'फ़ोन का GPS बंद है। लोकेशन चालू करें या सूची से अपना क्षेत्र चुनें।',
    gpsTimeout: 'GPS खोजने में समय समाप्त हो गया। कृपया पुनः प्रयास करें या सूची से चुनें।',
    gpsUnavailable: 'GPS स्थान प्राप्त नहीं हो सका। कृपया सूची से अपना क्षेत्र चुनें।',
    gpsUnsupported: 'इस डिवाइस में लोकेशन सेवा उपलब्ध नहीं है। कृपया सूची से क्षेत्र चुनें।',

    // Screen 2: Location Confirmed
    changeLocation: 'क्षेत्र बदलें',
    currentTempLabel: 'वर्तमान तापमान',
    forecastTempLabel: 'आज रात का संभावित न्यूनतम',
    tonightMinLabel: 'आज रात का संभावित न्यूनतम',
    lastUpdated: 'अंतिम अपडेट',
    nextStepTitle: 'अगला कदम',
    loadingWeather: 'लाइव मौसम लोड हो रहा है...',
    offlineNotice: 'अभी मौसम सेवा उपलब्ध नहीं है। इंटरनेट जांचें और फिर प्रयास करें।',
    unsupportedAssessmentTitle: 'पाला आकलन उपलब्ध नहीं',
    unsupportedAssessmentBody:
      'आपके स्थान का लाइव तापमान दिखाया जा रहा है, लेकिन पाला जोखिम जांच केवल चूरू केंद्र के पास मान्य है। आधिकारिक मौसम सलाह देखें।',
    pilotOutsideBanner: 'लाइव स्थानीय तापमान दिखाया जा रहा है; चूरू पाला आकलन यहां लागू नहीं है।',
    uncertaintyBadge: 'मॉडलों में मतभेद — अनिश्चितता बनी है',
    mapIllustrativeLabel: 'क्षेत्र मानचित्र',
    mapCaption: 'राजस्थान क्षेत्र का सांकेतिक मानचित्र (लाइव उपग्रह चित्र नहीं)।',

    // Assessment states
    coldAgreementHeadline: 'रात में अधिक ठंड पड़ सकती है — खेतों की जांच करें',
    coldDisagreeHeadline: 'रात में अधिक ठंड पड़ सकती है — अनुमान अलग हैं',
    splitColdHeadline: 'मौसम का अनुमान अभी स्पष्ट नहीं है',
    noColdHeadline: '5 °C से नीचे ठंड का स्पष्ट संकेत नहीं',
    staleHeadline: 'मौसम का अनुमान अभी स्पष्ट नहीं है — डेटा अधूरा है',
    coldAgreementNote: 'सभी मौसम मॉडल आज रात 5 °C या उससे कम तापमान का संकेत दे रहे हैं।',
    coldDisagreeNote: 'मुख्य अनुमान 5 °C या कम दिखा रहा है जबकि कुछ मॉडल गर्म हैं।',
    splitColdNote: 'मुख्य अनुमान 5 °C से ऊपर हैं, पर कुछ मॉडल ठंड दिखा रहे हैं।',
    noColdNote: 'पूर्वानुमान 5 °C से ऊपर है, लेकिन खुले खेतों में पाला असंभव नहीं है।',
    staleNote: 'ताज़ा मौसम डेटा अधूरा या पुराना है। अधूरे डेटा को सुरक्षित न मानें।',
    nextStepCold:
      'आज आधिकारिक मौसम विभाग (जयपुर) और कृषि विज्ञान केंद्र की सलाह देखें; शाम से पहले निचले सरसों खेतों की जांच करें।',
    nextStepUncertain:
      'शाम से पहले पूर्वानुमान दोबारा जांचें और आधिकारिक मौसम अपडेट देखते रहें।',
    nextStepRoutine:
      'सामान्य देखभाल जारी रखें और साफ शांत रातों में मौसम अपडेट देखते रहें।',
    nextStepStale:
      'इंटरनेट जोड़कर मौसम ताज़ा करें या सीधे आधिकारिक मौसम सलाह देखें।',

    // TTS messages
    hindiVoiceMissing:
      'इस फ़ोन में हिंदी आवाज़ (TTS) डेटा इंस्टॉल नहीं है। कृपया फ़ोन सेटिंग्स में Hindi (India) आवाज़ डाउनलोड करें।',
    englishVoiceMissing: 'इस फ़ोन पर अंग्रेज़ी आवाज़ (TTS) उपलब्ध नहीं है।',

    // Screen 3: Research / Insights
    researchEmpty: 'ऐतिहासिक सत्यापन रिपोर्ट अभी स्थानीय रूप से लोड नहीं है।',
    insightsLoading: 'चूरू सत्यापन डेटा लोड हो रहा है...',
    insightsOfflineNotice: 'डिवाइस में संग्रहीत चूरू का सत्यापित Phase 1B डेटा दिखाया गया है।',
    researchUnavailableTitle: 'ऐतिहासिक सत्यापन उपलब्ध नहीं',
    researchUnavailableBody: (name: string) =>
      `${name} के लिए कोई सत्यापित मौसम केंद्र अभिलेख उपलब्ध नहीं है। चूरू के परिणाम यहां लागू नहीं माने जा सकते।`,
    researchNoLocationBody:
      'ऐतिहासिक मौसम सत्यापन केवल चूरू (WMO 42170) के लिए उपलब्ध है। होम पर स्थान चुनें या नीचे चूरू केस स्टडी देखें।',
    viewChuruCaseStudy: 'चूरू शोध केस स्टडी देखें (WMO 42170)',
    churuCaseHeading: 'चूरू (WMO 42170) · केस स्टडी',
    jan12CompareTitle: 'चूरू 12 जनवरी की ठंडी रात',
    observedLabel: 'दर्ज तापमान',
    ecmwfLabel: 'ECMWF अनुमान',
    medianLabel: '7-मॉडल मध्यमान',
    janChartTitle: (n: number) => `जनवरी तुलना (${n} रातें)`,
    janTableTitle: (n: number) => `जनवरी प्रदर्शन (${n} रातें)`,
    decChartTitle: (n: number) => `दिसंबर तुलना (${n} रातें)`,
    decTableTitle: (n: number) => `दिसंबर प्रदर्शन (${n} रातें)`,
    colStrategy: 'मॉडल',
    colMae: 'औसत त्रुटि',
    colRmse: 'RMSE',
    colBias: 'झुकाव',
    insightsSourceNote:
      'स्रोत: Open-Meteo अभिलेखागार, NOAA GHCN-Hourly (INM00042170), और Ogimet SYNOP (WMO 42170), जनवरी व दिसंबर 2026। स्टेशन हवा तापमान की जांच खेत-स्तर के पाले की पुष्टि नहीं है; दिसंबर मॉडल में अनुमानित प्रकाशन देरी मानी गई है।',

    // Screen 4: Market
    marketTitle: 'मंडी भाव',
    marketCropDefault: 'सरसों',
    marketHighestBadge: 'समान श्रेणी में सर्वाधिक भाव',
    marketComparableNote: (crop: string, variety: string, grade: string, dateStr: string, mandi: string, price: number, unit: string, count: number) =>
      `${count} मंडियों में ${crop} (${variety}, ${grade}, ${dateStr}) का सर्वाधिक दर्ज मोडल भाव: ${mandi} में ${price} ${unit}। यह निश्चित बिक्री मूल्य नहीं है।`,
    marketScopeDistrict: (d: string) => `ज़िला मंडी भाव: ${d}, राजस्थान`,
    marketScopeRajasthan: 'पूरे राजस्थान के AGMARKNET भाव दिखाए गए हैं (स्थानीय ज़िला डेटा अनुपलब्ध)',
    marketUnitQuintal: 'क्विंटल',
    marketUnavailableTitle: 'लाइव मंडी भाव अभी उपलब्ध नहीं हैं',
    marketUnavailableBody:
      'आधिकारिक डेटा फ़ीड से ताज़ा भाव अभी प्राप्त नहीं हुए। कोई नकली भाव नहीं दिखाया गया है; नीचे आधिकारिक पोर्टल खोलें।',
    marketMissingKeyTitle: 'मंडी API कुंजी सेट नहीं है',
    marketNoRecordsTitle: 'कोई मंडी रिकॉर्ड नहीं मिला',
    marketTimeoutTitle: 'मंडी भाव अनुरोध का समय समाप्त',
    marketUpstreamErrorTitle: 'AGMARKNET सेवा त्रुटि',
    marketBackendUnreachableTitle: 'पाला बैकएंड से संपर्क नहीं हो सका',
    marketTimeoutBody:
      'मंडी भाव मिलने से पहले समय समाप्त हो गया। पुनः प्रयास करें या आधिकारिक AGMARKNET पोर्टल खोलें।',
    marketBackendUnreachableBody:
      'जांचें कि बैकएंड चल रहा है और पुनः प्रयास करें।',
    retryMarketBtn: 'पुनः प्रयास करें',
    viewMorePrices: 'अधिक भाव देखें',
    unitQuintal: '₹/क्विंटल',

    // Screen 5: Alerts
    alertsTitle: 'चेतावनी',
    liveUpdateBadge: 'सूचनात्मक अपडेट · लाइव चेतावनी बंद है',
    selectedLocationLabel: 'स्थान',
    noLocationSelected: 'कोई स्थान नहीं चुना',
    lastForecastCheckLabel: 'अंतिम पूर्वानुमान जांच',
    selectLocationPrompt: 'लाइव अपडेट देखने के लिए होम पर अपना क्षेत्र चुनें।',
    pastNightAlertsHeading: 'पिछली रात की सूचनाएं',
    noReplayAlerts: 'पिछली रात का कोई संदेश दर्ज नहीं है।',
    markRead: 'पढ़ा गया',
    markUnread: 'अपठित करें',
    badgeHistorical: 'पुराना उदाहरण · गैर-कार्रवाई',
    badgeLive: 'सूचनात्मक',
    backBtn: 'वापस',
    historicalAlertHeadline: 'चूरू 12 जनवरी 2026 — ठंडी रात का संकेत',
    coldAlertToggleLabel: 'ठंड की सूचनाएं',
    toggleOn: 'चालू',
    toggleOff: 'बंद',
    notifScopeChuru: 'चूरू के लिए ठंडी रात की बैकग्राउंड जांच सक्रिय है।',
    notifScopeOther: 'सूचनाएं केवल चूरू चुनने पर सक्रिय होती हैं।',
    notifPermissionDenied: 'सूचना अनुमति अस्वीकृत हुई। कृपया फ़ोन सेटिंग्स से अनुमति दें।',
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
