/**
 * The wide AddaxAI Connect logo, in the variant that reads on the look in
 * use. The files come from the brand folder as they are.
 */
import React from 'react';
import { isDark } from '../theme';

export const Logo: React.FC<{ className: string }> = ({ className }) => (
  <img
    src={isDark() ? '/logo-wide-on-dark.svg' : '/logo-wide.svg'}
    alt="AddaxAI Connect"
    className={className}
  />
);
