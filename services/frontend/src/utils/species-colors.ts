/**
 * One colour per species, for the boxes and labels on photos.
 *
 * The palette is the one of AddaxAI (backend/app/api/crud/label_colors.py):
 * 18 colours, ordered so that each differs as much as possible from the one
 * before it. The species of a project take them in alphabetical order, so no
 * two share a colour until there are more than 18.
 */
import { PRIMARY_LIGHT, textOn } from '../lib/colors';

const SPECIES_PALETTE = [
  '#882000', '#73c076', '#d48dd8', '#17559b', '#326402', '#82326c',
  '#79abfc', '#cba63a', '#db6371', '#8059bb', '#849b11', '#8f2e3d',
  '#00c3ca', '#d06819', '#008e6a', '#ee8d71', '#0084b2', '#987000',
];

let speciesColors: Map<string, string> = new Map();

/** Give every species of the project its colour. Call this with the full
 *  list, so a colour does not depend on the filters. */
export function setSpeciesContext(speciesList: string[]): void {
  const sorted = [...new Set(speciesList.map((s) => s.toLowerCase()))].sort();
  speciesColors = new Map(sorted.map((s, i) => [s, SPECIES_PALETTE[i % SPECIES_PALETTE.length]]));
}

/** The colour of a species. One that is not in the list gets the colour of
 *  an animal without a species. */
export function getSpeciesColor(species: string): string {
  return speciesColors.get(species.toLowerCase()) ?? PRIMARY_LIGHT;
}

/** The text colour that reads on it. */
export function getSpeciesTextColor(species: string): string {
  return textOn(getSpeciesColor(species));
}
