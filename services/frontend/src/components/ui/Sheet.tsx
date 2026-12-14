/**
 * Sheet component for side panels
 *
 * Slides in from the right side of the screen.
 * Follows the same API pattern as Dialog.tsx.
 */
import { t } from 'i18next';
import React from 'react';
import { cn } from '../../lib/utils';
import { X } from 'lucide-react';
import { useOverlayLayer } from './useOverlayLayer';

interface SheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  children: React.ReactNode;
}

export const Sheet: React.FC<SheetProps> = ({ open, onOpenChange, children }) => {
  useOverlayLayer(open, () => onOpenChange(false));

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50">
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-black/50 backdrop-blur-sm"
        onClick={() => onOpenChange(false)}
      />
      {/* Content - pointer-events-none lets outside clicks reach the backdrop */}
      <div className="relative z-50 h-full pointer-events-none">{children}</div>
    </div>
  );
};

export const SheetContent = React.forwardRef<
  HTMLDivElement,
  React.HTMLAttributes<HTMLDivElement> & { onClose?: () => void }
>(({ className, children, onClose, ...props }, ref) => (
  <div
    ref={ref}
    className={cn(
      // Top padding keeps the sheet header out from under the iOS
      // status-bar strip when installed as an app (env() is 0 elsewhere).
      // max-w-xl fits the five tabs of the camera panel on one row.
      'fixed top-0 right-0 h-full w-[calc(100vw-1rem)] sm:w-full max-w-xl bg-background border-l shadow-lg overflow-y-auto pointer-events-auto pt-[env(safe-area-inset-top)]',
      'animate-slide-in-from-right',
      className
    )}
    {...props}
  >
    {onClose && (
      <button
        onClick={onClose}
        className="absolute right-4 top-4 rounded-sm opacity-70 ring-offset-background transition-opacity hover:opacity-100 focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2"
      >
        <X className="h-4 w-4" />
        <span className="sr-only">{t('common.close', 'Close')}</span>
      </button>
    )}
    {children}
  </div>
));
SheetContent.displayName = 'SheetContent'; // eslint-disable-line i18next/no-literal-string

export const SheetHeader = React.forwardRef<
  HTMLDivElement,
  React.HTMLAttributes<HTMLDivElement>
>(({ className, ...props }, ref) => (
  <div
    ref={ref}
    className={cn('flex flex-col space-y-1.5 p-6 border-b', className)}
    {...props}
  />
));
SheetHeader.displayName = 'SheetHeader'; // eslint-disable-line i18next/no-literal-string

export const SheetTitle = React.forwardRef<
  HTMLHeadingElement,
  React.HTMLAttributes<HTMLHeadingElement>
>(({ className, ...props }, ref) => (
  <h2
    ref={ref}
    className={cn('text-lg font-semibold leading-none tracking-tight', className)}
    {...props}
  />
));
SheetTitle.displayName = 'SheetTitle'; // eslint-disable-line i18next/no-literal-string

export const SheetDescription = React.forwardRef<
  HTMLParagraphElement,
  React.HTMLAttributes<HTMLParagraphElement>
>(({ className, ...props }, ref) => (
  <p
    ref={ref}
    className={cn('text-sm text-muted-foreground', className)}
    {...props}
  />
));
SheetDescription.displayName = 'SheetDescription'; // eslint-disable-line i18next/no-literal-string

export const SheetBody = React.forwardRef<
  HTMLDivElement,
  React.HTMLAttributes<HTMLDivElement>
>(({ className, ...props }, ref) => (
  <div
    ref={ref}
    className={cn('p-6', className)}
    {...props}
  />
));
SheetBody.displayName = 'SheetBody'; // eslint-disable-line i18next/no-literal-string

export const SheetFooter = React.forwardRef<
  HTMLDivElement,
  React.HTMLAttributes<HTMLDivElement>
>(({ className, ...props }, ref) => (
  <div
    ref={ref}
    className={cn('flex flex-wrap justify-end gap-2 p-6 border-t', className)}
    {...props}
  />
));
SheetFooter.displayName = 'SheetFooter'; // eslint-disable-line i18next/no-literal-string
