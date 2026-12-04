/* Pollutants the API reports per county, in the order pages show them */
export const POLLUTANT_ORDER = ["PM2.5", "Ozone", "PM10", "NO2", "CO", "SO2"]

export const POLLUTANT_ABOUT: Record<string, string> = {
  "PM2.5": "Fine particles",
  Ozone: "Ground-level smog",
  PM10: "Dust and coarse particles",
  NO2: "Nitrogen dioxide, from exhaust",
  CO: "Carbon monoxide, from exhaust",
  SO2: "Sulfur dioxide, from industry",
}
