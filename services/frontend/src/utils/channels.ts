/**
 * The delivery channels a rule can name, and the copy that goes with them.
 * One place, so the three rule sheets and the integration pages agree.
 *
 * A project channel (EarthRanger, Sensing Clues, WildlifeNL) belongs to the project and
 * is managed on its integration page; the rule sheets open in a locked mode
 * for it and take their header copy from PROJECT_SHEET_COPY. The rule types
 * a channel has an entry for are the rule types its integration page offers.
 */
import { t } from 'i18next';

export type ProjectChannel = 'earthranger' | 'sensingclues' | 'wildlifenl';
export type RuleChannel = 'email' | 'telegram' | ProjectChannel;

const CHANNEL_LABELS: Record<RuleChannel, string> = {
  email: t('common.email', 'Email'),
  telegram: 'Telegram', // eslint-disable-line no-restricted-syntax
  earthranger: 'EarthRanger',
  sensingclues: 'Sensing Clues', // eslint-disable-line no-restricted-syntax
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
      title: t('rules.earthranger.detectionTitle', 'Detection events for EarthRanger'),
      description: t('rules.earthranger.detectionDescription', 'Each match posts one event with the photo on the ranger map. These rules belong to the project and any admin can change them.'),
      rowLabel: t('rules.earthranger.detectionRowLabel', 'Detection events'),
      rowDescription: t('rules.earthranger.detectionRowDescription', 'Post an event when a selected label is detected.'),
    },
    camera: {
      title: t('rules.earthranger.cameraTitle', 'Camera condition events for EarthRanger'),
      description: t('rules.earthranger.cameraDescription', 'Each camera that needs attention posts one event at its site on the ranger map, once per incident. Rules are checked once a day and re-arm when the camera recovers. These rules belong to the project and any admin can change them.'),
      rowLabel: t('rules.earthranger.cameraRowLabel', 'Camera condition events'),
      rowDescription: t('rules.earthranger.cameraRowDescription', 'Post an event at the camera\'s site when its battery drops, its SD card fills up, it goes silent, or it sends rejected files. Once per incident.'),
    },
    theft: {
      title: t('rules.earthranger.theftTitle', 'Theft watch events for EarthRanger'),
      description: t('rules.earthranger.theftDescription', 'A person unusually close to a camera, or a camera silent for longer than its own rhythm, posts one event at the site on the ranger map. A new or moved camera first learns its normal pattern for 14 days. This feature is in beta and can raise false alarms. These rules belong to the project and any admin can change them.'),
      rowLabel: t('rules.earthranger.theftRowLabel', 'Theft watch events'),
      rowDescription: t('rules.earthranger.theftRowDescription', 'Post an event when a person is unusually close to a camera, or a camera stays silent for longer than its own rhythm. Beta, can raise false alarms.'),
    },
  },
  sensingclues: {
    detection: {
      title: t('rules.sensingclues.detectionTitle', 'Detection observations for Sensing Clues'),
      description: t('rules.sensingclues.detectionDescription', 'Each match posts one observation with the photo in your Cluey group. These rules belong to the project and any admin can change them.'),
      rowLabel: t('rules.sensingclues.detectionRowLabel', 'Detection observations'),
      rowDescription: t('rules.sensingclues.detectionRowDescription', 'Post an observation when a selected label is detected.'),
    },
    camera: {
      title: t('rules.sensingclues.cameraTitle', 'Camera condition observations for Sensing Clues'),
      description: t('rules.sensingclues.cameraDescription', 'Each camera that needs attention posts one observation at its site in your Cluey group, once per incident. Rules are checked once a day and re-arm when the camera recovers. These rules belong to the project and any admin can change them.'),
      rowLabel: t('rules.sensingclues.cameraRowLabel', 'Camera condition observations'),
      rowDescription: t('rules.sensingclues.cameraRowDescription', 'Post an observation at the camera\'s site when its battery drops, its SD card fills up, it goes silent, or it sends rejected files. Once per incident.'),
    },
    theft: {
      title: t('rules.sensingclues.theftTitle', 'Theft watch observations for Sensing Clues'),
      description: t('rules.sensingclues.theftDescription', 'A person unusually close to a camera, or a camera silent for longer than its own rhythm, posts one observation at the site in your Cluey group. A new or moved camera first learns its normal pattern for 14 days. This feature is in beta and can raise false alarms. These rules belong to the project and any admin can change them.'),
      rowLabel: t('rules.sensingclues.theftRowLabel', 'Theft watch observations'),
      rowDescription: t('rules.sensingclues.theftRowDescription', 'Post an observation when a person is unusually close to a camera, or a camera stays silent for longer than its own rhythm. Beta, can raise false alarms.'),
    },
  },
  // Detections only. WildlifeNL has no place for camera or theft alerts.
  wildlifenl: {
    detection: {
      title: t('rules.wildlifenl.detectionTitle', 'Detections for WildlifeNL'),
      description: t('rules.wildlifenl.detectionDescription', 'Each match sends one detection to WildlifeNL with the species, the time, the camera\'s location and the confidence, without the photo. A rule names the species to send, from the ones WildlifeNL knows, so people, vehicles and other animals never go to WildlifeNL. These rules belong to the project and any admin can change them.'),
      rowLabel: t('rules.wildlifenl.detectionRowLabel', 'Detections'),
      rowDescription: t('rules.wildlifenl.detectionRowDescription', 'Send a detection when a selected species is detected. Only species WildlifeNL knows can be picked.'),
    },
  },
};

/** The sheet copy, for a sheet that is only ever opened for a channel that has it. */
export const sheetCopy = (channel: ProjectChannel, kind: SheetKind): SheetCopy => {
  const copy = PROJECT_SHEET_COPY[channel][kind];
  if (!copy) throw new Error(`${channel} has no ${kind} rules`); // eslint-disable-line i18next/no-literal-string
  return copy;
};
