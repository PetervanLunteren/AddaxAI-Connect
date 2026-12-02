/**
 * The delivery channels a rule can name, and the copy that goes with them.
 * One place, so the three rule sheets and the integration pages agree.
 *
 * A project channel (EarthRanger, Sensing Clues, WildlifeNL) belongs to the project and
 * is managed on its integration page; the rule sheets open in a locked mode
 * for it and take their header copy from PROJECT_SHEET_COPY. The rule types
 * a channel has an entry for are the rule types its integration page offers.
 */
export type ProjectChannel = 'earthranger' | 'sensingclues' | 'wildlifenl';
export type RuleChannel = 'email' | 'telegram' | ProjectChannel;

const CHANNEL_LABELS: Record<RuleChannel, string> = {
  email: 'Email',
  telegram: 'Telegram',
  earthranger: 'EarthRanger',
  sensingclues: 'Sensing Clues',
  wildlifenl: 'WildlifeNL',
};

export const channelLabel = (channel: string): string =>
  CHANNEL_LABELS[channel as RuleChannel] ?? channel;

export type SheetKind = 'detection' | 'camera' | 'theft';

export interface SheetCopy {
  /** Sheet header. */
  title: string;
  description: string;
  /** The rule row on the integration page that opens the sheet. */
  rowLabel: string;
  rowDescription: string;
}

/** Copy per rule type a project channel supports. */
export const PROJECT_SHEET_COPY: Record<ProjectChannel, Partial<Record<SheetKind, SheetCopy>>> = {
  earthranger: {
    detection: {
      title: 'Detection events for EarthRanger',
      description: 'Each match posts one event with the photo on the ranger map. Rules can be narrowed by site, time of day, or group size, and quieted with a cooldown so one visit gives one event. These rules belong to the project and any admin can change them.',
      rowLabel: 'Detection events',
      rowDescription: 'Post an event when a selected label is detected. Narrow by site, time of day, or group size, and use the cooldown so one visit gives one event.',
    },
    camera: {
      title: 'Camera condition events for EarthRanger',
      description: 'Each camera that needs attention posts one event at its site on the ranger map, once per incident. Rules are checked once a day and re-arm when the camera recovers. These rules belong to the project and any admin can change them.',
      rowLabel: 'Camera condition events',
      rowDescription: 'Post an event at the camera\'s site when its battery drops, its SD card fills up, it goes silent, or it sends rejected files. Once per incident.',
    },
    theft: {
      title: 'Theft watch events for EarthRanger',
      description: 'A person unusually close to a camera, or a camera silent for longer than its own rhythm, posts one event at the site on the ranger map. A new or moved camera first learns its normal pattern for 14 days. This feature is in beta and can raise false alarms. These rules belong to the project and any admin can change them.',
      rowLabel: 'Theft watch events',
      rowDescription: 'Post an event when a person is unusually close to a camera, or a camera stays silent for longer than its own rhythm. Beta, can raise false alarms.',
    },
  },
  sensingclues: {
    detection: {
      title: 'Detection observations for Sensing Clues',
      description: 'Each match posts one observation with the photo in your Cluey group. Rules can be narrowed by site, time of day, or group size, and quieted with a cooldown so one visit gives one observation. These rules belong to the project and any admin can change them.',
      rowLabel: 'Detection observations',
      rowDescription: 'Post an observation when a selected label is detected. Narrow by site, time of day, or group size, and use the cooldown so one visit gives one observation.',
    },
    camera: {
      title: 'Camera condition observations for Sensing Clues',
      description: 'Each camera that needs attention posts one observation at its site in your Cluey group, once per incident. Rules are checked once a day and re-arm when the camera recovers. These rules belong to the project and any admin can change them.',
      rowLabel: 'Camera condition observations',
      rowDescription: 'Post an observation at the camera\'s site when its battery drops, its SD card fills up, it goes silent, or it sends rejected files. Once per incident.',
    },
    theft: {
      title: 'Theft watch observations for Sensing Clues',
      description: 'A person unusually close to a camera, or a camera silent for longer than its own rhythm, posts one observation at the site in your Cluey group. A new or moved camera first learns its normal pattern for 14 days. This feature is in beta and can raise false alarms. These rules belong to the project and any admin can change them.',
      rowLabel: 'Theft watch observations',
      rowDescription: 'Post an observation when a person is unusually close to a camera, or a camera stays silent for longer than its own rhythm. Beta, can raise false alarms.',
    },
  },
  // Detections only. WildlifeNL has no place for camera or theft alerts.
  wildlifenl: {
    detection: {
      title: 'Detections for WildlifeNL',
      description: 'Each match sends one detection to WildlifeNL with the species, the time, the camera\'s location and the confidence, without the photo. Only animals with a scientific name are sent, so people, vehicles and labels for a group of animals never go to WildlifeNL. Rules can be narrowed by site, time of day, or group size, and quieted with a cooldown so one visit gives one detection. These rules belong to the project and any admin can change them.',
      rowLabel: 'Detections',
      rowDescription: 'Send a detection when a selected animal is detected. Only animals with a scientific name can be picked. Narrow by site, time of day, or group size, and use the cooldown so one visit gives one detection.',
    },
  },
};

/** The sheet copy, for a sheet that is only ever opened for a channel that has it. */
export const sheetCopy = (channel: ProjectChannel, kind: SheetKind): SheetCopy => {
  const copy = PROJECT_SHEET_COPY[channel][kind];
  if (!copy) throw new Error(`${channel} has no ${kind} rules`);
  return copy;
};
