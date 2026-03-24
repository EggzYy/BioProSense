import { describe, it, expect } from 'vitest';
import theme from './theme';

describe('theme', () => {
  it('defines primary and secondary palette colors', () => {
    expect(theme.palette.primary.main).toBe('#00695c');
    expect(theme.palette.secondary.main).toBe('#c17900');
  });

  it('uses white contrast text on primary', () => {
    expect(theme.palette.primary.contrastText).toBe('#ffffff');
  });

  it('sets border radius to 8', () => {
    expect(theme.shape.borderRadius).toBe(8);
  });

  it('disables button elevation by default', () => {
    const buttonDefaults = theme.components?.MuiButton?.defaultProps;
    expect(buttonDefaults?.disableElevation).toBe(true);
  });

  it('removes text transform on buttons', () => {
    const buttonOverrides = theme.components?.MuiButton?.styleOverrides as Record<string, Record<string, string>> | undefined;
    expect(buttonOverrides?.root?.textTransform).toBe('none');
  });
});
