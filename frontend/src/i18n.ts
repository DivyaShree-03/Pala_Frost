export type Lang = 'en' | 'hi';

export const COPY = {
  en: {
    brand: 'Pala',
    alertsLabel: 'Alerts',
    navHome: 'Home',
    navMarket: 'Market',
    navInsights: 'Insights',
    navProfile: 'Profile',
    selectLocation: 'Select location',
    useGps: 'Check my GPS',
    checkingGps: 'Checking GPS...',
    confirmArea: 'Confirm Churu',
    dismiss: 'Choose manually',
    historicalExample: 'Historical example',
    liveTonight: 'Live tonight',
    listen: 'Listen',
    stopAudio: 'Stop',
    details: 'Forecast details',
    nextStepTitle: 'What to do next',
    refreshForecast: 'Refresh forecast',
    offlineNotice: 'Cannot reach weather service right now. Check connection and try again.',
    loadingAssessment: 'Loading weather...',
    fullWindowLabel: 'Tonight low (6 PM – 8 AM)',
    sampledWindowLabel: 'Historical 4-check low',
    observedJan12Label: 'Observed Jan 12 low',
    unvalidatedTitle: 'Weather check not ready for this area',
    unvalidatedBody:
      'Local station observations are not verified for this area yet, and Churu readings do not apply here. Please watch official IMD Jaipur advisories.',
    coldAgreementHeadline: 'Cold night likely — protect sensitive mustard plots',
    coldDisagreeHeadline: 'Cold night possible — models disagree',
    splitColdHeadline: 'Forecast uncertain — some models show cold night',
    noColdHeadline: 'No strong cold signal above 5 °C',
    staleHeadline: 'Forecast uncertain — weather data incomplete or outdated',
    coldAgreementNote:
      'Forecast models agree that night temperatures may drop to 5 °C or below.',
    coldDisagreeNote:
      'Some models show night temperatures at or below 5 °C while others stay warmer. Cold risk is retained.',
    splitColdNote:
      'Main forecasts stay above 5 °C, but at least one model shows cold conditions around 5 °C or lower.',
    noColdNote:
      'Forecast air temperatures stay above 5 °C, though frost in open fields cannot be ruled out. Keep following official advisories.',
    staleNote:
      'Complete fresh weather data is unavailable. Never treat missing or old data as safe.',
    nextStepCold:
      'Check IMD Jaipur and local KVK advisories today; inspect low-lying or open mustard fields before evening.',
    nextStepUncertain:
      'Check the forecast again before sunset and follow official IMD Jaipur / KVK advisories.',
    nextStepRoutine:
      'Continue normal field care and keep checking IMD Jaipur weather updates on clear calm nights.',
    nextStepStale:
      'Reconnect and tap Refresh forecast, or check official IMD Jaipur advisories directly.',
    hindiVoiceMissing:
      'Hindi voice data is not installed on this device. Install Hindi (India) Text-to-Speech in Android Settings > System > Language > Text-to-speech output. (English voice was not substituted.)',
    englishVoiceMissing: 'English Text-to-Speech voice is not available on this device.',
    marketTitle: 'Mustard Market (AGMARKNET)',
    marketOpenOfficial: 'Open Official AGMARKNET Portal',
    marketChecking: 'Checking official market portal...',
    insightsTitle: 'Historical Weather Check (Churu)',
    profileTitle: 'Settings & Connection',
    closeAlerts: 'Back to Home',
  },
  hi: {
    brand: 'पाला',
    alertsLabel: 'चेतावनी',
    navHome: 'होम',
    navMarket: 'बाज़ार',
    navInsights: 'जांच',
    navProfile: 'सेटिंग्स',
    selectLocation: 'अपना क्षेत्र चुनें',
    useGps: 'GPS से क्षेत्र जांचें',
    checkingGps: 'GPS जांचा जा रहा है...',
    confirmArea: 'चूरू की पुष्टि करें',
    dismiss: 'सूची से चुनें',
    historicalExample: 'पुराने मौसम का उदाहरण',
    liveTonight: 'आज रात (लाइव)',
    listen: 'सुनें',
    stopAudio: 'रोकें',
    details: 'पूर्वानुमान विवरण',
    nextStepTitle: 'अगला कदम',
    refreshForecast: 'मौसम ताज़ा करें',
    offlineNotice: 'अभी मौसम सेवा उपलब्ध नहीं है। इंटरनेट जांचें और फिर प्रयास करें।',
    loadingAssessment: 'मौसम जानकारी लोड हो रही है...',
    fullWindowLabel: 'रात का न्यूनतम (शाम 6 – सुबह 8)',
    sampledWindowLabel: 'ऐतिहासिक 4-समय न्यूनतम',
    observedJan12Label: '12 जनवरी दर्ज न्यूनतम',
    unvalidatedTitle: 'इस क्षेत्र की जांच अभी उपलब्ध नहीं है',
    unvalidatedBody:
      'इस क्षेत्र के लिए स्थानीय मौसम जांच अभी उपलब्ध नहीं है, और चूरू के आंकड़े यहां लागू नहीं होते। कृपया आधिकारिक IMD जयपुर सलाह देखें।',
    coldAgreementHeadline: 'रात में अधिक ठंड पड़ सकती है — खेतों की जांच करें',
    coldDisagreeHeadline: 'रात में अधिक ठंड पड़ सकती है — अनुमानों में अंतर है',
    splitColdHeadline: 'मौसम का अनुमान अभी स्पष्ट नहीं है — कुछ मॉडल ठंड दिखा रहे हैं',
    noColdHeadline: '5 °C से नीचे ठंड का स्पष्ट संकेत नहीं',
    staleHeadline: 'मौसम का अनुमान अभी स्पष्ट नहीं है — पूरा डेटा उपलब्ध नहीं',
    coldAgreementNote:
      'सभी मौसम मॉडल रात में 5 °C या उससे कम तापमान का संकेत दे रहे हैं।',
    coldDisagreeNote:
      'कुछ मॉडल रात में 5 °C या कम तापमान दिखा रहे हैं जबकि कुछ अधिक तापमान दिखा रहे हैं। ठंड का संकेत बना हुआ है।',
    splitColdNote:
      'मुख्य अनुमान 5 °C से ऊपर हैं, लेकिन कुछ मॉडल ठंड की संभावना दिखा रहे हैं।',
    noColdNote:
      'पूर्वानुमान तापमान 5 °C से ऊपर है, लेकिन खुले खेतों में पाला असंभव नहीं है। आधिकारिक सलाह देखते रहें।',
    staleNote:
      'ताज़ा या पूरा मौसम डेटा उपलब्ध नहीं है। अधूरे डेटा को सुरक्षित न मानें।',
    nextStepCold:
      'आज IMD जयपुर और स्थानीय कृषि विज्ञान केंद्र (KVK) की सलाह देखें; शाम से पहले खुले या निचले सरसों खेतों का निरीक्षण करें।',
    nextStepUncertain:
      'शाम से पहले पूर्वानुमान दोबारा जांचें और आधिकारिक IMD जयपुर / KVK सलाह का पालन करें।',
    nextStepRoutine:
      'सामान्य देखभाल जारी रखें और साफ शांत रातों में IMD जयपुर के अपडेट देखते रहें।',
    nextStepStale:
      'इंटरनेट जोड़कर मौसम ताज़ा करें या सीधे आधिकारिक IMD जयपुर सलाह देखें।',
    hindiVoiceMissing:
      'इस फ़ोन में हिंदी आवाज़ (TTS) डेटा इंस्टॉल नहीं है। कृपया Android Settings > Language > Text-to-speech में Hindi (India) डाउनलोड करें। (अन्य भाषा की आवाज़ नहीं चलाई गई।)',
    englishVoiceMissing: 'इस फ़ोन पर अंग्रेज़ी आवाज़ (TTS) उपलब्ध नहीं है।',
    marketTitle: 'सरसों बाज़ार भाव (AGMARKNET)',
    marketOpenOfficial: 'आधिकारिक AGMARKNET पोर्टल खोलें',
    marketChecking: 'आधिकारिक बाज़ार पोर्टल जांचा जा रहा है...',
    insightsTitle: 'पिछले मौसम की जांच (चूरू)',
    profileTitle: 'सेटिंग्स और कनेक्शन',
    closeAlerts: 'होम पर लौटें',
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
