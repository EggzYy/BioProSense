import { render, screen } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { LoadingSpinner } from './index';

describe('LoadingSpinner', () => {
  // --- Existing behaviour (backward compatibility) ---

  it('renders a spinner with default aria label', () => {
    render(<LoadingSpinner />);
    expect(screen.getByRole('status')).toHaveAttribute('aria-label', 'Loading');
  });

  it('displays a message when provided', () => {
    render(<LoadingSpinner message="Generating batch…" />);
    expect(screen.getByText('Generating batch…')).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveAttribute('aria-label', 'Generating batch…');
  });

  it('renders without message when none provided', () => {
    const { container } = render(<LoadingSpinner />);
    expect(container.querySelectorAll('.MuiTypography-root')).toHaveLength(0);
  });

  it('defaults to spinner variant with CircularProgress', () => {
    const { container } = render(<LoadingSpinner />);
    expect(container.querySelector('.MuiCircularProgress-root')).toBeInTheDocument();
    expect(container.querySelector('.MuiLinearProgress-root')).not.toBeInTheDocument();
  });

  // --- Progress bar variant ---

  it('renders LinearProgress when variant is "progress"', () => {
    const { container } = render(<LoadingSpinner variant="progress" />);
    expect(container.querySelector('.MuiLinearProgress-root')).toBeInTheDocument();
    expect(container.querySelector('.MuiCircularProgress-root')).not.toBeInTheDocument();
  });

  it('renders indeterminate LinearProgress when no progress value given', () => {
    const { container } = render(<LoadingSpinner variant="progress" />);
    const bar = container.querySelector('.MuiLinearProgress-root');
    expect(bar).toHaveClass('MuiLinearProgress-indeterminate');
  });

  it('renders determinate LinearProgress with percentage label when progress is provided', () => {
    const { container } = render(<LoadingSpinner variant="progress" progress={42} />);
    const bar = container.querySelector('.MuiLinearProgress-root');
    expect(bar).toHaveClass('MuiLinearProgress-determinate');
    expect(screen.getByText('42%')).toBeInTheDocument();
  });

  it('rounds the percentage label to the nearest integer', () => {
    render(<LoadingSpinner variant="progress" progress={66.7} />);
    expect(screen.getByText('67%')).toBeInTheDocument();
  });

  it('shows both percentage and message for progress variant', () => {
    render(<LoadingSpinner variant="progress" progress={50} message="Generating 10 batches…" />);
    expect(screen.getByText('50%')).toBeInTheDocument();
    expect(screen.getByText('Generating 10 batches…')).toBeInTheDocument();
  });

  it('does not show percentage label when progress is not provided for progress variant', () => {
    const { container } = render(<LoadingSpinner variant="progress" />);
    // Only the LinearProgress bar, no percentage text
    const texts = container.querySelectorAll('.MuiTypography-root');
    expect(texts).toHaveLength(0);
  });
});
