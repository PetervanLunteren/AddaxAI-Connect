/**
 * Searchable timezone selector using react-select.
 *
 * Each option reads as "🇰🇪 Kenya, Nairobi (UTC+03:00)". Country names are
 * localized via Intl.DisplayNames so a Dutch browser shows "Kenia", a
 * German browser shows "Kenia", etc. Flags are computed at render time
 * from the ISO alpha-2 code via regional indicator symbols.
 *
 * Search matches country, city, and IANA name. The fixed UTC offset
 * options (Etc/GMT*) live in their own group at the top; every other
 * zone lives in a single flat, alphabetically sorted group.
 */
import React, { useMemo } from 'react';
import { t } from 'i18next';
import Select, { SingleValue, GroupBase, FilterOptionOption } from 'react-select';
import { searchSelectComponents, searchSelectStyles, selectNoOptions } from './searchSelectTheme';
import { TIMEZONE_COUNTRY, IANA_ALIAS } from '../../geodata/timezone-countries';
import { formatLocale } from '../../utils/locale';

interface TimezoneOption {
  label: string;
  value: string;
  country: string;
  city: string;
  iana: string;
}

interface TimezoneGroup {
  label: string;
  options: TimezoneOption[];
}

interface TimezoneSelectProps {
  value: string;
  onChange: (timezone: string) => void;
  disabled?: boolean;
  className?: string;
}

// Module-scoped instances so they are built once per page load, not per option.
const regionNames = new Intl.DisplayNames(formatLocale(), { type: 'region' });
const collator = new Intl.Collator(formatLocale(), { sensitivity: 'base' });

/** Convert an ISO 3166-1 alpha-2 code like "KE" to its flag emoji 🇰🇪. */
function countryFlag(code: string): string {
  // Regional Indicator Symbol Letter A is U+1F1E6, 'A' is U+0041.
  return code
    .toUpperCase()
    .replace(/./g, (c) => String.fromCodePoint(0x1f1e6 + c.charCodeAt(0) - 0x41));
}

/**
 * Resolve a timezone name to its preferred display name. Browsers surface
 * both deprecated aliases (Asia/Saigon, Europe/Kiev, America/Louisville)
 * and canonical names (Asia/Ho_Chi_Minh, Europe/Kyiv,
 * America/Kentucky/Louisville) from Intl.supportedValuesOf. We prefer
 * whichever name has a direct entry in TIMEZONE_COUNTRY; only fall back
 * to the IANA backward map when neither the input nor its canonical is
 * a real country-bound zone. This preserves Europe/Amsterdam as NL even
 * though IANA's backward file calls it an alias for Europe/Brussels.
 */
function resolveTimezone(tz: string): string {
  if (TIMEZONE_COUNTRY[tz]) return tz;
  return IANA_ALIAS[tz] ?? tz;
}

/** Current UTC offset for a zone, formatted as UTC+03:00 / UTC-08:00 / UTC+05:30. */
function formatOffset(tz: string): string {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: tz,
    timeZoneName: 'longOffset',
  }).formatToParts(new Date());
  const raw = parts.find((p) => p.type === 'timeZoneName')?.value ?? '';
  // Intl emits "GMT+03:00" / "GMT-08:00" / "GMT" (for UTC itself).
  if (raw === 'GMT') return 'UTC+00:00'; // eslint-disable-line i18next/no-literal-string
  return raw.replace('GMT', 'UTC'); // eslint-disable-line i18next/no-literal-string
}

function buildFixedOffsetGroup(): TimezoneGroup {
  // Fixed UTC offsets without DST, using Etc/GMT± IANA names.
  // Note: IANA convention inverts the sign (Etc/GMT-4 = UTC+4).
  const offsets: TimezoneOption[] = [];
  for (let i = -12; i <= 14; i++) {
    const label = t('timezone.fixed', '{{offset}} (fixed, no daylight saving)', {
      offset: i === 0 ? 'UTC' : `UTC${i > 0 ? '+' : ''}${i}`,
    });
    const value = i === 0 ? 'UTC' : `Etc/GMT${i > 0 ? '-' : '+'}${Math.abs(i)}`; // eslint-disable-line i18next/no-literal-string
    offsets.push({ label, value, country: '', city: label, iana: value });
  }
  return { label: t('timezone.fixedGroup', 'Fixed offset'), options: offsets };
}

function buildTimezoneOptions(): TimezoneGroup[] {
  const options: TimezoneOption[] = [];
  const seen = new Set<string>();

  for (const rawTz of Intl.supportedValuesOf('timeZone')) {
    // Etc/* zones, the bare 'UTC' string, and any aliases that resolve
    // to a fixed offset are handled in the fixed-offset group above.
    if (rawTz === 'UTC' || rawTz.startsWith('Etc/')) continue; // eslint-disable-line i18next/no-literal-string

    // Resolve legacy aliases through the static IANA backward map. The
    // resolver prefers whichever form has a direct entry in
    // TIMEZONE_COUNTRY, so canonical zones like Europe/Amsterdam keep
    // their NL country even though IANA's backward file calls them an
    // alias for Europe/Brussels.
    const tz = resolveTimezone(rawTz);
    if (tz === 'UTC' || tz.startsWith('Etc/')) continue; // eslint-disable-line i18next/no-literal-string
    if (seen.has(tz)) continue;
    seen.add(tz);

    const city = tz.split('/').pop()!.replace(/_/g, ' ');
    const isoCode = TIMEZONE_COUNTRY[tz];
    const countryName = isoCode ? regionNames.of(isoCode) ?? '' : '';
    const flag = isoCode ? countryFlag(isoCode) : '';
    const offset = formatOffset(tz);

    const label = countryName
      ? `${flag} ${countryName}, ${city} (${offset})`
      : `${city} (${offset})`;

    options.push({ label, value: tz, country: countryName, city, iana: tz });
  }

  // Flat sort: by localized country name, then city, then IANA as tiebreaker.
  options.sort((a, b) => {
    const byCountry = collator.compare(a.country, b.country);
    if (byCountry !== 0) return byCountry;
    const byCity = collator.compare(a.city, b.city);
    if (byCity !== 0) return byCity;
    return collator.compare(a.iana, b.iana);
  });

  return [buildFixedOffsetGroup(), { label: t('timezone.locationsGroup', 'Locations'), options }];
}

const customStyles = searchSelectStyles<TimezoneOption>();

export const TimezoneSelect: React.FC<TimezoneSelectProps> = ({
  value,
  onChange,
  disabled = false,
  className = '',
}) => {
  const groupedOptions = useMemo(() => buildTimezoneOptions(), []);

  // Find the current value in the grouped options. Resolve legacy aliases
  // first so a saved value like Asia/Saigon still matches its preferred
  // entry (Asia/Ho_Chi_Minh).
  const selectedOption = useMemo(() => {
    if (!value) return null;
    const resolved = resolveTimezone(value);
    for (const group of groupedOptions) {
      const found = group.options.find((opt) => opt.value === resolved);
      if (found) return found;
    }
    return null;
  }, [groupedOptions, value]);

  const handleChange = (option: SingleValue<TimezoneOption>) => {
    if (option) onChange(option.value);
  };

  // Match on country, city, and IANA name. Skipping offset matching keeps
  // "+3" or "UTC+03" from returning dozens of unrelated zones at a glance.
  // Fixed-offset entries have no country or IANA city, so fall back to the
  // full label for those.
  const filterOption = (option: FilterOptionOption<TimezoneOption>, inputValue: string) => {
    if (!inputValue) return true;
    const search = inputValue.toLowerCase();
    const data = option.data;
    return (
      data.country.toLowerCase().includes(search) ||
      data.city.toLowerCase().includes(search) ||
      data.iana.toLowerCase().includes(search) ||
      data.label.toLowerCase().includes(search)
    );
  };

  return (
    <Select<TimezoneOption, false, GroupBase<TimezoneOption>>
      options={groupedOptions}
      value={selectedOption}
      onChange={handleChange}
      placeholder={t('timezone.search', 'Search timezone...')}
      noOptionsMessage={selectNoOptions}
      styles={customStyles}
      components={searchSelectComponents}
      className={className}
      classNamePrefix="react-select"
      isSearchable
      isDisabled={disabled}
      filterOption={filterOption}
    />
  );
};
