import type { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId: 'in.pala.v2',
  appName: 'Pala V2',
  webDir: 'dist',
  server: {
    androidScheme: 'http',
  },
};

export default config;
