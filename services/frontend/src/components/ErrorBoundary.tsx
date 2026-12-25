/**
 * Error Boundary Component
 *
 * Catches React rendering errors and logs them to backend.
 * Displays fallback UI when errors occur: the full-screen card below, or the
 * caller's own fallback (PageErrorBoundary).
 */
import { Component, ErrorInfo, ReactNode } from 'react';
import { t } from 'i18next';
import { logger } from '../utils/logger';

interface Props {
  children: ReactNode;
  /** Shown instead of the full-screen card, with the function that resets. */
  fallback?: (reset: () => void) => ReactNode;
  /** Runs on every reset, before the children render again. */
  onReset?: () => void;
  /** A change resets the boundary, for example the page address. */
  resetKey?: unknown;
}

interface State {
  hasError: boolean;
  error: Error | null;
}

class ErrorBoundary extends Component<Props, State> {
  constructor(props: Props) {
    super(props);
    this.state = {
      hasError: false,
      error: null,
    };
  }

  static getDerivedStateFromError(error: Error): State {
    // Update state so next render shows fallback UI
    return {
      hasError: true,
      error,
    };
  }

  componentDidCatch(error: Error, errorInfo: ErrorInfo): void {
    // Log error to backend
    logger.error('React component error', {
      error_name: error.name,
      error_message: error.message,
      error_stack: error.stack,
      component_stack: errorInfo.componentStack,
      error_boundary: true,
    });
  }

  componentDidUpdate(prevProps: Props): void {
    if (this.state.hasError && prevProps.resetKey !== this.props.resetKey) {
      this.handleReset();
    }
  }

  handleReset = (): void => {
    this.props.onReset?.();
    this.setState({
      hasError: false,
      error: null,
    });
  };

  render(): ReactNode {
    if (this.state.hasError && this.props.fallback) {
      return this.props.fallback(this.handleReset);
    }
    if (this.state.hasError) {
      return (
        <div className="min-h-screen flex items-center justify-center bg-gray-50">
          <div className="max-w-md w-full bg-white shadow-lg rounded-lg p-6">
            <div className="flex items-center justify-center w-12 h-12 mx-auto bg-destructive-subtle rounded-full">
              <svg
                className="w-6 h-6 text-destructive-ink"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"
                />
              </svg>
            </div>
            <h1 className="mt-4 text-xl font-semibold text-center text-gray-900">
              {t('errorBoundary.title', 'Something went wrong')}
            </h1>
            <p className="mt-2 text-sm text-center text-gray-600">
              {t('errorBoundary.text', "An unexpected error occurred. The error has been logged and we'll look into it.")}
            </p>
            {this.state.error && (
              <div className="mt-4 p-3 bg-gray-50 rounded border border-gray-200">
                <p className="text-xs font-mono text-gray-700">
                  {this.state.error.message}
                </p>
              </div>
            )}
            <div className="mt-6 flex gap-3">
              <button
                onClick={this.handleReset}
                className="flex-1 px-4 py-2 bg-primary text-white rounded hover:bg-primary/90 transition-colors"
              >
                {t('common.tryAgain', 'Try again')}
              </button>
              <button
                onClick={() => (window.location.href = '/')}
                className="flex-1 px-4 py-2 bg-gray-200 text-gray-700 rounded hover:bg-gray-300 transition-colors"
              >
                {t('errorBoundary.goHome', 'Go home')}
              </button>
            </div>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}

export default ErrorBoundary;
