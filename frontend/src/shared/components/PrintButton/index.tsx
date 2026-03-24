/**
 * PrintButton — triggers the browser print dialog.
 * Hides itself when printing via the `no-print` class.
 *
 * Req 30.8
 */

import { Button, type ButtonProps } from '@mui/material';
import PrintIcon from '@mui/icons-material/Print';

export interface PrintButtonProps extends Omit<ButtonProps, 'onClick'> {
  /** Override label text (default: "Print View") */
  label?: string;
  /** Optional callback fired after window.print() — e.g. for audit logging. */
  onPrint?: () => void;
}

export function PrintButton({ label = 'Print View', onPrint, ...rest }: PrintButtonProps) {
  return (
    <Button
      className="no-print"
      variant="outlined"
      size="small"
      startIcon={<PrintIcon />}
      onClick={() => {
        window.print();
        onPrint?.();
      }}
      aria-label={label}
      {...rest}
    >
      {label}
    </Button>
  );
}
