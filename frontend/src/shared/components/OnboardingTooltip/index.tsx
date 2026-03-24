/**
 * OnboardingTooltip — first-time user guidance system.
 *
 * Shows a sequence of tooltips highlighting key UI areas on first visit.
 * Dismissed state is persisted in localStorage so tooltips only appear once.
 *
 * Req 25.10
 */

import {
  createContext,
  useContext,
  useState,
  useCallback,
  type ReactNode,
  type ReactElement,
} from 'react';
import {
  Tooltip,
  Button,
  Typography,
  Box,
  IconButton,
} from '@mui/material';
import CloseIcon from '@mui/icons-material/Close';

const STORAGE_KEY = 'bioprosense_onboarding_dismissed';

// ---------------------------------------------------------------------------
// Onboarding steps
// ---------------------------------------------------------------------------

export interface OnboardingStep {
  /** Unique step identifier */
  id: string;
  /** Tooltip title */
  title: string;
  /** Tooltip description */
  description: string;
}

const DEFAULT_STEPS: OnboardingStep[] = [
  {
    id: 'sidebar-nav',
    title: 'Module Navigation',
    description:
      'Use the sidebar to navigate between pages. Module 1 is active — Modules 2–9 are coming soon.',
  },
  {
    id: 'synthetic-data',
    title: 'Generate Test Data',
    description:
      'Create realistic synthetic batch data for testing. Configure scenarios, set a seed for reproducibility, and generate up to 100 batches at once.',
  },
  {
    id: 'batch-list',
    title: 'Browse Batches',
    description:
      'View, filter, and compare batch records. Select 2–5 batches for side-by-side comparison.',
  },
  {
    id: 'realtime-monitor',
    title: 'Real-Time Monitoring',
    description:
      'Watch live sensor data from active bioreactors with charts updating at 1 Hz.',
  },
  {
    id: 'help-menu',
    title: 'Need Help?',
    description:
      'Click the help icon in the header for keyboard shortcuts, page-specific guidance, and documentation links.',
  },
];

// ---------------------------------------------------------------------------
// Context
// ---------------------------------------------------------------------------

interface OnboardingContextValue {
  /** Whether onboarding is currently active */
  isActive: boolean;
  /** Current step index */
  currentStep: number;
  /** The current step definition, or null if done */
  step: OnboardingStep | null;
  /** Advance to the next step */
  next: () => void;
  /** Dismiss all onboarding */
  dismiss: () => void;
  /** Restart onboarding */
  restart: () => void;
}

const OnboardingContext = createContext<OnboardingContextValue | null>(null);

export function useOnboarding(): OnboardingContextValue {
  const ctx = useContext(OnboardingContext);
  if (!ctx) {
    throw new Error('useOnboarding must be used within an OnboardingProvider');
  }
  return ctx;
}

// ---------------------------------------------------------------------------
// Provider
// ---------------------------------------------------------------------------

interface OnboardingProviderProps {
  children: ReactNode;
  steps?: OnboardingStep[];
}

export function OnboardingProvider({
  children,
  steps = DEFAULT_STEPS,
}: OnboardingProviderProps) {
  const [dismissed, setDismissed] = useState(() => {
    try {
      return localStorage.getItem(STORAGE_KEY) === 'true';
    } catch {
      return false;
    }
  });
  const [currentStep, setCurrentStep] = useState(0);

  const isActive = !dismissed && currentStep < steps.length;
  const step = isActive ? steps[currentStep] : null;

  const next = useCallback(() => {
    setCurrentStep((prev) => {
      const nextIdx = prev + 1;
      if (nextIdx >= steps.length) {
        setDismissed(true);
        try {
          localStorage.setItem(STORAGE_KEY, 'true');
        } catch { /* ignore */ }
      }
      return nextIdx;
    });
  }, [steps.length]);

  const dismiss = useCallback(() => {
    setDismissed(true);
    try {
      localStorage.setItem(STORAGE_KEY, 'true');
    } catch { /* ignore */ }
  }, []);

  const restart = useCallback(() => {
    setDismissed(false);
    setCurrentStep(0);
    try {
      localStorage.removeItem(STORAGE_KEY);
    } catch { /* ignore */ }
  }, []);

  return (
    <OnboardingContext.Provider
      value={{ isActive, currentStep, step, next, dismiss, restart }}
    >
      {children}
    </OnboardingContext.Provider>
  );
}

// ---------------------------------------------------------------------------
// OnboardingTooltip — wraps a target element with a guided tooltip
// ---------------------------------------------------------------------------

interface OnboardingTooltipProps {
  /** Step ID this tooltip corresponds to */
  stepId: string;
  /** The element to wrap */
  children: ReactElement;
}

export function OnboardingTooltip({ stepId, children }: OnboardingTooltipProps) {
  const { isActive, step, next, dismiss, currentStep } = useOnboarding();

  const isCurrentStep = isActive && step?.id === stepId;

  if (!isCurrentStep) return children;

  return (
    <Tooltip
      open
      arrow
      placement="bottom"
      title={
        <Box sx={{ p: 0.5, maxWidth: 280 }}>
          <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <Typography variant="subtitle2">{step.title}</Typography>
            <IconButton size="small" onClick={dismiss} sx={{ color: 'inherit', ml: 1 }}>
              <CloseIcon fontSize="small" />
            </IconButton>
          </Box>
          <Typography variant="body2" sx={{ mt: 0.5, mb: 1 }}>
            {step.description}
          </Typography>
          <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <Typography variant="caption" color="inherit">
              {currentStep + 1} of 5
            </Typography>
            <Button size="small" variant="outlined" color="inherit" onClick={next}>
              {currentStep < 4 ? 'Next' : 'Done'}
            </Button>
          </Box>
        </Box>
      }
    >
      {children}
    </Tooltip>
  );
}
