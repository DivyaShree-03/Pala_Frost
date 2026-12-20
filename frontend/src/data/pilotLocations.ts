export interface PilotLocation {
  location_id: string;
  name: string;
  district: string;
  latitude: number;
  longitude: number;
}

/** Verified six-location pilot registry matching backend/app/weather/stations.py. */
export const PILOT_LOCATIONS_FALLBACK: PilotLocation[] = [
  {
    location_id: 'churu_wmo_42170',
    name: 'Churu',
    district: 'Churu',
    latitude: 28.25,
    longitude: 74.9167,
  },
  {
    location_id: 'bharatpur_demo',
    name: 'Bharatpur',
    district: 'Bharatpur',
    latitude: 27.2152,
    longitude: 77.503,
  },
  {
    location_id: 'fatehpur_sikar_demo',
    name: 'Fatehpur',
    district: 'Sikar',
    latitude: 27.9946,
    longitude: 74.9561,
  },
  {
    location_id: 'harsawa_bara_sikar_demo',
    name: 'Harsawa Bara',
    district: 'Sikar',
    latitude: 27.9168,
    longitude: 74.9851,
  },
  {
    location_id: 'jhunjhunu_demo',
    name: 'Jhunjhunu',
    district: 'Jhunjhunu',
    latitude: 28.1256,
    longitude: 75.398,
  },
  {
    location_id: 'nagaur_demo',
    name: 'Nagaur',
    district: 'Nagaur',
    latitude: 27.202,
    longitude: 73.7339,
  },
];
