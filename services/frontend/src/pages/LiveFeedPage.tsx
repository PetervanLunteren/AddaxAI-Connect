/**
 * Live feed page
 *
 * Shows the most recent items flowing into the project, newest first, and
 * refreshes on its own while the tab is focused. Successful images show how far
 * they are through the pipeline. Rejected files (for example an image sent at
 * setup before the GPS fix) show why they were refused, even though they never
 * enter the database. The newest item sits in a large focus area with its
 * metadata beside it; the filmstrip below swaps another item into focus.
 */
import React, { useEffect, useState } from 'react';
import { t } from 'i18next';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, Shield, ShieldOff } from 'lucide-react';
import { useProject } from '../contexts/ProjectContext';
import { liveFeedApi, type LiveFeedItem } from '../api/liveFeed';
import { AuthenticatedImage } from '../components/AuthenticatedImage';
import { Button } from '../components/ui/Button';
import { rejectionReasonLabel as reasonLabel } from '../utils/rejectionReason';
import { ALERT_COLOR } from '../components/map/marker-style';
import { cameraLabel } from '../components/deployments/format';
import { formatDateTime, formatRelative } from '../utils/datetime';

// Status colours follow the repo convention: teal done, light teal in flight,
// the shared alert red for failure or rejection.
const COLOR_DONE = '#0f6064';
const COLOR_IN_FLIGHT = '#71b7ba';
const COLOR_BAD = ALERT_COLOR;

function statusLabel(status: string | null | undefined): string {
  switch (status) {
    case 'pending': return t('liveFeed.status.pending', 'Pending');
    case 'processing': return t('liveFeed.status.processing', 'Processing');
    case 'detected': return t('liveFeed.status.detected', 'Detected');
    case 'classifying': return t('liveFeed.status.classifying', 'Classifying');
    case 'classified': return t('liveFeed.status.done', 'Done');
    case 'failed': return t('liveFeed.status.failed', 'Failed');
    default: return status ?? t('common.unknown', 'Unknown');
  }
}

function statusColor(status: string | null | undefined): string {
  if (status === 'classified') return COLOR_DONE;
  if (status === 'failed') return COLOR_BAD;
  return COLOR_IN_FLIGHT;
}

function relativeTime(iso: string): string {
  // A browser clock that runs behind the server puts a new item in the
  // future. That reads as "now", not as a date.
  return formatRelative(Math.min(Date.now(), new Date(iso).getTime()));
}

function itemKey(item: LiveFeedItem): string {
  return item.kind === 'image' ? `image-${item.uuid}` : `rejection-${item.rejection_id}`;
}

// Why the picture is unreadable, said on the picture itself. A rejected file
// never reaches the AI at all, so it gets a different sentence from an image
// that is simply still in the queue.
function blurReason(item: LiveFeedItem): string {
  return item.kind === 'rejection'
    ? t('liveFeed.blur.rejected', 'Rejected files never go through the AI, so they stay blurred.')
    : t('liveFeed.blur.pending', 'Blurred until the AI has found the people and vehicles. This clears on its own.');
}

// One tile, used both as the large hero (focus) and the smaller filmstrip
// thumbnails. Shows just the pixels with a status/reason badge and a relative
// time. The hero is static (its metadata sits beside it); thumbnails are
// buttons that swap an item into focus.
const FeedTile: React.FC<{
  item: LiveFeedItem;
  variant: 'hero' | 'thumb';
  selected?: boolean;
  onClick?: () => void;
  // Corner control, only the hero passes one. Kept out of the badge corners.
  topRight?: React.ReactNode;
  unblurred?: boolean;
}> = ({ item, variant, selected, onClick, topRight, unblurred }) => {
  const isRejection = item.kind === 'rejection';
  const hero = variant === 'hero';
  const badgeColor = isRejection ? COLOR_BAD : statusColor(item.status);
  const badgeText = isRejection ? reasonLabel(item.reason) : statusLabel(item.status);
  // Hero shows the full image so it stays sharp when enlarged; thumbnails use
  // the small thumbnail. Rejected files only have their on-disk image.
  // Both image URLs come from the API, which busts the browser cache for a
  // photo replaced by the privacy placeholder.
  const baseSrc = isRejection
    ? item.image_url
    : hero
      ? item.full_image_url
      : item.thumbnail_url;
  const src = baseSrc && unblurred
    ? `${baseSrc}${baseSrc.includes('?') ? '&' : '?'}unblurred=true` // eslint-disable-line i18next/no-literal-string
    : baseSrc;

  const fallback = (
    <div className="flex h-full w-full items-center justify-center text-muted-foreground">
      <AlertTriangle className={hero ? 'h-10 w-10' : 'h-5 w-5'} />
    </div>
  );

  const base =
    // Full width below lg so the focus box is never a narrow strip on
    // phones and tablets, hugging the image only on desktop.
    // lg:min-w keeps the box from collapsing around the fallback (a missing
    // or still-loading image has no width of its own), which squashed the
    // badge and caption into a sliver.
    (hero ? 'flex h-[60vh] w-full items-center justify-center lg:w-fit lg:min-w-[24rem]' : 'h-24 w-32 shrink-0') + // eslint-disable-line i18next/no-literal-string
    ' relative overflow-hidden rounded-lg bg-muted' + // eslint-disable-line i18next/no-literal-string
    (selected ? ' ring-2 ring-primary' : ''); // eslint-disable-line i18next/no-literal-string

  const inner = (
    <>
      {src ? (
        <AuthenticatedImage
          src={src}
          alt=""
          className={hero ? 'h-full w-auto max-w-full object-contain' : 'h-24 w-32 object-cover'}
          fallback={fallback}
        />
      ) : (
        fallback
      )}
      <span
        className={
          'absolute top-2 left-2 rounded-full font-semibold ' +
          (hero ? 'px-3 py-1 text-sm' : 'px-2 py-0.5 text-[10px]')
        }
        style={{ backgroundColor: badgeColor, color: 'white' }}
      >
        {badgeText}
      </span>
      <span
        className={
          'absolute bottom-2 right-2 rounded-full bg-black/60 text-white ' +
          (hero ? 'px-2.5 py-1 text-xs' : 'px-1.5 py-0.5 text-[10px]')
        }
      >
        {relativeTime(item.timestamp)}
      </span>
      {/* Hero only, so a control never ends up nested inside the thumbnail
          button. A dark pill keeps the icon readable over any frame. */}
      {hero && topRight && (
        <span className="absolute top-2 right-2 rounded-full bg-black/60">{topRight}</span>
      )}
      {/* Focus image only. A filmstrip tile is too small to read a sentence,
          and its badge already says Pending or why it was rejected. */}
      {hero && item.fully_blurred && !unblurred && (
        <span className="pointer-events-none absolute inset-0 flex items-center justify-center p-4">
          <span className="max-w-sm rounded-lg bg-black/70 px-4 py-2 text-center text-sm text-white">
            {blurReason(item)}
          </span>
        </span>
      )}
    </>
  );

  if (onClick) {
    return (
      <button
        onClick={onClick}
        className={base + ' ring-offset-background transition hover:opacity-95 focus:outline-none focus:ring-2 focus:ring-ring'}
      >
        {inner}
      </button>
    );
  }
  return <div className={base}>{inner}</div>;
};

// Metadata of the focused item, shown beside the focus area.
const FocusMeta: React.FC<{ item: LiveFeedItem }> = ({ item }) => (
  <div className="w-full rounded-lg border p-4 lg:w-80 lg:shrink-0">
    <dl className="grid grid-cols-3 gap-x-3 gap-y-2 text-sm">
      <dt className="text-muted-foreground">{t('liveFeed.field.camera', 'Camera')}</dt>
      <dd className="col-span-2 break-all">{cameraLabel(item.device_id)}</dd>
      <dt className="text-muted-foreground">{t('liveFeed.field.file', 'File')}</dt>
      <dd className="col-span-2 break-all">{item.filename}</dd>
      {item.captured_at && (
        <>
          <dt className="text-muted-foreground">{t('liveFeed.field.captured', 'Captured')}</dt>
          <dd className="col-span-2">{formatDateTime(item.captured_at)}</dd>
        </>
      )}
      <dt className="text-muted-foreground">{t('liveFeed.field.arrived', 'Arrived')}</dt>
      <dd className="col-span-2">{relativeTime(item.timestamp)}</dd>
      {item.kind === 'rejection' && (
        <>
          <dt className="text-muted-foreground">{t('liveFeed.field.reason', 'Reason')}</dt>
          <dd className="col-span-2">{reasonLabel(item.reason)}</dd>
          {item.details && (
            <>
              <dt className="text-muted-foreground">{t('liveFeed.field.detail', 'Detail')}</dt>
              <dd className="col-span-2">{item.details}</dd>
            </>
          )}
        </>
      )}
    </dl>
  </div>
);

export const LiveFeedPage: React.FC = () => {
  const { t } = useTranslation();
  const { selectedProject, isProjectAdmin } = useProject();
  const projectId = selectedProject?.id;

  // Which item sits in the focus area. Null means follow the newest; clicking a
  // filmstrip tile pins that one into focus instead.
  const [selectedKey, setSelectedKey] = useState<string | null>(null);

  // Admin-only reveal for identification cases. Nothing here has been through
  // the detector, so the server blurs the whole frame; this asks for the
  // original. It resets whenever another item takes focus, revealing is a
  // conscious per-image act.
  const [showUnblurred, setShowUnblurred] = useState(false);
  const projectBlurs = Boolean(selectedProject?.blur_people || selectedProject?.blur_vehicles);
  const canReveal = isProjectAdmin && projectBlurs;

  const { data: items, isLoading } = useQuery({
    queryKey: ['live-feed', projectId],
    queryFn: () => liveFeedApi.get(projectId!, 20),
    enabled: projectId !== undefined,
    // Poll every 3s, but only while the tab is focused. react-query pauses the
    // interval in the background (refetchIntervalInBackground is off by
    // default), so it costs nothing when nobody is looking. That is why a fast
    // tick is fine here.
    refetchInterval: 3000,
  });

  // Focus shows the pinned item, or the newest when nothing is pinned (or the
  // pinned one has aged out of the list).
  const heroItem = items?.find((i) => itemKey(i) === selectedKey) ?? items?.[0];
  const heroKey = heroItem ? itemKey(heroItem) : null;

  useEffect(() => {
    setShowUnblurred(false);
  }, [heroKey]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold mb-1">{t('liveFeed.title', 'Live feed')}</h1>
        <p className="text-sm text-muted-foreground max-w-3xl">
          {t('liveFeed.description', 'The most recent images for this project, newest first.')}
        </p>
      </div>

      {isLoading ? (
        <div className="flex items-center justify-center py-12 text-muted-foreground">
          {t('common.loadingDots', 'Loading...')}
        </div>
      ) : !items || items.length === 0 || !heroItem ? (
        <div className="flex items-center justify-center py-12 text-muted-foreground">
          {t('liveFeed.empty', 'Nothing has come in yet.')}
        </div>
      ) : (
        <div className="space-y-4">
          {/* Focus area with its metadata beside it, centered on screen */}
          <div className="flex flex-col items-center gap-4 lg:flex-row lg:items-start lg:justify-center">
            <FeedTile
              item={heroItem}
              variant="hero"
              unblurred={showUnblurred}
              topRight={
                canReveal ? (
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={() => setShowUnblurred(!showUnblurred)}
                    title={showUnblurred ? t('imageDetail.toolbar.restoreBlur', 'Restore privacy blur') : t('imageDetail.toolbar.removeBlur', 'Show without privacy blur')}
                  >
                    {showUnblurred ? (
                      <ShieldOff className="h-5 w-5 text-red-500" />
                    ) : (
                      <Shield className="h-5 w-5 text-white" />
                    )}
                  </Button>
                ) : undefined
              }
            />
            <FocusMeta item={heroItem} />
          </div>

          {/* Filmstrip: click swaps the image into the focus area */}
          {items.length > 1 && (
            <div className="flex gap-2 overflow-x-auto pb-2">
              {items.map((item) => (
                <FeedTile
                  key={itemKey(item)}
                  item={item}
                  variant="thumb"
                  selected={itemKey(item) === heroKey}
                  onClick={() => setSelectedKey(itemKey(item))}
                />
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
